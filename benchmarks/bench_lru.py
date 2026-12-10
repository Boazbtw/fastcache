from typing import Any

import pytest

from fastcache.lru import LRUCache


@pytest.mark.parametrize("capacity", [1_000, 100_000])
def test_bench_lru_put(benchmark: Any, capacity: int) -> None:
    cache: LRUCache[int, int] = LRUCache(capacity)
    counter = 0

    def op() -> None:
        nonlocal counter
        cache.put(counter % (capacity * 2), counter)
        counter += 1

    benchmark(op)


@pytest.mark.parametrize("capacity", [1_000, 100_000])
def test_bench_lru_get_hit(benchmark: Any, capacity: int) -> None:
    cache: LRUCache[int, int] = LRUCache(capacity)
    for i in range(capacity):
        cache.put(i, i)
    counter = 0

    def op() -> int | None:
        nonlocal counter
        key = counter % capacity
        counter += 1
        return cache.get(key)

    benchmark(op)
