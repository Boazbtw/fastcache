from typing import Any

from fastcache.limiters import SlidingWindowLog, TokenBucket


def test_bench_token_bucket_allow(benchmark: Any) -> None:
    limiter = TokenBucket(rate=1_000_000.0, capacity=1_000_000)
    counter = 0

    def op() -> bool:
        nonlocal counter
        counter += 1
        return limiter.allow(f"user-{counter & 1023}")

    benchmark(op)


def test_bench_sliding_window_allow(benchmark: Any) -> None:
    limiter = SlidingWindowLog(limit=1_000_000, window_seconds=60.0)
    counter = 0

    def op() -> bool:
        nonlocal counter
        counter += 1
        return limiter.allow(f"user-{counter & 1023}")

    benchmark(op)
