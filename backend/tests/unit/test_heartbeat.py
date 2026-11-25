"""Unit tests for the worker heartbeat keeper.

A long stage (a slow LLM call or a big execute batch) must keep its run heartbeat
fresh without blocking shutdown and without holding a database transaction.
"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.workers.analysis_worker import AnalysisWorker
from app.workers.heartbeat import HeartbeatKeeper


def test_keeper_beats_at_the_configured_interval() -> None:
    beats: list[float] = []

    def beat() -> bool:
        beats.append(time.monotonic())
        return True

    keeper = HeartbeatKeeper(beat, interval_seconds=0.02)
    with keeper:
        time.sleep(0.15)

    assert len(beats) >= 3
    settled = len(beats)
    time.sleep(0.1)
    assert len(beats) == settled


def test_keeper_stops_after_losing_ownership() -> None:
    calls: list[int] = []

    def beat() -> bool:
        calls.append(len(calls) + 1)
        return False

    keeper = HeartbeatKeeper(beat, interval_seconds=0.01)
    keeper.start()
    deadline = time.monotonic() + 1.0
    while keeper.is_alive and time.monotonic() < deadline:
        time.sleep(0.01)

    assert keeper.is_alive is False
    assert len(calls) >= 1
    settled = len(calls)
    time.sleep(0.05)
    assert len(calls) == settled


def test_keeper_retries_after_a_transient_error() -> None:
    outcomes: list[Any] = [RuntimeError("connection reset by peer"), True, True, True]
    successes: list[bool] = []
    lock = threading.Lock()

    def beat() -> bool:
        with lock:
            outcome = outcomes.pop(0) if outcomes else True
        if isinstance(outcome, BaseException):
            raise outcome
        successes.append(outcome)
        return outcome

    keeper = HeartbeatKeeper(beat, interval_seconds=0.01)
    with keeper:
        deadline = time.monotonic() + 1.0
        while len(successes) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)

    assert len(successes) >= 3


def test_worker_wires_and_stops_the_heartbeat_keeper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    beats: list[tuple[str, str]] = []

    class FakeRuns:
        def claim_next(self, worker_id: str) -> SimpleNamespace:
            return SimpleNamespace(id="run_fake", current_stage="RUNNING", attempt=1)

        def heartbeat(self, run_id: str, worker_id: str) -> bool:
            beats.append((run_id, worker_id))
            return True

    def slow_execute(run: Any, deps: Any) -> dict[str, Any]:
        time.sleep(0.2)
        return {"status": "COMPLETED"}

    monkeypatch.setattr("app.workers.analysis_worker.execute_run", slow_execute)
    settings = Settings(_env_file=None, heartbeat_interval_seconds=0.02)
    worker = AnalysisWorker(runs=FakeRuns(), settings=settings, worker_id="worker_fake")  # type: ignore[arg-type]

    assert worker.run_once() is True
    assert len(beats) >= 2
    assert all(beat == ("run_fake", "worker_fake") for beat in beats)

    settled = len(beats)
    time.sleep(0.1)
    assert len(beats) == settled
