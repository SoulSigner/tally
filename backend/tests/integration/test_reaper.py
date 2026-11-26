"""Integration: the deployed reaper recovers a run after its worker dies.

The queue only claims QUEUED runs, so a worker killed between claims leaves its
run RUNNING forever unless a reaper requeues it. This test drives that exact
sequence against PostgreSQL: claim, simulate a dead heartbeat, let the reaper
requeue, then let a second worker finish the run.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService, AuthUser
from app.services.runs import RunRecord, RunService
from app.workers.analysis_worker import AnalysisWorker
from app.workers.reaper import Reaper

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


@pytest.fixture(scope="module")
def analyst(seeded_database: None) -> AuthUser:
    return AuthService().login("analyst@acme.test", DEMO_PASSWORD).user


def create_run(runs: RunService, analyst: AuthUser, question: str) -> RunRecord:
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
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND NOT (id = ANY(%s))",
        (keep_ids,),
    )


def test_the_reaper_requeues_a_crashed_run_and_a_worker_finishes_it(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_run(runs, analyst, "worker 崩溃后的恢复")
    isolate_queue(admin_conn, [run.id])

    claimed = runs.claim_next(f"worker_crashed_{uuid4().hex[:6]}")
    assert claimed is not None
    assert claimed.id == run.id
    runs.mark_stage_started(run.id, "plan")

    # The worker is killed mid-stage: no further heartbeat, lock still held.
    admin_conn.execute(
        "UPDATE platform.analysis_runs"
        " SET heartbeat_at = now() - interval '10 minutes' WHERE id = %s",
        (run.id,),
    )

    reaper = Reaper(runs=runs, interval_seconds=0.01)
    assert reaper.run_once() >= 1

    requeued = runs.get_run_internal(run.id)
    assert requeued.status == "QUEUED"
    assert requeued.locked_by is None
    assert any(event.event_type == "run_requeued" for event in runs.events(run.id))

    # The reaper backs off ~5s on the first attempt; let the next worker start now.
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET available_at = now() WHERE id = %s", (run.id,)
    )
    worker = AnalysisWorker(runs=runs, worker_id=f"worker_resumed_{uuid4().hex[:6]}")
    assert worker.run_once() is True

    finished = runs.get_run_internal(run.id)
    assert finished.status == "COMPLETED"
    assert finished.attempt == 2
