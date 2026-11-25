"""Periodic heartbeat keeper for long-running worker stages.

The worker only writes `heartbeat_at` when it claims a run or starts a stage.
A single stage can run longer than `stale_heartbeat_seconds` (a slow LLM call,
a large execute batch), which lets the reaper requeue a run that is still
executing. The keeper refreshes the heartbeat from a daemon thread for the
duration of the stage, using the worker's short-lived sessions so no database
transaction is held between beats.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

logger = logging.getLogger("tally.heartbeat")

Beat = Callable[[], bool]


class HeartbeatKeeper:
    """Refresh a run heartbeat on a fixed interval until stopped."""

    def __init__(
        self,
        beat: Beat,
        interval_seconds: float,
        *,
        name: str = "tally-heartbeat",
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        self._beat = beat
        self._interval = float(interval_seconds)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)

    @property
    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def start(self) -> None:
        if self._thread.is_alive():
            raise RuntimeError("heartbeat keeper is already running")
        if self._stop.is_set():
            raise RuntimeError("heartbeat keeper has already been stopped")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=max(1.0, self._interval * 2))
            if self._thread.is_alive():
                logger.warning("heartbeat thread did not stop within the timeout")

    def __enter__(self) -> HeartbeatKeeper:
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.stop()

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                owns_run = self._beat()
            except Exception:
                # A transient database error must not silently stop the keepalive.
                logger.warning("heartbeat refresh failed; retrying next interval", exc_info=True)
                continue
            if not owns_run:
                logger.warning("run is no longer owned by this worker; heartbeat stopped")
                break
