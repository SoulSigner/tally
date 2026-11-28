"""Integration tests for the database schema, roles, grants and RLS metadata.

These tests need the real PostgreSQL 16 instance. They describe the P1 database
contract: schemas, tables, money column types, uniqueness, RLS and role
boundaries. Mismatches here invalidate every later guarantee (tenant isolation,
idempotency, evidence uniqueness), so they are asserted directly against the
catalogue rather than against an ORM model.
"""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.integration

ANALYTICS_TABLES = [
    "dim_tenant",
    "dim_region",
    "dim_channel",
    "dim_category",
    "dim_product",
    "dim_customer",
    "dim_calendar",
    "orders",
    "payments",
    "refunds",
    "settlements",
    "finance_ledger",
    "reconciliation_rules",
]

PLATFORM_TABLES = [
    "users",
    "analysis_runs",
    "run_events",
    "query_evidence",
    "claims",
    "reports",
    "audit_events",
    "idempotency_keys",
    "eval_runs",
    "app_meta",
]

TENANT_SCOPED_TABLES = [
    "dim_tenant",
    "dim_region",
    "dim_channel",
    "dim_category",
    "dim_product",
    "dim_customer",
    "orders",
    "payments",
    "refunds",
    "settlements",
    "finance_ledger",
]

GLOBAL_ANALYTICS_TABLES = ["dim_calendar", "reconciliation_rules"]

UNIQUE_CONSTRAINTS = [
    ("analytics", "orders", "(tenant_id, order_no)"),
    ("analytics", "payments", "(tenant_id, payment_no)"),
    ("analytics", "refunds", "(tenant_id, refund_no)"),
    ("analytics", "settlements", "(tenant_id, batch_id, payment_id)"),
    ("platform", "users", "(email)"),
    ("platform", "reports", "(run_id)"),
    ("platform", "run_events", "(run_id, seq)"),
    ("platform", "query_evidence", "(run_id, query_key)"),
    ("platform", "claims", "(run_id, claim_key)"),
    ("platform", "idempotency_keys", "(tenant_id, key)"),
]

MONEY_COLUMNS = [
    ("analytics", "orders", "gross_amount_cents"),
    ("analytics", "payments", "amount_cents"),
    ("analytics", "refunds", "amount_cents"),
    ("analytics", "settlements", "gross_cents"),
    ("analytics", "settlements", "fee_cents"),
    ("analytics", "settlements", "net_cents"),
    ("analytics", "finance_ledger", "amount_cents"),
    ("platform", "claims", "value_cents"),
]


def scalar(conn: Any, sql: str, params: dict[str, Any] | None = None) -> Any:
    row = conn.execute(sql, params).fetchone()
    return None if row is None else row[0]


def test_required_schemas_exist(admin_conn: Any) -> None:
    rows = admin_conn.execute(
        "SELECT schema_name FROM information_schema.schemata"
        " WHERE schema_name IN ('analytics', 'platform')"
    ).fetchall()
    assert {row[0] for row in rows} == {"analytics", "platform"}


@pytest.mark.parametrize("table", ANALYTICS_TABLES)
def test_analytics_tables_exist(admin_conn: Any, table: str) -> None:
    assert scalar(
        admin_conn,
        "SELECT to_regclass(%(name)s) IS NOT NULL",
        {"name": f"analytics.{table}"},
    )


@pytest.mark.parametrize("table", PLATFORM_TABLES)
def test_platform_tables_exist(admin_conn: Any, table: str) -> None:
    assert scalar(
        admin_conn,
        "SELECT to_regclass(%(name)s) IS NOT NULL",
        {"name": f"platform.{table}"},
    )


@pytest.mark.parametrize(("schema", "table", "column"), MONEY_COLUMNS)
def test_money_columns_are_bigint(
    admin_conn: Any, schema: str, table: str, column: str
) -> None:
    assert (
        scalar(
            admin_conn,
            "SELECT data_type FROM information_schema.columns"
            " WHERE table_schema = %(schema)s AND table_name = %(table)s"
            " AND column_name = %(column)s",
            {"schema": schema, "table": table, "column": column},
        )
        == "bigint"
    )


def test_no_floating_point_columns_exist_in_analytics(admin_conn: Any) -> None:
    rows = admin_conn.execute(
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'analytics'"
        " AND data_type IN ('double precision', 'real', 'money')"
    ).fetchall()
    assert rows == []


@pytest.mark.parametrize(("schema", "table", "definition"), UNIQUE_CONSTRAINTS)
def test_unique_constraints_exist(
    admin_conn: Any, schema: str, table: str, definition: str
) -> None:
    rows = admin_conn.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conrelid = %(relation)s::regclass AND contype IN ('u', 'p')",
        {"relation": f"{schema}.{table}"},
    ).fetchall()
    definitions = [
        row[0].replace("UNIQUE ", "").replace("PRIMARY KEY ", "") for row in rows
    ]
    assert definition in definitions


@pytest.mark.parametrize("table", TENANT_SCOPED_TABLES)
def test_tenant_tables_have_row_level_security_enabled(admin_conn: Any, table: str) -> None:
    assert scalar(
        admin_conn,
        "SELECT relrowsecurity FROM pg_class WHERE oid = %(relation)s::regclass",
        {"relation": f"analytics.{table}"},
    )


@pytest.mark.parametrize("table", GLOBAL_ANALYTICS_TABLES)
def test_global_tables_do_not_have_row_level_security(admin_conn: Any, table: str) -> None:
    assert not scalar(
        admin_conn,
        "SELECT relrowsecurity FROM pg_class WHERE oid = %(relation)s::regclass",
        {"relation": f"analytics.{table}"},
    )


@pytest.mark.parametrize("table", TENANT_SCOPED_TABLES)
def test_tenant_rls_policies_reference_the_session_tenant(admin_conn: Any, table: str) -> None:
    rows = admin_conn.execute(
        "SELECT qual FROM pg_policies WHERE schemaname = 'analytics' AND tablename = %(table)s",
        {"table": table},
    ).fetchall()
    assert rows, f"no RLS policy for analytics.{table}"
    assert all("app.tenant_id" in (row[0] or "") for row in rows)


def test_runtime_roles_do_not_bypass_rls(admin_conn: Any) -> None:
    rows = admin_conn.execute(
        "SELECT rolname, rolbypassrls FROM pg_roles WHERE rolname IN ('tally_app', 'tally_reader')"
    ).fetchall()
    assert dict(rows) == {"tally_app": False, "tally_reader": False}


def test_worker_role_bypasses_rls_for_cross_tenant_queue_work(admin_conn: Any) -> None:
    assert scalar(
        admin_conn,
        "SELECT rolbypassrls FROM pg_roles WHERE rolname = 'tally_worker'",
    )


PLATFORM_TENANT_TABLES = [
    "users",
    "analysis_runs",
    "audit_events",
    "idempotency_keys",
    "run_events",
    "query_evidence",
    "claims",
    "reports",
]


@pytest.mark.parametrize("table", PLATFORM_TENANT_TABLES)
def test_platform_tenant_tables_have_row_level_security(admin_conn: Any, table: str) -> None:
    assert scalar(
        admin_conn,
        "SELECT relrowsecurity FROM pg_class WHERE oid = %(relation)s::regclass",
        {"relation": f"platform.{table}"},
    )


@pytest.mark.parametrize("table", PLATFORM_TENANT_TABLES)
def test_platform_rls_policies_reference_the_session_tenant(
    admin_conn: Any, table: str
) -> None:
    rows = admin_conn.execute(
        "SELECT qual, with_check FROM pg_policies"
        " WHERE schemaname = 'platform' AND tablename = %(table)s",
        {"table": table},
    ).fetchall()
    assert rows, f"no RLS policy for platform.{table}"
    assert all("app.tenant_id" in (row[0] or "") for row in rows)


def test_reader_has_no_usage_on_platform_schema(admin_conn: Any) -> None:
    assert not scalar(admin_conn, "SELECT has_schema_privilege('tally_reader', 'platform', 'USAGE')")


def test_reader_cannot_select_platform_tables(admin_conn: Any) -> None:
    assert not scalar(admin_conn, "SELECT has_table_privilege('tally_reader', 'platform.users', 'SELECT')")


@pytest.mark.parametrize(
    "table",
    [
        "dim_tenant",
        "dim_region",
        "dim_channel",
        "dim_category",
        "dim_product",
        "dim_calendar",
        "orders",
        "payments",
        "refunds",
        "settlements",
        "finance_ledger",
        "reconciliation_rules",
    ],
)
def test_reader_can_select_analytics_tables(admin_conn: Any, table: str) -> None:
    assert scalar(
        admin_conn,
        "SELECT has_table_privilege('tally_reader', %(relation)s, 'SELECT')",
        {"relation": f"analytics.{table}"},
    )


@pytest.mark.parametrize("column", ["customer_name", "email", "phone"])
def test_reader_has_no_access_to_pii_columns(admin_conn: Any, column: str) -> None:
    assert not scalar(
        admin_conn,
        "SELECT has_column_privilege('tally_reader', 'analytics.dim_customer', %(column)s, 'SELECT')",
        {"column": column},
    )


def test_reader_can_read_non_pii_customer_columns(admin_conn: Any) -> None:
    assert scalar(
        admin_conn,
        "SELECT has_column_privilege('tally_reader', 'analytics.dim_customer', 'customer_id', 'SELECT')",
    )


@pytest.mark.parametrize("privilege", ["INSERT", "UPDATE", "DELETE", "TRUNCATE"])
def test_reader_cannot_write_to_analytics(admin_conn: Any, privilege: str) -> None:
    assert not scalar(
        admin_conn,
        "SELECT has_table_privilege('tally_reader', 'analytics.orders', %(privilege)s)",
        {"privilege": privilege},
    )


@pytest.mark.parametrize("privilege", ["UPDATE", "DELETE", "TRUNCATE"])
def test_app_role_cannot_mutate_audit_events(admin_conn: Any, privilege: str) -> None:
    assert not scalar(
        admin_conn,
        "SELECT has_table_privilege('tally_app', 'platform.audit_events', %(privilege)s)",
        {"privilege": privilege},
    )


def test_app_role_can_append_and_read_audit_events(admin_conn: Any) -> None:
    assert scalar(admin_conn, "SELECT has_table_privilege('tally_app', 'platform.audit_events', 'INSERT')")
    assert scalar(admin_conn, "SELECT has_table_privilege('tally_app', 'platform.audit_events', 'SELECT')")


def test_app_role_can_read_reconciliation_rules(admin_conn: Any) -> None:
    assert scalar(
        admin_conn,
        "SELECT has_table_privilege('tally_app', 'analytics.reconciliation_rules', 'SELECT')",
    )


def test_analysis_run_status_check_constraint_covers_terminal_states(admin_conn: Any) -> None:
    definition = scalar(
        admin_conn,
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conrelid = 'platform.analysis_runs'::regclass AND contype = 'c'"
        " AND pg_get_constraintdef(oid) LIKE '%QUEUED%'",
    )
    assert definition is not None
    for status in [
        "QUEUED",
        "RUNNING",
        "PLANNING",
        "GROUNDING",
        "QUERY_PLANNING",
        "COMPILING",
        "GOVERNING",
        "EXECUTING",
        "ANALYZING",
        "VERIFYING",
        "REPORTING",
        "COMPLETED",
        "NEEDS_CLARIFICATION",
        "BLOCKED",
        "FAILED",
        "VERIFICATION_FAILED",
    ]:
        assert status in definition
