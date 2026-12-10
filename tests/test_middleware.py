from fastapi import FastAPI
from fastapi.testclient import TestClient

from fastcache.limiters import TokenBucket
from fastcache.middleware import RateLimitMiddleware


def test_rate_limit_middleware_allows_and_blocks_by_ip() -> None:
    now = [0.0]
    limiter = TokenBucket(rate=1.0, capacity=2, clock=lambda: now[0])

    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, limiter=limiter)

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"status": "ok"}

    client = TestClient(app)

    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 200
    blocked = client.get("/ping", headers={"X-Forwarded-For": "10.0.0.1"})
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Rate limit exceeded"}

    # Different client IP still allowed
    assert client.get("/ping", headers={"X-Forwarded-For": "10.0.0.2"}).status_code == 200
    # Fallback to ASGI client IP when header absent
    assert client.get("/ping").status_code == 200
