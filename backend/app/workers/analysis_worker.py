"""Analysis worker: claims QUEUED runs with SKIP LOCKED and drives the graph."""

from __future__ import annotations

import logging
import os
import signal
import threading
from typing import Any
from uuid import uuid4

from app.config import Settings, get_settings
from app.graph.nodes import StageDependencies
from app.graph.workflow import build_dependencies, execute_run
from app.services.runs import RunService
from app.workers.heartbeat import HeartbeatKeeper

logger = logging.getLogger("tally.worker")


class AnalysisWorker:
    def __init__(
        self,
        *,
        runs: RunService | None = None,
        deps: StageDependencies | None = None,
        settings: Settings | None = None,
        worker_id: str | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.runs = runs or RunService(settings=self.settings)
        self.deps = deps or build_dependencies(self.runs)
        self.worker_id = worker_id or f"worker_{uuid4().hex[:10]}"

    def run_once(self) -> bool:
        run = self.runs.claim_next(self.worker_id)
        if run is None:
            return False
        logger.info("claimed run %s attempt=%s", run.id, run.attempt)
        keeper = HeartbeatKeeper(
            lambda: self.runs.heartbeat(run.id, self.worker_id),
            self.settings.heartbeat_interval_seconds,
            name=f"heartbeat-{run.id}",
        )
        try:
            with keeper:
                final = execute_run(run, self.deps)
        except Exception:
            logger.exception("run %s crashed", run.id)
            self.runs.mark_stage_failed(
                run.id,
                run.current_stage or "RUNNING",
                code="WORKER_ERROR",
                message="Worker crashed while executing the run",
                status="FAILED",
            )
            return True
        logger.info(
            "run %s finished with status=%s", run.id, final.get("status", "UNKNOWN")
        )
        return True

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        stop = stop_event or threading.Event()
        while not stop.is_set():
            worked = False
            try:
                worked = self.run_once()
            except Exception:
                logger.exception("worker loop error")
            if not worked:
                stop.wait(self.settings.worker_poll_seconds)


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    worker = AnalysisWorker()
    stop = threading.Event()

    def _request_stop(signum: int, frame: Any) -> None:  # noqa: ARG001
        logger.info("stop signal received: %s", signum)
        stop.set()

    signal.signal(signal.SIGINT, _request_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _request_stop)
    logger.info("worker %s started", worker.worker_id)
    worker.run_forever(stop)
    logger.info("worker %s stopped", worker.worker_id)
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
