"""Worker/reaper liveness markers and the healthcheck CLIs.

Each worker writes its own `worker_last_poll:<worker_id>` marker so two workers
do not overwrite each other; the legacy single `worker_last_poll` key is still
read for one release. A long stage does not look idle either: the heartbeat
keeper keeps `heartbeat_at` fresh on the locked run, so the healthcheck accepts
"a fresh poll OR a run currently executing". The reaper writes
`reaper_last_poll` every loop and has its own CLI.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import text

from app.core.canonical import canonical_json
from app.db.session import get_session_factory, session_scope, worker_scope

WORKER_POLL_KEY = "worker_last_poll"
REAPER_POLL_KEY = "reaper_last_poll"
DEFAULT_MAX_AGE_SECONDS = 90.0
DEFAULT_ACTIVE_RUN_WINDOW_SECONDS = 90.0


@dataclass(frozen=True, slots=True)
class WorkerHealth:
    ok: bool
    detail: str


def worker_poll_key(worker_id: str) -> str:
    return f"{WORKER_POLL_KEY}:{worker_id}"


def _write_marker(key: str, payload: dict[str, object]) -> None:
    with worker_scope(), session_scope() as session:
        session.execute(
            text(
                "INSERT INTO platform.app_meta (key, value)"
                " VALUES (:key, :value)"
                " ON CONFLICT (key) DO UPDATE"
                " SET value = EXCLUDED.value, updated_at = now()"
            ),
            {"key": key, "value": canonical_json(payload)},
        )


def record_worker_poll(worker_id: str, *, now: datetime | None = None) -> None:
    _write_marker(
        worker_poll_key(worker_id),
        {
            "worker_id": worker_id,
            "at": (now or datetime.now(UTC)).isoformat(timespec="microseconds"),
        },
    )


def record_reaper_poll(*, now: datetime | None = None) -> None:
    _write_marker(
        REAPER_POLL_KEY,
        {
            "worker_id": "reaper",
            "at": (now or datetime.now(UTC)).isoformat(timespec="microseconds"),
        },
    )


def _parse_marker(raw: object) -> dict[str, object] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(str(raw))
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _read_worker_markers() -> list[tuple[str, dict[str, object] | None]]:
    with worker_scope(), get_session_factory()() as session:
        session.execute(text("SELECT 1"))
        rows = (
            session.execute(
                text(
                    "SELECT key, value FROM platform.app_meta"
                    " WHERE key = :legacy OR key LIKE :prefix"
                ),
                {"legacy": WORKER_POLL_KEY, "prefix": f"{WORKER_POLL_KEY}:%"},
            )
            .mappings()
            .all()
        )
    return [(str(row["key"]), _parse_marker(row["value"])) for row in rows]


def _read_marker(key: str) -> dict[str, object] | None:
    with worker_scope(), get_session_factory()() as session:
        session.execute(text("SELECT 1"))
        raw = session.execute(
            text("SELECT value FROM platform.app_meta WHERE key = :key"),
            {"key": key},
        ).scalar_one_or_none()
    return _parse_marker(raw)


def _marker_moment(payload: dict[str, object]) -> tuple[str, datetime] | None:
    raw_at = payload.get("at")
    try:
        last_poll = datetime.fromisoformat(str(raw_at))
    except (TypeError, ValueError):
        return None
    if last_poll.tzinfo is None:
        last_poll = last_poll.replace(tzinfo=UTC)
    worker_id = str(payload.get("worker_id") or "worker")
    return worker_id, last_poll


def _has_active_run(window_seconds: float) -> bool:
    with worker_scope(), get_session_factory()() as session:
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
        markers = _read_worker_markers()
        busy = _has_active_run(active_run_window_seconds)
    except Exception as exc:
        return WorkerHealth(False, f"database unreachable: {type(exc).__name__}")

    if not markers:
        if busy:
            return WorkerHealth(True, "no poll marker yet, but a run is executing")
        return WorkerHealth(False, "worker has not polled yet")

    observations: list[tuple[float, str]] = []
    unreadable = False
    for _key, payload in markers:
        if payload is None:
            unreadable = True
            continue
        parsed = _marker_moment(payload)
        if parsed is None:
            unreadable = True
            continue
        worker_id, last_poll = parsed
        observations.append(((moment - last_poll).total_seconds(), worker_id))

    if not observations:
        if unreadable:
            return WorkerHealth(False, "worker poll marker is unreadable")
        return WorkerHealth(False, "worker has not polled yet")

    age, worker_id = min(observations)
    if age <= max_age_seconds:
        return WorkerHealth(True, f"last poll {age:.1f}s ago ({worker_id})")
    if busy:
        return WorkerHealth(
            True, f"last poll {age:.0f}s ago, but a run is still executing"
        )
    return WorkerHealth(False, f"last poll {age:.0f}s ago (limit {max_age_seconds:.0f}s)")


def check_reaper(
    *,
    max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
    now: datetime | None = None,
) -> WorkerHealth:
    moment = now or datetime.now(UTC)
    try:
        payload = _read_marker(REAPER_POLL_KEY)
    except Exception as exc:
        return WorkerHealth(False, f"database unreachable: {type(exc).__name__}")

    if payload is None:
        return WorkerHealth(False, "reaper has not polled yet")
    parsed = _marker_moment(payload)
    if parsed is None:
        return WorkerHealth(False, "reaper poll marker is unreadable")
    _worker_id, last_poll = parsed
    age = (moment - last_poll).total_seconds()
    if age <= max_age_seconds:
        return WorkerHealth(True, f"reaper last poll {age:.1f}s ago")
    return WorkerHealth(False, f"reaper last poll {age:.0f}s ago (limit {max_age_seconds:.0f}s)")


def main() -> int:
    max_age = float(
        os.environ.get("WORKER_HEALTH_MAX_AGE_SECONDS", DEFAULT_MAX_AGE_SECONDS)
    )
    health = check(max_age_seconds=max_age)
    print(f"worker healthy={health.ok} detail={health.detail}")
    return 0 if health.ok else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
