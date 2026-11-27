"""Healthcheck CLI for the reaper process.

    python -m app.workers.reaper_healthcheck

Exits non-zero when the reaper has not refreshed `reaper_last_poll` inside the
age limit, so Compose can restart a hung reaper.
"""

from __future__ import annotations

import os

from app.workers.health import DEFAULT_MAX_AGE_SECONDS, check_reaper


def main() -> int:
    max_age = float(
        os.environ.get("WORKER_HEALTH_MAX_AGE_SECONDS", DEFAULT_MAX_AGE_SECONDS)
    )
    health = check_reaper(max_age_seconds=max_age)
    print(f"reaper healthy={health.ok} detail={health.detail}")
    return 0 if health.ok else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
