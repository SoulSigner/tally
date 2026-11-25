"""Worker liveness: last poll marker plus a healthcheck CLI.

The worker refreshes `platform.app_meta.worker_last_poll` between runs. A long
stage does not look idle either: the heartbeat keeper keeps `heartbeat_at` fresh
on the locked run, so the healthcheck accepts "fresh poll OR a run we are
currently executing". Docker uses this through `python -m app.workers.healthcheck`.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import text

from app.core.canonical import canonical_json
from app.db.session import get_session_factory, session_scope

WORKER_POLL_KEY = "worker_last_poll"
DEFAULT_MAX_AGE_SECONDS = 90.0
DEFAULT_ACTIVE_RUN_WINDOW_SECONDS = 90.0


def record_worker_poll(worker_id: str, *, now: datetime | None = None) -> None:
    payload = {
        "worker_id": worker_id,
        "at": (now or datetime.now(UTC)).isoformat(timespec="microseconds"),
    }
    with session_scope() as session:
        session.execute(
            text(
                "INSERT INTO platform.app_meta (key, value)"
                " VALUES (:key, :value)"
                " ON CONFLICT (key) DO UPDATE"
                " SET value = EXCLUDED.value, updated_at = now()"
            ),
            {"key": WORKER_POLL_KEY, "value": canonical_json(payload)},
        )


@dataclass(frozen=True, slots=True)
class WorkerHealth:
    ok: bool
    detail: str


def _read_last_poll() -> dict[str, object] | None:
    with get_session_factory()() as session:
        session.execute(text("SELECT 1"))
        raw = session.execute(
            text("SELECT value FROM platform.app_meta WHERE key = :key"),
            {"key": WORKER_POLL_KEY},
        ).scalar_one_or_none()
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _has_active_run(window_seconds: float) -> bool:
    with get_session_factory()() as session:
        return (
            session.execute(
                text(
                    "SELECT 1 FROM platform.analysis_runs"
                    " WHERE locked_by IS NOT NULL"
                    "   AND heartbeat_at IS NOT NULL"
                    "   AND heartbeat_at > now() - make_interval(secs => :window)"
                    " LIMIT 1"
                ),
                {"window": window_seconds},
            ).scalar_one_or_none()
            is not None
        )


def check(
    *,
    max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
    active_run_window_seconds: float = DEFAULT_ACTIVE_RUN_WINDOW_SECONDS,
    now: datetime | None = None,
) -> WorkerHealth:
    moment = now or datetime.now(UTC)
    try:
        payload = _read_last_poll()
        busy = _has_active_run(active_run_window_seconds)
    except Exception as exc:
        return WorkerHealth(False, f"database unreachable: {type(exc).__name__}")

    if payload is None:
        if busy:
            return WorkerHealth(True, "no poll marker yet, but a run is executing")
        return WorkerHealth(False, "worker has not polled yet")

    raw_at = payload.get("at")
    try:
        last_poll = datetime.fromisoformat(str(raw_at))
    except (TypeError, ValueError):
        return WorkerHealth(False, "worker poll marker is unreadable")
    if last_poll.tzinfo is None:
        last_poll = last_poll.replace(tzinfo=UTC)
    age = (moment - last_poll).total_seconds()
    if age <= max_age_seconds:
        return WorkerHealth(True, f"last poll {age:.1f}s ago")
    if busy:
        return WorkerHealth(
            True, f"last poll {age:.0f}s ago, but a run is still executing"
        )
    return WorkerHealth(False, f"last poll {age:.0f}s ago (limit {max_age_seconds:.0f}s)")


def main() -> int:
    max_age = float(
        os.environ.get("WORKER_HEALTH_MAX_AGE_SECONDS", DEFAULT_MAX_AGE_SECONDS)
    )
    health = check(max_age_seconds=max_age)
    print(f"worker healthy={health.ok} detail={health.detail}")
    return 0 if health.ok else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
