"""Integration: the audit chain is written append-only, verifiable, and tamper-evident.

`audit_events` rows are hashed in application code under an advisory lock, so
concurrent writers cannot fork the chain. The verifier walks rows by id and
reports the first broken link.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import pytest

from app.domain.policy import PolicyGuard
from app.graph.workflow import build_dependencies
from app.scripts.seed import DEMO_PASSWORD
from app.services.audit import AuditService
from app.services.auth import AuthService, AuthUser
from app.services.runs import RunRecord, RunService
from app.workers.analysis_worker import AnalysisWorker

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


@pytest.fixture(scope="module")
def analyst(seeded_database: None) -> AuthUser:
    return AuthService().login("analyst@acme.test", DEMO_PASSWORD).user


def record_marker(marker: str) -> None:
    AuditService().record(
        tenant_id="acme-retail",
        action="test.audit_chain",
        decision="ALLOW",
        resource=f"test:{marker}",
        detail={"marker": marker},
    )


def test_appended_events_form_a_verifiable_chain() -> None:
    before = AuditService().verify_chain()
    assert before.ok is True, before.reason

    record_marker(uuid4().hex)

    after = AuditService().verify_chain()
    assert after.ok is True
    assert after.checked >= before.checked + 1

    latest = AuditService().list(action="test.audit_chain", limit=1)[0]
    assert latest.prev_hash is not None
    assert latest.entry_hash is not None
    assert len(latest.entry_hash) == 64


def test_tampering_a_row_is_detected(admin_conn: Any) -> None:
    record_marker(uuid4().hex)
    latest = AuditService().list(action="test.audit_chain", limit=1)[0]
    original = latest.detail
    try:
        admin_conn.execute(
            "UPDATE platform.audit_events SET detail_json = %s::jsonb WHERE id = %s",
            ('{"marker": "tampered"}', latest.id),
        )

        result = AuditService().verify_chain()
        assert result.ok is False
        assert result.broken_at == latest.id

        from app.scripts.verify_audit_chain import main

        assert main() == 1
    finally:
        # Restore the row so later tests start from a valid chain again.
        import json

        admin_conn.execute(
            "UPDATE platform.audit_events SET detail_json = %s::jsonb WHERE id = %s",
            (json.dumps(original), latest.id),
        )
    assert AuditService().verify_chain().ok is True


def test_concurrent_appends_do_not_fork_the_chain() -> None:
    markers = [uuid4().hex for _ in range(12)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(record_marker, markers))

    result = AuditService().verify_chain()
    assert result.ok is True, result.reason

    stored = {
        event.detail.get("marker")
        for event in AuditService().list(action="test.audit_chain", limit=200)
    }
    assert set(markers) <= stored


def test_verify_script_exits_zero_on_a_healthy_chain() -> None:
    from app.scripts.verify_audit_chain import main

    assert main() == 0


def test_guard_denial_is_audited_as_a_deny_decision(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run: RunRecord = runs.create_run(
        user=analyst,
        question="Guard 拒绝审计测试",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=uuid4().hex,
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (run.id,),
    )
    deps = build_dependencies(runs)
    deps.guard = PolicyGuard(max_cost_units=0.0001)
    worker = AnalysisWorker(runs=runs, deps=deps, worker_id=f"worker_{uuid4().hex[:8]}")

    assert worker.run_once() is True

    blocked = runs.get_run_internal(run.id)
    assert blocked.status == "BLOCKED"

    denied = admin_conn.execute(
        "SELECT action, decision, detail_json, prev_hash, entry_hash"
        " FROM platform.audit_events"
        " WHERE run_id = %s AND decision = 'DENY'",
        (run.id,),
    ).fetchall()
    assert denied, "a Guard DENY must be audited, not only written to run_events"
    assert denied[0][0] == "query.denied"
    assert denied[0][3] and denied[0][4]
    assert "query_key" in denied[0][2]
