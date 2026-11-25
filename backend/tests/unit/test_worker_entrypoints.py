"""Unit tests for the worker/reaper CLI entry points and loop resilience.

`main()` is what containers run, so it must install the stop handler, keep the
loop alive after transient errors and exit cleanly once the stop event is set.
"""

from __future__ import annotations

import logging
import signal

import pytest

from app.workers import analysis_worker, reaper


class FakeWorker:
    instances: list[FakeWorker] = []

    def __init__(self) -> None:
        self.worker_id = "worker_fake"
        self.stopped = False
        FakeWorker.instances.append(self)

    def run_forever(self, stop: object) -> None:
        del stop
        self.stopped = True


def test_worker_main_wires_signals_and_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeWorker.instances.clear()
    monkeypatch.setattr(analysis_worker, "AnalysisWorker", FakeWorker)
    monkeypatch.setattr(analysis_worker, "configure_logging", lambda **_: None)
    handled: list[int] = []

    def fake_signal(signum: int, handler: object) -> None:
        del handler
        handled.append(signum)

    monkeypatch.setattr(signal, "signal", fake_signal)
    monkeypatch.setattr(signal, "SIGTERM", signal.SIGINT)

    assert analysis_worker.main() == 0
    assert FakeWorker.instances[0].stopped is True
    assert handled


def test_reaper_main_wires_signals_and_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    stopped: list[bool] = []

    class FakeReaper:
        def __init__(self) -> None:
            self.interval_seconds = 1

        def run_forever(self, stop: object) -> None:
            del stop
            stopped.append(True)

    monkeypatch.setattr(reaper, "Reaper", FakeReaper)
    monkeypatch.setattr(reaper, "configure_logging", lambda **_: None)
    monkeypatch.setattr(signal, "signal", lambda signum, handler: None)

    assert reaper.main() == 0
    assert stopped == [True]


def test_worker_loop_keeps_running_after_an_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.config import Settings

    attempts: list[int] = []

    class FlakyRuns:
        def claim_next(self, worker_id: str) -> None:
            del worker_id
            attempts.append(len(attempts) + 1)
            if len(attempts) == 1:
                raise RuntimeError("transient database error")
            return None

        def heartbeat(self, run_id: str, worker_id: str) -> bool:
            del run_id, worker_id
            return True

    class StopAfterTwo:
        def is_set(self) -> bool:
            return len(attempts) >= 2

        def wait(self, seconds: float) -> None:
            del seconds

    monkeypatch.setattr(analysis_worker, "record_worker_poll", lambda worker_id: None)
    settings = Settings(_env_file=None, worker_poll_seconds=0.001)
    worker = analysis_worker.AnalysisWorker(
        runs=FlakyRuns(),  # type: ignore[arg-type]
        settings=settings,
        worker_id="worker_flaky",
    )

    with caplog.at_level(logging.INFO, logger="tally.worker"):
        worker.run_forever(StopAfterTwo())  # type: ignore[arg-type]

    assert len(attempts) >= 2
    assert any("worker loop error" in record.getMessage() for record in caplog.records)
    assert any("worker draining" in record.getMessage() for record in caplog.records)
