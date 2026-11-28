"""Integration tests for database-level tenant isolation.

These tests connect with the real `tally_reader` and `tally_app` roles. They must
never be replaced with mocks: the guarantee under test is that PostgreSQL itself
denies cross-tenant and PII access even when the application guard is bypassed.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import psycopg
import pytest

pytestmark = pytest.mark.integration

DEMO_TENANT = "acme-retail"
ISOLATION_TENANT = "globex-demo"


def fetch_as_reader(
    reader_dsn: str, tenant_id: str | None, sql: str, params: Sequence[Any] | None = None
) -> list[tuple[Any, ...]]:
    with psycopg.connect(reader_dsn) as conn, conn.transaction():
        if tenant_id is not None:
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
        return conn.execute(sql, params).fetchall()


def fetch_as_app(
    app_dsn: str, tenant_id: str | None, sql: str, params: Sequence[Any] | None = None
) -> list[tuple[Any, ...]]:
    with psycopg.connect(app_dsn) as conn, conn.transaction():
        if tenant_id is not None:
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
        return conn.execute(sql, params).fetchall()


def scalar_as_reader(reader_dsn: str, tenant_id: str | None, sql: str) -> Any:
    rows = fetch_as_reader(reader_dsn, tenant_id, sql)
    return None if not rows else rows[0][0]


def test_reader_sees_only_the_tenant_in_the_session_setting(
    seeded_database: None, reader_dsn: str, admin_conn: Any
) -> None:
    acme_total = admin_conn.execute(
        "SELECT COUNT(*) FROM analytics.orders WHERE tenant_id = %s", (DEMO_TENANT,)
    ).fetchone()[0]
    globex_total = admin_conn.execute(
        "SELECT COUNT(*) FROM analytics.orders WHERE tenant_id = %s", (ISOLATION_TENANT,)
    ).fetchone()[0]

    assert scalar_as_reader(
        reader_dsn, DEMO_TENANT, "SELECT COUNT(*) FROM analytics.orders"
    ) == acme_total
    assert scalar_as_reader(
        reader_dsn, ISOLATION_TENANT, "SELECT COUNT(*) FROM analytics.orders"
    ) == globex_total
    assert acme_total != globex_total


def test_reader_sees_zero_rows_without_a_tenant_context(
    seeded_database: None, reader_dsn: str
) -> None:
    assert scalar_as_reader(reader_dsn, None, "SELECT COUNT(*) FROM analytics.orders") == 0
    assert scalar_as_reader(reader_dsn, None, "SELECT COUNT(*) FROM analytics.dim_customer") == 0


def test_reader_only_sees_its_own_tenant_dimension_row(
    seeded_database: None, reader_dsn: str
) -> None:
    rows = fetch_as_reader(reader_dsn, DEMO_TENANT, "SELECT tenant_id FROM analytics.dim_tenant")
    assert rows == [(DEMO_TENANT,)]


def test_reader_tenant_context_does_not_leak_after_transaction(
    seeded_database: None, reader_dsn: str
) -> None:
    with psycopg.connect(reader_dsn) as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (DEMO_TENANT,))
            inside = conn.execute("SELECT COUNT(*) FROM analytics.orders").fetchone()[0]
        outside = conn.execute("SELECT COUNT(*) FROM analytics.orders").fetchone()[0]
    assert inside > 0
    assert outside == 0


def test_reader_cannot_read_platform_tables(seeded_database: None, reader_dsn: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        fetch_as_reader(reader_dsn, DEMO_TENANT, "SELECT COUNT(*) FROM platform.users")


@pytest.mark.parametrize("column", ["customer_name", "email", "phone"])
def test_reader_cannot_select_pii_columns(
    seeded_database: None, reader_dsn: str, column: str
) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        fetch_as_reader(reader_dsn, DEMO_TENANT, f"SELECT {column} FROM analytics.dim_customer")


def test_reader_can_aggregate_non_pii_customer_columns(
    seeded_database: None, reader_dsn: str
) -> None:
    rows = fetch_as_reader(
        reader_dsn, DEMO_TENANT, "SELECT segment, COUNT(*) FROM analytics.dim_customer GROUP BY segment"
    )
    assert rows
    assert sum(row[1] for row in rows) > 0


def test_reader_cannot_write(seeded_database: None, reader_dsn: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        fetch_as_reader(
            reader_dsn,
            DEMO_TENANT,
            "INSERT INTO analytics.orders (tenant_id, order_no, customer_id, region_id,"
            " channel_id, product_id, order_ts, gross_amount_cents, status)"
            " VALUES (%s, 'X', 1, 'r-east', 'ch-store', 'cat-home-01', now(), 100, 'paid')",
            (DEMO_TENANT,),
        )


def test_reader_cannot_create_objects(seeded_database: None, reader_dsn: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        fetch_as_reader(reader_dsn, DEMO_TENANT, "CREATE TABLE analytics.should_not_exist (id int)")


def test_app_role_cannot_read_analytics_orders(seeded_database: None, app_dsn: str) -> None:
    with psycopg.connect(app_dsn) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT COUNT(*) FROM analytics.orders")


def test_app_role_can_read_reconciliation_rules(seeded_database: None, app_dsn: str) -> None:
    with psycopg.connect(app_dsn) as conn:
        rules = conn.execute("SELECT COUNT(*) FROM analytics.reconciliation_rules").fetchone()[0]
    assert rules == 5


def test_admin_connection_sees_all_tenants(seeded_database: None, admin_conn: Any) -> None:
    tenants = {
        row[0]
        for row in admin_conn.execute("SELECT DISTINCT tenant_id FROM analytics.orders").fetchall()
    }
    assert tenants == {DEMO_TENANT, ISOLATION_TENANT}


def _platform_counts(admin_conn: Any, table: str) -> dict[str, int]:
    if table in {"run_events", "query_evidence", "claims", "reports"}:
        return dict(
            admin_conn.execute(
                f"SELECT r.tenant_id, COUNT(*)"
                f" FROM platform.{table} child"
                f" JOIN platform.analysis_runs r ON r.id = child.run_id"
                f" GROUP BY r.tenant_id"
            ).fetchall()
        )
    return dict(
        admin_conn.execute(
            f"SELECT tenant_id, COUNT(*) FROM platform.{table} GROUP BY tenant_id"
        ).fetchall()
    )


def test_app_role_sees_only_its_platform_tenant(
    seeded_database: None, app_dsn: str, admin_conn: Any
) -> None:
    for table in ("users", "analysis_runs", "run_events", "idempotency_keys"):
        expected = _platform_counts(admin_conn, table)
        for tenant in (DEMO_TENANT, ISOLATION_TENANT):
            rows = fetch_as_app(
                app_dsn, tenant, f"SELECT COUNT(*) FROM platform.{table}"
            )
            assert rows[0][0] == expected.get(tenant, 0), table


def test_app_role_sees_zero_rows_without_a_tenant_context(
    seeded_database: None, app_dsn: str
) -> None:
    for table in ("users", "analysis_runs", "run_events", "query_evidence", "claims", "reports"):
        rows = fetch_as_app(app_dsn, None, f"SELECT COUNT(*) FROM platform.{table}")
        assert rows[0][0] == 0, table


def test_app_role_cannot_insert_a_run_for_another_tenant(
    seeded_database: None, app_dsn: str, admin_conn: Any
) -> None:
    user_id = admin_conn.execute(
        "SELECT id::text FROM platform.users WHERE tenant_id = %s LIMIT 1", (DEMO_TENANT,)
    ).fetchone()[0]
    with psycopg.connect(app_dsn) as conn, conn.transaction():
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (DEMO_TENANT,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO platform.analysis_runs"
                " (id, tenant_id, user_id, question, status, current_stage)"
                " VALUES (%s, %s, %s::uuid, 'cross-tenant', 'QUEUED', 'QUEUED')",
                ("run_rls_cross_tenant", ISOLATION_TENANT, user_id),
            )


def test_worker_role_bypasses_platform_rls(
    seeded_database: None, worker_dsn: str, admin_conn: Any
) -> None:
    with psycopg.connect(worker_dsn) as conn:
        users = conn.execute("SELECT COUNT(*) FROM platform.users").fetchone()[0]
    expected = admin_conn.execute("SELECT COUNT(*) FROM platform.users").fetchone()[0]
    assert users == expected > 0
