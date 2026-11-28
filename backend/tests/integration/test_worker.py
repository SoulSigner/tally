"""Integration tests for the queue, stage events and worker-driven graph.

These tests exercise the real PostgreSQL queue (SKIP LOCKED), stage-level
recovery and the deterministic LangGraph pipeline end to end.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest

from app.domain.policy import PolicyGuard
from app.graph.workflow import build_dependencies
from app.scripts.seed import DEMO_PASSWORD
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


def create_run(runs: RunService, analyst: AuthUser, question: str = "对账测试") -> RunRecord:
    return runs.create_run(
        user=analyst,
        question=question,
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=uuid4().hex,
    )


def isolate_queue(admin_conn: Any, keep_ids: list[str]) -> None:
    """Park pre-existing QUEUED runs so the worker claims a known run."""
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND NOT (id = ANY(%s))",
        (keep_ids,),
    )


def test_two_workers_claim_different_runs(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    first = create_run(runs, analyst, "并发任务 1")
    second = create_run(runs, analyst, "并发任务 2")
    isolate_queue(admin_conn, [first.id, second.id])

    claimed_first = runs.claim_next("worker_a")
    claimed_second = runs.claim_next("worker_b")
    assert claimed_first is not None
    assert claimed_second is not None
    assert {claimed_first.id, claimed_second.id} == {first.id, second.id}
    assert runs.claim_next("worker_c") is None


def test_heartbeat_only_accepts_the_owner(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    assert runs.claim_next("worker_owner") is not None
    assert runs.heartbeat(run.id, "worker_owner") is True
    assert runs.heartbeat(run.id, "worker_other") is False


def test_heartbeat_accepts_a_run_while_a_stage_executes(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    """Keepalive beats during PLANNING/EXECUTING ..., not only in RUNNING."""
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    assert runs.claim_next("worker_stage_hb") is not None
    runs.mark_stage_started(run.id, "plan")
    assert runs.get_run_internal(run.id).status == "PLANNING"

    assert runs.heartbeat(run.id, "worker_stage_hb") is True

    runs.mark_stage_complete(run.id, "report", duration_ms=1)
    assert runs.heartbeat(run.id, "worker_stage_hb") is False


def test_stale_requeue_uses_an_exponential_backoff(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    """A requeued run must leave the queue alone for a while (no retry storm)."""
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    assert runs.claim_next("worker_backoff") is not None
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET heartbeat_at = now() - interval '10 minutes' WHERE id = %s",
        (run.id,),
    )

    runs.recover_stale(older_than_seconds=1)

    requeued = runs.get_run_internal(run.id)
    assert requeued.status == "QUEUED"
    available_at, now = admin_conn.execute(
        "SELECT available_at, now() FROM platform.analysis_runs WHERE id = %s",
        (run.id,),
    ).fetchone()
    delay = (available_at - now).total_seconds()
    assert 3 <= delay <= 6, f"attempt 1 should back off ~5s, got {delay}"
    assert runs.claim_next("worker_backoff") is None

    requeued_event = [
        event for event in runs.events(run.id) if event.event_type == "run_requeued"
    ][-1]
    assert requeued_event.payload["backoff_seconds"] == 5

    # Second failure doubles the delay.
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET available_at = now() WHERE id = %s", (run.id,)
    )
    assert runs.claim_next("worker_backoff_2") is not None
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET heartbeat_at = now() - interval '10 minutes' WHERE id = %s",
        (run.id,),
    )
    runs.recover_stale(older_than_seconds=1)
    second_event = [
        event for event in runs.events(run.id) if event.event_type == "run_requeued"
    ][-1]
    assert second_event.payload["backoff_seconds"] == 10


def test_stage_transitions_write_events(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    runs.claim_next("worker_stage")
    runs.mark_stage_started(run.id, "plan")
    started = runs.get_run_internal(run.id)
    assert started.status == "PLANNING"
    assert started.current_stage == "plan"
    assert started.heartbeat_at is not None

    runs.mark_stage_complete(run.id, "plan", duration_ms=5, payload={"required_buckets": 5})
    completed = runs.get_run_internal(run.id)
    assert completed.last_completed_stage == "plan"

    events = runs.events(run.id)
    assert [event.event_type for event in events] == [
        "run_queued",
        "run_claimed",
        "stage_started",
        "stage_completed",
    ]
    assert events[-1].duration_ms == 5


def test_stale_run_is_requeued(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    runs.claim_next("worker_stale")
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET heartbeat_at = now() - interval '10 minutes' WHERE id = %s",
        (run.id,),
    )
    recovered = runs.recover_stale(older_than_seconds=1)
    assert recovered >= 1
    requeued = runs.get_run_internal(run.id)
    assert requeued.status == "QUEUED"
    assert requeued.locked_by is None
    assert any(event.event_type == "run_requeued" for event in runs.events(run.id))


def test_stale_run_inside_a_stage_is_requeued(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    """A worker can die during PLANNING/VERIFYING, not only in RUNNING."""
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    assert runs.claim_next("worker_stage_stale") is not None
    runs.mark_stage_started(run.id, "plan")
    started = runs.get_run_internal(run.id)
    assert started.status == "PLANNING"
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET heartbeat_at = now() - interval '10 minutes' WHERE id = %s",
        (run.id,),
    )
    recovered = runs.recover_stale(older_than_seconds=1)
    assert recovered >= 1
    requeued = runs.get_run_internal(run.id)
    assert requeued.status == "QUEUED"
    assert any(event.event_type == "run_requeued" for event in runs.events(run.id))


def test_stale_run_fails_after_max_attempts(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    runs.claim_next("worker_max")
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET attempt = 3, heartbeat_at = now() - interval '10 minutes' WHERE id = %s",
        (run.id,),
    )
    runs.recover_stale(older_than_seconds=1, max_attempts=3)
    failed = runs.get_run_internal(run.id)
    assert failed.status == "FAILED"
    assert failed.error_code == "MAX_ATTEMPTS"


def test_worker_runs_the_deterministic_pipeline_to_completion(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    worker = AnalysisWorker(runs=runs, worker_id=f"worker_{uuid4().hex[:8]}")
    assert worker.run_once() is True

    finished = runs.get_run_internal(run.id)
    assert finished.status == "COMPLETED"
    assert finished.last_completed_stage == "report"

    events = runs.events(run.id)
    completed_stages = [event.stage for event in events if event.event_type == "stage_completed"]
    assert completed_stages == [
        "plan",
        "ground",
        "query_plan",
        "compile",
        "govern",
        "execute",
        "analyze",
        "verify",
        "report",
    ]

    evidence_count = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.query_evidence WHERE run_id = %s", (run.id,)
    ).fetchone()[0]
    assert evidence_count == 3

    claims = admin_conn.execute(
        "SELECT claim_key, value_cents, bucket FROM platform.claims"
        " WHERE run_id = %s ORDER BY claim_key",
        (run.id,),
    ).fetchall()
    assert [row[0] for row in claims] == ["C0", "C1", "C2", "C3", "C4", "C5", "C6"]
    assert claims[0][1] == -37_200_000
    assert claims[6][2] == "timing"
    assert all(
        row[0] for row in admin_conn.execute(
            "SELECT verified FROM platform.claims WHERE run_id = %s", (run.id,)
        ).fetchall()
    )

    report = admin_conn.execute(
        "SELECT markdown, structured_json FROM platform.reports WHERE run_id = %s",
        (run.id,),
    ).fetchone()
    assert report is not None
    assert report[0].startswith("# 2026-10 收入对账报告")
    structured = report[1]
    assert structured["kpis"]["gross_bookings_cents"] == 879_200_000
    assert structured["kpis"]["recognized_revenue_cents"] == 842_000_000
    assert structured["kpis"]["difference_cents"] == -37_200_000


def test_resume_after_execute_reuses_evidence(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    snapshot_before = run.snapshot_id
    isolate_queue(admin_conn, [run.id])
    first_worker = AnalysisWorker(runs=runs, worker_id=f"worker_{uuid4().hex[:8]}")
    assert first_worker.run_once() is True

    evidence_before = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.query_evidence WHERE run_id = %s", (run.id,)
    ).fetchone()[0]

    # Simulate a crash after the execute stage: keep artefacts, reset the queue row.
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET status = 'QUEUED', current_stage = 'QUEUED', locked_by = NULL,"
        "     heartbeat_at = NULL, last_completed_stage = 'execute', available_at = now(),"
        "     error_code = NULL, error_message = NULL"
        " WHERE id = %s",
        (run.id,),
    )
    second_worker = AnalysisWorker(runs=runs, worker_id=f"worker_{uuid4().hex[:8]}")
    assert second_worker.run_once() is True

    resumed = runs.get_run_internal(run.id)
    assert resumed.status == "COMPLETED"
    assert resumed.snapshot_id == snapshot_before
    evidence_after = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.query_evidence WHERE run_id = %s", (run.id,)
    ).fetchone()[0]
    assert evidence_after == evidence_before

    execute_events = [
        event
        for event in runs.events(run.id)
        if event.stage == "execute" and event.event_type == "stage_completed"
    ]
    assert len(execute_events) == 1


def test_worker_blocks_a_run_when_the_guard_denies(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    deps = build_dependencies(runs)
    deps.guard = PolicyGuard(max_cost_units=0.0001)
    worker = AnalysisWorker(runs=runs, deps=deps, worker_id=f"worker_{uuid4().hex[:8]}")
    assert worker.run_once() is True

    blocked = runs.get_run_internal(run.id)
    assert blocked.status == "BLOCKED"
    assert blocked.error_code == "COST_BUDGET_EXCEEDED"
    assert blocked.last_completed_stage == "compile"


def test_worker_marks_verification_failed_when_evidence_is_corrupted(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst)
    isolate_queue(admin_conn, [run.id])
    worker = AnalysisWorker(runs=runs, worker_id=f"worker_{uuid4().hex[:8]}")
    assert worker.run_once() is True

    corrupted = {"gross_bookings_cents": 1, "recognized_revenue_cents": 2}
    admin_conn.execute(
        "UPDATE platform.query_evidence SET result_json = %s::jsonb"
        " WHERE run_id = %s AND query_key = 'control_totals'",
        (json.dumps(corrupted), run.id),
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET status = 'QUEUED', current_stage = 'QUEUED', locked_by = NULL,"
        "     heartbeat_at = NULL, last_completed_stage = 'execute', available_at = now(),"
        "     error_code = NULL, error_message = NULL"
        " WHERE id = %s",
        (run.id,),
    )
    assert worker.run_once() is True
    failed = runs.get_run_internal(run.id)
    assert failed.status == "VERIFICATION_FAILED"
    assert failed.error_code == "VERIFICATION_FAILED"
