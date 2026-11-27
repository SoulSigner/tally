"""Integration: retention cleanup for old runs and idempotency keys.

The demo database grows forever otherwise. Cleanup must be conservative:
only terminal runs older than the retention window, never an in-progress run
and never a run that still has a child run pointing at it. Audit rows survive
on purpose (they are the compliance trail, not business state).
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService, AuthUser
from app.services.runs import RunService

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


@pytest.fixture(scope="module")
def analyst(seeded_database: None) -> AuthUser:
    return AuthService().login("analyst@acme.test", DEMO_PASSWORD).user


def create_run(runs: RunService, analyst: AuthUser, question: str) -> str:
    return runs.create_run(
        user=analyst,
        question=question,
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=uuid4().hex,
    ).id


def make_terminal_old(admin_conn: Any, run_id: str, *, days: int = 10) -> None:
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET status = 'COMPLETED', current_stage = 'COMPLETED', locked_by = NULL,"
        "     error_code = NULL, updated_at = now() - make_interval(days => %s)"
        " WHERE id = %s",
        (days, run_id),
    )


def test_dry_run_reports_without_deleting(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    old_run = create_run(runs, analyst, "过期 run（dry run）")
    make_terminal_old(admin_conn, old_run)

    report = runs.purge_expired(retention_days=7, dry_run=True)

    assert report.dry_run is True
    assert report.runs >= 1
    assert admin_conn.execute(
        "SELECT COUNT(*) FROM platform.analysis_runs WHERE id = %s", (old_run,)
    ).fetchone()[0] == 1


def test_purge_removes_only_terminal_runs_older_than_the_window(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    old_run = create_run(runs, analyst, "过期 run（真删）")
    recent_run = create_run(runs, analyst, "近期 run")
    running_run = create_run(runs, analyst, "进行中的 run")
    make_terminal_old(admin_conn, old_run)
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'COMPLETED', updated_at = now(),"
        " current_stage = 'COMPLETED' WHERE id = %s",
        (recent_run,),
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'RUNNING', locked_by = 'worker_x',"
        " heartbeat_at = now() WHERE id = %s",
        (running_run,),
    )

    report = runs.purge_expired(retention_days=7)

    assert report.dry_run is False
    assert report.runs >= 1
    remaining = {
        row[0]
        for row in admin_conn.execute(
            "SELECT id FROM platform.analysis_runs WHERE id = ANY(%s)",
            ([old_run, recent_run, running_run],),
        ).fetchall()
    }
    assert old_run not in remaining
    assert recent_run in remaining
    assert running_run in remaining


def test_purge_keeps_a_parent_that_still_has_a_child_run(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    parent = create_run(runs, analyst, "有子 run 的父 run")
    make_terminal_old(admin_conn, parent)
    child = runs.create_run(
        user=analyst,
        question="澄清后的子 run",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=parent,
        clarification="2026-10",
        idempotency_key=uuid4().hex,
    ).id

    try:
        runs.purge_expired(retention_days=7)
        assert admin_conn.execute(
            "SELECT COUNT(*) FROM platform.analysis_runs WHERE id = %s", (parent,)
        ).fetchone()[0] == 1
    finally:
        admin_conn.execute(
            "UPDATE platform.analysis_runs SET parent_run_id = NULL WHERE id = %s", (child,)
        )


def test_purge_keeps_audit_rows_for_deleted_runs(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    old_run = create_run(runs, analyst, "过期 run 的审计保留")
    make_terminal_old(admin_conn, old_run)

    runs.purge_expired(retention_days=7)

    audit_count = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.audit_events WHERE run_id = %s", (old_run,)
    ).fetchone()[0]
    assert audit_count >= 1
    assert admin_conn.execute(
        "SELECT COUNT(*) FROM platform.analysis_runs WHERE id = %s", (old_run,)
    ).fetchone()[0] == 0


def test_purge_removes_old_idempotency_keys_only(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    old_run = create_run(runs, analyst, "幂等键保留测试")
    key = f"old-{uuid4().hex}"
    admin_conn.execute(
        "INSERT INTO platform.idempotency_keys (tenant_id, key, request_hash, run_id, created_at)"
        " VALUES ('acme-retail', %s, 'hash', %s, now() - interval '30 days')",
        (key, old_run),
    )
    make_terminal_old(admin_conn, old_run)

    report = runs.purge_expired(retention_days=7)

    assert report.idempotency_keys >= 1
    assert admin_conn.execute(
        "SELECT COUNT(*) FROM platform.idempotency_keys WHERE key = %s", (key,)
    ).fetchone()[0] == 0


def test_purge_deletes_old_runs_in_batches(
    runs: RunService,
    analyst: AuthUser,
    admin_conn: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = [create_run(runs, analyst, f"批量清理 {index}") for index in range(5)]
    for run_id in created:
        make_terminal_old(admin_conn, run_id)

    limits: list[int | None] = []
    original = RunService._expired_run_ids

    def spy(
        self: RunService, session: Any, retention_days: int, limit: int | None = None
    ) -> list[str]:
        limits.append(limit)
        return original(self, session, retention_days, limit)

    monkeypatch.setattr(RunService, "_expired_run_ids", spy)

    report = runs.purge_expired(retention_days=7, batch_size=2)

    assert report.runs >= len(created)
    assert limits.count(2) >= 3, "5 rows with batch_size=2 must take several batches"
    remaining = {
        row[0]
        for row in admin_conn.execute(
            "SELECT id FROM platform.analysis_runs WHERE id = ANY(%s)", (created,)
        ).fetchall()
    }
    assert remaining == set()


def test_purge_rejects_a_non_positive_batch_size(runs: RunService) -> None:
    with pytest.raises(ValueError, match="batch_size"):
        runs.purge_expired(batch_size=0)


def test_purge_script_prints_a_summary(
    runs: RunService, analyst: AuthUser, admin_conn: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.scripts.purge_old_runs import main

    old_run = create_run(runs, analyst, "脚本 dry run")
    make_terminal_old(admin_conn, old_run)

    assert main(["--days", "7", "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "dry_run" in output
    assert old_run not in output
