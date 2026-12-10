import concurrent.futures
import itertools
import threading

import pytest

from fastcache.limiters import Limiter, SlidingWindowLog, TokenBucket


class FakeClock:
    """Deterministic clock backed by itertools.count for zero-sleep tests."""

    def __init__(self, start: float = 0.0, step: float = 0.0) -> None:
        self._now = start
        self._step = step
        self._ticks = itertools.count(0)

    def __call__(self) -> float:
        idx = next(self._ticks)
        if idx > 0:
            self._now += self._step
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def test_limiters_satisfy_protocol() -> None:
    tb = TokenBucket(rate=5.0, capacity=5)
    sw = SlidingWindowLog(limit=5, window_seconds=1.0)
    assert isinstance(tb, Limiter)
    assert isinstance(sw, Limiter)


def test_token_bucket_validation() -> None:
    with pytest.raises(ValueError, match="rate"):
        TokenBucket(rate=0, capacity=5)
    with pytest.raises(ValueError, match="capacity"):
        TokenBucket(rate=1.0, capacity=0)
    tb = TokenBucket(rate=1.0, capacity=2)
    with pytest.raises(ValueError, match="cost"):
        tb.allow("k", cost=-1)


def test_token_bucket_burst_refill_and_isolation() -> None:
    clock = FakeClock(start=100.0)
    limiter = TokenBucket(rate=2.0, capacity=3, clock=clock)

    assert limiter.allow("alice") is True
    assert limiter.allow("alice") is True
    assert limiter.allow("alice") is True
    assert limiter.allow("alice") is False  # bucket empty

    # Different key has its own independent bucket
    assert limiter.allow("bob") is True

    # Advance 0.5s -> +1.0 token at rate 2/s
    clock.advance(0.5)
    assert limiter.allow("alice") is True
    assert limiter.allow("alice") is False

    # Advance 10s -> capped at capacity=3
    clock.advance(10.0)
    assert limiter.allow("alice", cost=3) is True
    assert limiter.allow("alice") is False

    limiter.reset("alice")
    assert limiter.allow("alice") is True


def test_token_bucket_stepped_clock_with_itertools() -> None:
    # Advances 0.5s on every call after the first
    clock = FakeClock(start=0.0, step=0.5)
    limiter = TokenBucket(rate=1.0, capacity=2, clock=clock)
    assert limiter.allow("k") is True  # t=0.0: 2.0 -> 1.0
    assert limiter.allow("k") is True  # t=0.5: 1.5 -> 0.5
    assert limiter.allow("k") is True  # t=1.0: 1.0 -> 0.0
    assert limiter.allow("k") is False  # t=1.5: 0.5 < 1.0


def test_sliding_window_validation() -> None:
    with pytest.raises(ValueError, match="limit"):
        SlidingWindowLog(limit=0, window_seconds=1.0)
    with pytest.raises(ValueError, match="window_seconds"):
        SlidingWindowLog(limit=1, window_seconds=0.0)
    sw = SlidingWindowLog(limit=2, window_seconds=1.0)
    with pytest.raises(ValueError, match="cost"):
        sw.allow("k", cost=-1)


def test_sliding_window_rolling_expiry_and_reset() -> None:
    clock = FakeClock(start=10.0)
    limiter = SlidingWindowLog(limit=3, window_seconds=5.0, clock=clock)

    assert limiter.allow("u1") is True  # t=10
    clock.advance(1.0)
    assert limiter.allow("u1") is True  # t=11
    clock.advance(1.0)
    assert limiter.allow("u1") is True  # t=12
    assert limiter.allow("u1") is False  # window [7..12] full (3 events)
    assert limiter.allow("u2") is True  # isolated key

    # Advance to t=15.0: event at t=10.0 expires (10 <= 15 - 5)
    clock.advance(3.0)
    assert limiter.allow("u1") is True
    assert limiter.allow("u1") is False

    limiter.reset("u1")
    assert limiter.allow("u1", cost=2) is True


def test_limiters_thread_safety() -> None:
    tb = TokenBucket(rate=1000.0, capacity=50)
    sw = SlidingWindowLog(limit=50, window_seconds=60.0)
    barrier = threading.Barrier(20)

    def hit_tb() -> bool:
        barrier.wait()
        return tb.allow("shared")

    def hit_sw() -> bool:
        barrier.wait()
        return sw.allow("shared")

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        tb_results = list(pool.map(lambda _: hit_tb(), range(20)))
    assert sum(tb_results) == 20

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        sw_results = list(pool.map(lambda _: hit_sw(), range(20)))
    assert sum(sw_results) == 20
