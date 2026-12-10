# fastcache

Thread-safe, zero-runtime-dependency Python library implementing an $O(1)$ **LRU cache** (`LRUCache`) and two **rate limiters** (`TokenBucket` and `SlidingWindowLog`) behind a common `Limiter` protocol, with an optional pure-ASGI `RateLimitMiddleware` for FastAPI/Starlette.

---

## Architecture

```text
+---------------------------------------------------------------+
|                         LRUCache[K, V]                        |
|  threading.RLock                                              |
|                                                               |
|  _map: dict[K, _Node] --------+                               |
|                               |  O(1) lookup                  |
|                               v                               |
|  [_head] <==> [MRU Node] <==> [ ... ] <==> [LRU Node] <==> [_tail]
|  sentinel                                                sentinel
+---------------------------------------------------------------+

+---------------------------------------------------------------+
|                      Limiter (Protocol)                       |
|                   allow(key: str) -> bool                     |
+-------------------------------+-------------------------------+
                                |
              +-----------------+-----------------+
              v                                   v
+---------------------------+       +---------------------------+
|        TokenBucket        |       |     SlidingWindowLog      |
|  per-key (tokens, last)   |       |   per-key deque[float]    |
|  O(1) memory, allows burst|       | exact rolling window, O(N)|
+---------------------------+       +---------------------------+
              ^                                   ^
              +-----------------+-----------------+
                                |
                    +-----------------------+
                    |  RateLimitMiddleware  |
                    |  (ASGI / FastAPI IP)  |
                    +-----------------------+
```

---

## Setup & Usage

Requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).

```bash
# Install package + dev/benchmark dependencies
uv sync --extra dev

# Run linter, strict type checker, and test suite with coverage
uv run ruff check .
uv run mypy src/
uv run pytest --cov=fastcache --cov-report=term-missing --cov-fail-under=90

# Run benchmarks
uv run pytest benchmarks/ -o "python_files=bench_*.py" --benchmark-only --benchmark-columns=min,max,mean,ops
```

### Quick Example

```python
from fastapi import FastAPI
from fastcache import LRUCache, RateLimitMiddleware, SlidingWindowLog, TokenBucket

cache: LRUCache[str, str] = LRUCache(capacity=1024)
cache.put("session:42", "alice")
user = cache.get("session:42")

tb = TokenBucket(rate=10.0, capacity=20)
sw = SlidingWindowLog(limit=100, window_seconds=60.0)

app = FastAPI()
app.add_middleware(RateLimitMiddleware, limiter=tb)
```

---

## Measured Benchmarks & Coverage

Measured locally on **Python 3.12.16 (Windows x86_64)** using `pytest-benchmark 5.3.1`:

| Benchmark | Min (ns) | Mean (ns) | Throughput (ops/s) |
| --- | ---: | ---: | ---: |
| `LRUCache.get` hit (`capacity=1,000`) | 299.99 | 370.05 | 2,702,300 |
| `LRUCache.get` hit (`capacity=100,000`) | 260.00 | 302.22 | 3,308,800 |
| `LRUCache.put` (`capacity=1,000`) | 413.33 | 589.44 | 1,696,500 |
| `LRUCache.put` (`capacity=100,000`) | 420.00 | 608.75 | 1,642,700 |
| `TokenBucket.allow` | 486.67 | 543.62 | 1,839,500 |
| `SlidingWindowLog.allow` | 399.99 | 519.42 | 1,925,200 |

- **Test suite:** 16/16 passed (including 50-thread, 5-second `LRUCache` stress test and deterministic fake-clock limiter tests).
- **Line coverage:** **98.52%** total (**100%** on `lru.py`, **100%** on `limiters.py`, **91%** on `middleware.py`).

---

## Design Decisions and Trade-offs

1. **Sentinel `head` and `tail` nodes + `__slots__` in `LRUCache`:**
   - Dummy sentinel nodes at both ends of the doubly linked list eliminate `if node.prev is None` and `if node.next is None` special cases in `_remove` and `_add_front`. Every real node always has a non-`None` predecessor and successor, keeping eviction (`_tail.prev`) and promotion (`_head.next`) uniform and less bug-prone.
   - `_Node` defines `__slots__ = ("key", "value", "prev", "next")` to avoid allocating a per-node `__dict__`, reducing memory overhead at 100k+ entries.
   - Built from scratch instead of `functools.lru_cache` (which only caches pure function calls, not arbitrary key/value mutations) or `OrderedDict` (to own the pointer invariants directly).

2. **Token Bucket vs. Sliding Window Log:**
   - **`TokenBucket`** stores only two floats per key (`tokens`, `last_refill`)—$O(1)$ memory and $O(1)$ time per check—and naturally permits short traffic bursts up to `capacity` while enforcing a sustained `rate`.
   - **`SlidingWindowLog`** stores exact timestamps in a `collections.deque` per key ($O(\text{limit})$ memory, amortized $O(1)$ eviction via `popleft()`). It prevents boundary-burst spikes that fixed windows suffer from and gives an exact rolling count, at the cost of higher memory when `limit` is large.

3. **Why `time.monotonic` beats `time.time`:**
   - `time.time()` follows wall-clock time and can jump backward or forward due to NTP sync, manual clock changes, or VM suspend/resume—which would cause negative elapsed times or accidental token refills.
   - `time.monotonic()` is strictly non-decreasing and ideal for measuring elapsed intervals. Injecting `clock` as a constructor parameter lets tests pass a `FakeClock` without `time.sleep()`.

4. **Coarse-grained lock vs. lock striping:**
   - `LRUCache` uses a single `threading.RLock` and each limiter uses a single `threading.Lock` so dict + linked-list / bucket-map mutations remain atomic and simple. Under heavy multi-core contention on independent keys, lock striping across buckets (for rate limiters) would trade higher memory for lower lock contention.
