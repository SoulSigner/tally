"""Integration: the worker keeps a long stage heartbeat fresh.

The reaper requeues runs whose heartbeat is older than
`STALE_HEARTBEAT_SECONDS`. A stage that runs longer than that window must keep
beating, otherwise a healthy worker's run is stolen and executed twice.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from app.config import Settings
from app.graph import nodes
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService, AuthUser
from app.services.runs import RunRecord, RunService
from app.workers.analysis_worker import AnalysisWorker

pytestmark = pytest.mark.integration

KEEPER_INTERVAL_SECONDS = 0.2


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


@pytest.fixture(scope="module")
def analyst(seeded_database: None) -> AuthUser:
    return AuthService().login("analyst@acme.test", DEMO_PASSWORD).user


def create_queued_run(runs: RunService, analyst: AuthUser, admin_conn: Any) -> RunRecord:
    run = runs.create_run(
        user=analyst,
        question="心跳续期测试",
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
    return run


def slow_execute_body(
    monkeypatch: pytest.MonkeyPatch,
    *,
    seconds: float | None = None,
    gate: threading.Event | None = None,
) -> None:
    original = nodes._execute_body

    def slow(state: Any, deps: Any) -> dict[str, Any]:
        if gate is not None:
            # Hold the stage open so the assertion never races a fixed sleep.
            if not gate.wait(timeout=60):
                raise AssertionError("heartbeat test gate was never released")
        else:
            time.sleep(seconds or 0)
        return original(state, deps)

    monkeypatch.setattr(nodes, "_execute_body", slow)


def wait_for_status(
    runs: RunService, run_id: str, statuses: set[str], *, timeout: float
) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runs.get_run_internal(run_id).status in statuses:
            return True
        time.sleep(0.05)
    return False


def wait_for_new_heartbeat(
    runs: RunService,
    run_id: str,
    initial: datetime,
    *,
    max_age: float,
    timeout: float,
) -> bool:
    """Wait until a beat newer than `initial` is observed and still fresh."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        heartbeat_at = runs.get_run_internal(run_id).heartbeat_at
        if (
            heartbeat_at is not None
            and heartbeat_at > initial
            and (datetime.now(UTC) - heartbeat_at).total_seconds() < max_age
        ):
            return True
        time.sleep(0.05)
    return False


def test_heartbeat_keeps_a_long_stage_alive(
    runs: RunService, analyst: AuthUser, admin_conn: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = create_queued_run(runs, analyst, admin_conn)
    gate = threading.Event()
    slow_execute_body(monkeypatch, gate=gate)
    settings = Settings(_env_file=None, heartbeat_interval_seconds=KEEPER_INTERVAL_SECONDS)
    worker = AnalysisWorker(runs=runs, settings=settings, worker_id=f"worker_hb_{uuid4().hex[:6]}")

    outcome: dict[str, Any] = {}

    def execute() -> None:
        try:
            outcome["claimed"] = worker.run_once()
        except BaseException as exc:  # pragma: no cover - reported by the assertions below
            outcome["error"] = exc

    thread = threading.Thread(target=execute, name="heartbeat-test-worker")
    thread.start()
    try:
        assert wait_for_status(runs, run.id, {"EXECUTING"}, timeout=30)
        initial = runs.get_run_internal(run.id).heartbeat_at
        assert initial is not None
        # The stage is held open by `gate`; this sleep only lets the reaper's
        # stale window pass. The freshness assertion retries instead of relying
        # on one fixed-sleep sample under load.
        time.sleep(2.6)
        assert wait_for_new_heartbeat(runs, run.id, initial, max_age=1.5, timeout=20)
        heartbeat_at, status, locked_by = admin_conn.execute(
            "SELECT heartbeat_at, status, locked_by FROM platform.analysis_runs WHERE id = %s",
            (run.id,),
        ).fetchone()
        assert heartbeat_at is not None
        age_seconds = (datetime.now(UTC) - heartbeat_at).total_seconds()
        assert age_seconds < 1.5
        assert status == "EXECUTING"
        assert locked_by == worker.worker_id

        runs.recover_stale(older_than_seconds=2, max_attempts=10)
        still_running = runs.get_run_internal(run.id)
        assert still_running.status == "EXECUTING"
        assert still_running.locked_by == worker.worker_id
        assert not any(event.event_type == "run_requeued" for event in runs.events(run.id))
    finally:
        gate.set()
        thread.join(timeout=60)

    assert "error" not in outcome, outcome.get("error")
    assert outcome.get("claimed") is True
    assert runs.get_run_internal(run.id).status == "COMPLETED"


def test_heartbeat_stops_when_the_run_finishes(
    runs: RunService, analyst: AuthUser, admin_conn: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = create_queued_run(runs, analyst, admin_conn)
    slow_execute_body(monkeypatch, seconds=1.0)
    settings = Settings(_env_file=None, heartbeat_interval_seconds=0.05)
    beats: list[str] = []
    real_heartbeat = runs.heartbeat

    def counting_heartbeat(run_id: str, worker_id: str) -> bool:
        beats.append(run_id)
        return real_heartbeat(run_id, worker_id)

    monkeypatch.setattr(runs, "heartbeat", counting_heartbeat)
    worker = AnalysisWorker(runs=runs, settings=settings, worker_id=f"worker_hb_{uuid4().hex[:6]}")

    assert worker.run_once() is True
    assert len(beats) >= 2
    assert set(beats) == {run.id}

    settled = len(beats)
    time.sleep(0.4)
    assert len(beats) == settled
