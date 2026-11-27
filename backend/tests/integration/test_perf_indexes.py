"""Integration: the indexes that keep queue/retention queries bounded.

These are the access paths behind the reaper, the health check, purge and the
run history. They are easy to drop accidentally because nothing functionally
breaks without them; the test pins their presence and partial predicates.
"""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.integration

EXPECTED_INDEXES = {
    "idx_runs_heartbeat_locked",
    "idx_runs_terminal_updated",
    "idx_runs_parent",
    "idx_runs_tenant_created_id",
    "idx_audit_run_id",
    "idx_idem_created_at",
    "idx_run_events_run_stage",
}


def test_performance_indexes_exist(admin_conn: Any) -> None:
    rows = admin_conn.execute(
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'platform'"
    ).fetchall()
    definitions = {name: definition for name, definition in rows}

    assert set(definitions) >= EXPECTED_INDEXES


def test_partial_indexes_keep_their_predicates(admin_conn: Any) -> None:
    definitions = dict(
        admin_conn.execute(
            "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'platform'"
        ).fetchall()
    )

    assert "locked_by IS NOT NULL" in definitions["idx_runs_heartbeat_locked"]
    assert "parent_run_id IS NOT NULL" in definitions["idx_runs_parent"]
    assert "status" in definitions["idx_runs_terminal_updated"]
