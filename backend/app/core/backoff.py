"""Exponential backoff for stale-run retries.

`recover_stale()` used to re-queue a run with `available_at = now()`, so a run
whose worker kept dying was retried in a tight loop. The delay now doubles per
attempt and is capped, which leaves the system time to recover and keeps the
queue from starving healthy runs.
"""

from __future__ import annotations


def retry_backoff_seconds(attempt: int, *, base_seconds: float, max_seconds: float) -> int:
    """Delay before the next claim attempt; `attempt` is the 1-based attempt count."""
    if attempt < 1:
        attempt = 1
    delay = float(base_seconds) * (2 ** (attempt - 1))
    return int(min(delay, float(max_seconds)))
