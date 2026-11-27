"""Reaper: requeues runs whose worker heartbeat expired."""

from __future__ import annotations

import logging
import os
import signal
import threading
from typing import Any

from app.config import Settings, get_settings
from app.core.logging import configure_logging
from app.services.runs import RunService
from app.workers.health import record_reaper_poll

logger = logging.getLogger("tally.reaper")


class Reaper:
    def __init__(
        self,
        *,
        runs: RunService | None = None,
        settings: Settings | None = None,
        interval_seconds: float = 30.0,
    ) -> None:
        self.settings = settings or get_settings()
        self.runs = runs or RunService(settings=self.settings)
        self.interval_seconds = interval_seconds

    def run_once(self) -> int:
        recovered = 0
        try:
            recovered = self.runs.recover_stale()
        finally:
            # Liveness is about the loop still running, not about recovering
            # something on this pass; a failing query must still restart cleanly.
            try:
                record_reaper_poll()
            except Exception:
                logger.warning("could not record the reaper poll marker")
        if recovered:
            logger.warning(
                "requeued stale runs",
                extra={"event": "runs.requeued", "recovered": recovered},
            )
        return recovered

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        stop = stop_event or threading.Event()
        while not stop.is_set():
            try:
                self.run_once()
            except Exception:
                logger.exception("reaper loop error")
            stop.wait(self.interval_seconds)


def main() -> int:
    configure_logging(level=os.environ.get("LOG_LEVEL", "INFO"))
    reaper = Reaper()
    stop = threading.Event()

    def _request_stop(signum: int, frame: Any) -> None:  # noqa: ARG001
        logger.info("stop signal received: %s", signum)
        stop.set()

    signal.signal(signal.SIGINT, _request_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _request_stop)
    logger.info("reaper started (interval=%ss)", reaper.interval_seconds)
    reaper.run_forever(stop)
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
