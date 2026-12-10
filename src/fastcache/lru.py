"""Thread-safe O(1) LRU cache implemented with a hash map and doubly linked list."""

import threading
from collections.abc import Hashable
from typing import Generic, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


class _Node(Generic[K, V]):
    """Doubly linked list node storing a cache entry."""

    __slots__ = ("key", "value", "prev", "next")

    def __init__(self, key: K | None = None, value: V | None = None) -> None:
        self.key: K | None = key
        self.value: V | None = value
        self.prev: _Node[K, V] | None = None
        self.next: _Node[K, V] | None = None


class LRUCache(Generic[K, V]):
    """Thread-safe Least Recently Used (LRU) cache with O(1) get and put.

    Uses an explicit doubly linked list with sentinel head/tail nodes paired with
    a Python dict for O(1) key lookup and recency updates.
    """

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.capacity: int = capacity
        self._map: dict[K, _Node[K, V]] = {}
        self._head: _Node[K, V] = _Node()
        self._tail: _Node[K, V] = _Node()
        self._head.next = self._tail
        self._tail.prev = self._head
        self._lock = threading.RLock()

    def _remove(self, node: _Node[K, V]) -> None:
        prev_node = node.prev
        next_node = node.next
        assert prev_node is not None and next_node is not None
        prev_node.next = next_node
        next_node.prev = prev_node
        node.prev = None
        node.next = None

    def _add_front(self, node: _Node[K, V]) -> None:
        first = self._head.next
        assert first is not None
        node.prev = self._head
        node.next = first
        first.prev = node
        self._head.next = node

    def get(self, key: K) -> V | None:
        """Return value for key and promote it to most-recently-used, or None on miss."""
        with self._lock:
            node = self._map.get(key)
            if node is None:
                return None
            self._remove(node)
            self._add_front(node)
            return node.value

    def put(self, key: K, value: V) -> None:
        """Insert or update key, evicting the least-recently-used entry on overflow."""
        with self._lock:
            existing = self._map.get(key)
            if existing is not None:
                existing.value = value
                self._remove(existing)
                self._add_front(existing)
                return

            if len(self._map) >= self.capacity:
                lru = self._tail.prev
                assert lru is not None and lru is not self._head and lru.key is not None
                self._remove(lru)
                del self._map[lru.key]

            node = _Node(key=key, value=value)
            self._map[key] = node
            self._add_front(node)

    def delete(self, key: K) -> bool:
        """Remove key from the cache if present. Returns True if removed."""
        with self._lock:
            node = self._map.pop(key, None)
            if node is None:
                return False
            self._remove(node)
            return True

    def clear(self) -> None:
        """Remove all entries from the cache."""
        with self._lock:
            self._map.clear()
            self._head.next = self._tail
            self._tail.prev = self._head

    def keys(self) -> list[K]:
        """Return keys ordered from most-recently-used to least-recently-used."""
        with self._lock:
            ordered: list[K] = []
            curr = self._head.next
            while curr is not None and curr is not self._tail:
                assert curr.key is not None
                ordered.append(curr.key)
                curr = curr.next
            return ordered

    def __len__(self) -> int:
        with self._lock:
            return len(self._map)

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._map
