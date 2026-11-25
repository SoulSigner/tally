"""Integration tests for the seed loader."""

from __future__ import annotations

import re
from typing import Any

import pytest
from pwdlib import PasswordHash

from app.scripts.seed import DEMO_PASSWORD, run_seed
from app.seed.generator import build_dataset

pytestmark = pytest.mark.integration


def scalar(conn: Any, sql: str, params: dict[str, Any] | None = None) -> Any:
    row = conn.execute(sql, params).fetchone()
    return None if row is None else row[0]


def test_seed_inserts_the_expected_row_counts(seeded_database: None, admin_conn: Any) -> None:
    dataset = build_dataset()
    assert scalar(admin_conn, "SELECT COUNT(*) FROM analytics.orders") == len(dataset.orders)
    assert scalar(admin_conn, "SELECT COUNT(*) FROM analytics.payments") == len(dataset.payments)
    assert scalar(admin_conn, "SELECT COUNT(*) FROM analytics.finance_ledger") == len(
        dataset.ledger
    )
    assert scalar(admin_conn, "SELECT COUNT(*) FROM analytics.dim_tenant") == 2
    assert scalar(admin_conn, "SELECT COUNT(*) FROM analytics.reconciliation_rules") == 5
    assert scalar(admin_conn, "SELECT COUNT(*) FROM platform.users") == 3


def test_reseed_is_idempotent(seeded_database: None, admin_conn: Any) -> None:
    before = (
        scalar(admin_conn, "SELECT COUNT(*) FROM analytics.orders"),
        scalar(admin_conn, "SELECT MAX(id) FROM analytics.orders"),
        scalar(admin_conn, "SELECT COUNT(*) FROM analytics.finance_ledger"),
    )
    run_seed(reset=True)
    after = (
        scalar(admin_conn, "SELECT COUNT(*) FROM analytics.orders"),
        scalar(admin_conn, "SELECT MAX(id) FROM analytics.orders"),
        scalar(admin_conn, "SELECT COUNT(*) FROM analytics.finance_ledger"),
    )
    assert before == after


def test_app_meta_records_data_and_rule_version(seeded_database: None, admin_conn: Any) -> None:
    meta = dict(
        admin_conn.execute("SELECT key, value FROM platform.app_meta").fetchall()
    )
    assert meta["data_version"].startswith("seed-")
    assert meta["rule_version"] == "v1.3"
    assert meta["target_period"] == "2026-10"
    assert meta["seed"] == "20261125"


def test_users_store_argon2_hashes_and_verify_the_demo_password(
    seeded_database: None, admin_conn: Any
) -> None:
    rows = admin_conn.execute(
        "SELECT email, password_hash FROM platform.users ORDER BY email"
    ).fetchall()
    assert [row[0] for row in rows] == [
        "admin@acme.test",
        "analyst@acme.test",
        "analyst@globex.test",
    ]
    password_hash = PasswordHash.recommended()
    for email, digest in rows:
        assert digest.startswith("$argon2")
        assert DEMO_PASSWORD not in digest
        assert password_hash.verify(DEMO_PASSWORD, digest), email
    assert not re.search(r"tally-demo-2026", "".join(row[1] for row in rows))


def test_sequences_are_positioned_after_the_seeded_ids(seeded_database: None, admin_conn: Any) -> None:
    max_id = scalar(admin_conn, "SELECT MAX(id) FROM analytics.orders")
    next_id = scalar(admin_conn, "SELECT nextval('analytics.orders_id_seq')")
    assert next_id > max_id
    admin_conn.execute(
        "SELECT setval('analytics.orders_id_seq', %s, true)", (max_id,)
    )


def test_seed_writes_both_tenants_with_orders(seeded_database: None, admin_conn: Any) -> None:
    rows = admin_conn.execute(
        "SELECT tenant_id, COUNT(*) FROM analytics.orders GROUP BY tenant_id ORDER BY tenant_id"
    ).fetchall()
    assert [row[0] for row in rows] == ["acme-retail", "globex-demo"]
    assert all(row[1] > 0 for row in rows)
