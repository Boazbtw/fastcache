"""Pure ASGI rate-limiting middleware compatible with FastAPI and Starlette."""

import json
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from fastcache.limiters import Limiter

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


def _extract_client_ip(scope: Scope) -> str:
    headers: list[tuple[bytes, bytes]] = scope.get("headers", [])
    for name, value in headers:
        if name.lower() == b"x-forwarded-for":
            first_ip = value.decode("latin-1").split(",")[0].strip()
            if first_ip:
                return first_ip
    client = scope.get("client")
    if isinstance(client, tuple) and client:
        return str(client[0])
    return "unknown"


class RateLimitMiddleware:
    """ASGI middleware enforcing per-client-IP limits via any ``Limiter``."""

    def __init__(
        self,
        app: ASGIApp,
        limiter: Limiter,
        key_func: Callable[[Scope], str] = _extract_client_ip,
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.key_func = key_func

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        key = self.key_func(scope)
        if not self.limiter.allow(key):
            body = json.dumps({"detail": "Rate limit exceeded"}).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)
