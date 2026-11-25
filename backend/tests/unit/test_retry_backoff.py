"""Unit tests for the stale-run retry backoff schedule.

A worker that keeps dying must not be retried in a tight loop: each requeue
pushes `available_at` further out (5s, 10s, 20s, ... capped) until
`MAX_ATTEMPTS` turns the run into a terminal failure.
"""

from __future__ import annotations

from app.core.backoff import retry_backoff_seconds


def test_first_retry_uses_the_base_delay() -> None:
    assert retry_backoff_seconds(1, base_seconds=5, max_seconds=120) == 5


def test_delay_doubles_per_attempt() -> None:
    delays = [retry_backoff_seconds(attempt, base_seconds=5, max_seconds=120) for attempt in range(1, 5)]

    assert delays == [5, 10, 20, 40]


def test_delay_is_capped() -> None:
    assert retry_backoff_seconds(6, base_seconds=5, max_seconds=120) == 120
    assert retry_backoff_seconds(60, base_seconds=5, max_seconds=120) == 120


def test_zero_or_negative_attempt_is_defensive() -> None:
    assert retry_backoff_seconds(0, base_seconds=5, max_seconds=120) == 5
    assert retry_backoff_seconds(-3, base_seconds=5, max_seconds=120) == 5
