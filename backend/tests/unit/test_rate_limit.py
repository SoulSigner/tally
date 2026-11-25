"""Unit tests for the in-process sliding-window limiter.

The demo runs a single API instance, so an in-process limiter is enough and
keeps the stack free of Redis (see plan Q3). The clock is injectable so the
window can be tested without sleeping.
"""

from __future__ import annotations

from app.core.rate_limit import SlidingWindowLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_allows_requests_up_to_the_limit() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60, clock=clock)

    decisions = [limiter.hit("user:1") for _ in range(3)]

    assert [decision.allowed for decision in decisions] == [True, True, True]
    assert decisions[0].remaining == 2
    assert decisions[-1].remaining == 0


def test_blocks_the_request_after_the_limit_with_a_retry_after() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, clock=clock)
    limiter.hit("user:1")
    limiter.hit("user:1")

    blocked = limiter.hit("user:1")

    assert blocked.allowed is False
    assert 0 < blocked.retry_after_seconds <= 60


def test_window_expiry_frees_the_key_again() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, clock=clock)
    limiter.hit("user:1")
    limiter.hit("user:1")
    assert limiter.hit("user:1").allowed is False

    clock.advance(61)

    assert limiter.hit("user:1").allowed is True


def test_keys_are_independent() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60, clock=clock)
    assert limiter.hit("ip:1|a@x.test").allowed is True

    assert limiter.hit("ip:1|a@x.test").allowed is False
    assert limiter.hit("ip:2|a@x.test").allowed is True


def test_peek_does_not_consume_quota_and_reset_key_clears_it() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(limit=1, window_seconds=60, clock=clock)

    assert limiter.peek("user:1").allowed is True
    assert limiter.peek("user:1").allowed is True
    assert limiter.hit("user:1").allowed is True
    assert limiter.peek("user:1").allowed is False

    limiter.reset_key("user:1")

    assert limiter.peek("user:1").allowed is True


def test_configure_replaces_the_policy() -> None:
    clock = FakeClock()
    limiter = SlidingWindowLimiter(limit=100, window_seconds=60, clock=clock)
    limiter.configure(limit=1, window_seconds=30)

    assert limiter.hit("user:1").allowed is True
    blocked = limiter.hit("user:1")
    assert blocked.allowed is False
    assert blocked.retry_after_seconds <= 30
