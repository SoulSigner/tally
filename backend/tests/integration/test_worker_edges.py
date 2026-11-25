"""Integration/unit tests for worker and reaper failure and idle paths."""

from __future__ import annotations

import time
from typing import Any
from uuid import uuid4

import pytest

from app.config import Settings
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService, AuthUser
from app.services.runs import RunService
from app.workers.analysis_worker import AnalysisWorker
from app.workers.reaper import Reaper

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


@pytest.fixture(scope="module")
def analyst(seeded_database: None) -> AuthUser:
    return AuthService().login("analyst@acme.test", DEMO_PASSWORD).user


def create_run(runs: RunService, analyst: AuthUser) -> Any:
    return runs.create_run(
        user=analyst,
        question="worker 边界测试",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=uuid4().hex,
    )


def isolate_queue(admin_conn: Any) -> None:
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED'"
    )


def test_run_once_returns_false_when_the_queue_is_empty(
    runs: RunService, admin_conn: Any
) -> None:
    isolate_queue(admin_conn)
    worker = AnalysisWorker(runs=runs, worker_id="worker_idle")
    assert worker.run_once() is False


def test_worker_crash_marks_the_run_failed(
    runs: RunService, analyst: AuthUser, admin_conn: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = create_run(runs, analyst)
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (run.id,),
    )

    def explode(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("synthetic worker crash")

    monkeypatch.setattr("app.workers.analysis_worker.execute_run", explode)
    worker = AnalysisWorker(runs=runs, worker_id="worker_crash")
    assert worker.run_once() is True
    failed = runs.get_run_internal(run.id)
    assert failed.status == "FAILED"
    assert failed.error_code == "WORKER_ERROR"
    assert any(
        event.event_type == "stage_failed" and event.stage == "RUNNING"
        for event in runs.events(run.id)
    )


def test_reaper_run_once_returns_the_recovered_count() -> None:
    class FakeRuns:
        def __init__(self) -> None:
            self.calls = 0

        def recover_stale(self) -> int:
            self.calls += 1
            return 3

    fake = FakeRuns()
    reaper = Reaper(runs=fake, interval_seconds=0.01)  # type: ignore[arg-type]
    assert reaper.run_once() == 3
    assert fake.calls == 1


def test_reaper_loop_stops_on_the_stop_event() -> None:
    class FakeRuns:
        def __init__(self) -> None:
            self.calls = 0

        def recover_stale(self) -> int:
            self.calls += 1
            return 0

    fake = FakeRuns()
    reaper = Reaper(runs=fake, interval_seconds=0.01)  # type: ignore[arg-type]
    import threading

    stop = threading.Event()
    thread = threading.Thread(target=reaper.run_forever, args=(stop,))
    thread.start()
    time.sleep(0.05)
    stop.set()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert fake.calls >= 2


def test_worker_loop_waits_and_stops() -> None:
    class FakeRuns:
        def __init__(self) -> None:
            self.calls = 0

        def claim_next(self, worker_id: str) -> None:
            self.calls += 1
            return None

    fake = FakeRuns()
    settings = Settings(_env_file=None, worker_poll_seconds=0.01)
    worker = AnalysisWorker(runs=fake, settings=settings, worker_id="worker_loop")  # type: ignore[arg-type]
    import threading

    stop = threading.Event()
    thread = threading.Thread(target=worker.run_forever, args=(stop,))
    thread.start()
    time.sleep(0.05)
    stop.set()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert fake.calls >= 2
