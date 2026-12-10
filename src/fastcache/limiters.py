"""Thread-safe Token Bucket and Sliding Window Log rate limiters."""

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@runtime_checkable
class Limiter(Protocol):
    """Common interface for keyed rate limiters."""

    def allow(self, key: str) -> bool:
        """Return True if a request for ``key`` is allowed, False if rate-limited."""
        ...


@dataclass(slots=True)
class _BucketState:
    tokens: float
    last_refill: float


class TokenBucket:
    """Thread-safe per-key Token Bucket rate limiter.

    Supports bursts up to ``capacity`` while refilling continuously at ``rate``
    tokens per second using a monotonic clock.
    """

    def __init__(
        self,
        rate: float,
        capacity: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if rate <= 0:
            raise ValueError("rate must be positive")
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.rate: float = rate
        self.capacity: int = capacity
        self._clock: Callable[[], float] = clock
        self._buckets: dict[str, _BucketState] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, cost: int = 1) -> bool:
        """Consume ``cost`` tokens for ``key`` if available; return whether allowed."""
        if cost < 0:
            raise ValueError("cost must be non-negative")
        with self._lock:
            now = self._clock()
            state = self._buckets.get(key)
            if state is None:
                state = _BucketState(tokens=float(self.capacity), last_refill=now)
                self._buckets[key] = state
            else:
                elapsed = max(0.0, now - state.last_refill)
                state.tokens = min(float(self.capacity), state.tokens + elapsed * self.rate)
                state.last_refill = now

            if state.tokens >= cost:
                state.tokens -= cost
                return True
            return False

    def reset(self, key: str) -> None:
        """Reset stored bucket state for ``key``."""
        with self._lock:
            self._buckets.pop(key, None)


class SlidingWindowLog:
    """Thread-safe per-key Sliding Window Log rate limiter.

    Tracks exact request timestamps in a deque per key and prunes timestamps
    outside the rolling ``window_seconds`` interval.
    """

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit <= 0:
            raise ValueError("limit must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.limit: int = limit
        self.window_seconds: float = window_seconds
        self._clock: Callable[[], float] = clock
        self._logs: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, cost: int = 1) -> bool:
        """Record ``cost`` events for ``key`` if within the sliding window limit."""
        if cost < 0:
            raise ValueError("cost must be non-negative")
        with self._lock:
            now = self._clock()
            window_start = now - self.window_seconds
            log = self._logs.get(key)
            if log is None:
                log = deque()
                self._logs[key] = log

            while log and log[0] <= window_start:
                log.popleft()

            if len(log) + cost <= self.limit:
                for _ in range(cost):
                    log.append(now)
                return True
            return False

    def reset(self, key: str) -> None:
        """Clear recorded request timestamps for ``key``."""
        with self._lock:
            self._logs.pop(key, None)
