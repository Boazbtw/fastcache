import concurrent.futures
import threading
import time

import pytest

from fastcache.lru import LRUCache, _Node


def _assert_invariants(cache: LRUCache[object, object]) -> None:
    """Verify dict size matches both forward and backward linked-list traversals."""
    forward_keys: list[object] = []
    curr = cache._head.next
    while curr is not None and curr is not cache._tail:
        forward_keys.append(curr.key)
        curr = curr.next
    assert curr is cache._tail

    backward_keys: list[object] = []
    curr = cache._tail.prev
    while curr is not None and curr is not cache._head:
        backward_keys.append(curr.key)
        curr = curr.prev
    assert curr is cache._head

    assert forward_keys == list(reversed(backward_keys))
    assert len(forward_keys) == len(cache._map)
    assert len(forward_keys) <= cache.capacity
    assert set(forward_keys) == set(cache._map.keys())


def test_invalid_capacity_raises() -> None:
    with pytest.raises(ValueError, match="positive"):
        LRUCache(0)
    with pytest.raises(ValueError, match="positive"):
        LRUCache(-5)


def test_node_uses_slots() -> None:
    node = _Node("a", 1)
    assert not hasattr(node, "__dict__")


def test_get_miss_returns_none() -> None:
    cache: LRUCache[str, int] = LRUCache(2)
    assert cache.get("missing") is None
    assert "missing" not in cache
    assert len(cache) == 0


def test_capacity_one_eviction_order() -> None:
    cache: LRUCache[str, int] = LRUCache(1)
    cache.put("a", 1)
    assert cache.get("a") == 1
    cache.put("b", 2)
    assert cache.get("a") is None
    assert cache.get("b") == 2
    assert cache.keys() == ["b"]
    _assert_invariants(cache)  # type: ignore[arg-type]


def test_update_existing_moves_to_front() -> None:
    cache: LRUCache[str, int] = LRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 10)  # 'a' is now MRU, 'b' is LRU
    assert cache.keys() == ["a", "b"]
    cache.put("c", 3)  # should evict 'b'
    assert cache.get("b") is None
    assert cache.get("a") == 10
    assert cache.get("c") == 3
    _assert_invariants(cache)  # type: ignore[arg-type]


def test_get_promotes_and_evicts_true_lru() -> None:
    cache: LRUCache[str, int] = LRUCache(3)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("c", 3)
    assert cache.get("a") == 1  # order: a, c, b
    cache.put("d", 4)  # evicts 'b'
    assert "b" not in cache
    assert cache.keys() == ["d", "a", "c"]
    _assert_invariants(cache)  # type: ignore[arg-type]


def test_delete_and_clear() -> None:
    cache: LRUCache[str, int] = LRUCache(3)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.delete("a") is True
    assert cache.delete("a") is False
    assert "a" not in cache
    assert len(cache) == 1
    cache.clear()
    assert len(cache) == 0
    assert cache.keys() == []
    _assert_invariants(cache)  # type: ignore[arg-type]


def test_concurrency_50_threads_for_5_seconds() -> None:
    cache: LRUCache[int, int] = LRUCache(64)
    stop_event = threading.Event()
    errors: list[BaseException] = []

    def worker(worker_id: int) -> None:
        i = 0
        try:
            while not stop_event.is_set():
                key = (worker_id * 17 + i) % 128
                if i % 3 == 0:
                    cache.put(key, i)
                elif i % 3 == 1:
                    cache.get(key)
                else:
                    cache.delete(key)
                i += 1
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=50) as pool:
        futures = [pool.submit(worker, idx) for idx in range(50)]
        time.sleep(5.0)
        stop_event.set()
        for fut in futures:
            fut.result()

    assert errors == []
    _assert_invariants(cache)  # type: ignore[arg-type]
