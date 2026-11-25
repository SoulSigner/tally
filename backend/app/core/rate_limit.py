"""In-process sliding-window rate limiting.

The demo runs one API instance, so an in-process limiter is enough and keeps
Redis out of the stack (plan Q3). The limiter is deliberately small:

* `hit(key)` records an attempt and returns whether it is allowed;
* `peek(key)` answers without consuming quota (used before a login attempt);
* the clock is injectable so windows are tested without sleeping.

Multi-instance deployments would need a shared store; that is documented as a
known limitation rather than silently assumed away.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from time import monotonic

DEFAULT_LOGIN_FAILURE_LIMIT = 5
DEFAULT_LOGIN_FAILURE_WINDOW_SECONDS = 900
DEFAULT_CREATE_RUN_LIMIT = 30
DEFAULT_CREATE_RUN_WINDOW_SECONDS = 60


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class SlidingWindowLimiter:
    def __init__(
        self,
        *,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self.limit = limit
        self.window_seconds = window_seconds

    def configure(self, *, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.reset()

    def _prune(self, hits: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while hits and hits[0] <= cutoff:
            hits.popleft()

    def _decision(self, hits: deque[float], now: float, *, allowed: bool) -> RateLimitDecision:
        if allowed:
            return RateLimitDecision(
                allowed=True,
                remaining=max(0, self.limit - len(hits)),
                retry_after_seconds=0,
            )
        oldest = hits[0] if hits else now
        retry_after = max(1, math.ceil(self.window_seconds - (now - oldest)))
        return RateLimitDecision(
            allowed=False,
            remaining=0,
            retry_after_seconds=retry_after,
        )

    def hit(self, key: str) -> RateLimitDecision:
        now = self._clock()
        hits = self._hits.setdefault(key, deque())
        self._prune(hits, now)
        if len(hits) >= self.limit:
            return self._decision(hits, now, allowed=False)
        hits.append(now)
        return self._decision(hits, now, allowed=True)

    def peek(self, key: str) -> RateLimitDecision:
        now = self._clock()
        hits = self._hits.get(key)
        if hits is None:
            return RateLimitDecision(
                allowed=True,
                remaining=self.limit,
                retry_after_seconds=0,
            )
        self._prune(hits, now)
        if len(hits) >= self.limit:
            return self._decision(hits, now, allowed=False)
        return RateLimitDecision(
            allowed=True,
            remaining=max(0, self.limit - len(hits)),
            retry_after_seconds=0,
        )

    def reset_key(self, key: str) -> None:
        self._hits.pop(key, None)

    def reset(self) -> None:
        self._hits.clear()


@lru_cache(maxsize=1)
def get_login_limiter() -> SlidingWindowLimiter:
    return SlidingWindowLimiter(
        limit=DEFAULT_LOGIN_FAILURE_LIMIT,
        window_seconds=DEFAULT_LOGIN_FAILURE_WINDOW_SECONDS,
    )


@lru_cache(maxsize=1)
def get_create_limiter() -> SlidingWindowLimiter:
    return SlidingWindowLimiter(
        limit=DEFAULT_CREATE_RUN_LIMIT,
        window_seconds=DEFAULT_CREATE_RUN_WINDOW_SECONDS,
    )
