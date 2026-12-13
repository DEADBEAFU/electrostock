"""Per-key request rate limiting and structured audit logging."""

import json
import logging
import math
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from starlette.types import ASGIApp, Receive, Scope, Send

from app.security import require_api_key

RATE_LIMIT = 120
RATE_WINDOW_SECONDS = 60

logger = logging.getLogger(
    "uvicorn.error.electrostock.audit"
)


class RequestLimiter:
    def __init__(
        self,
        limit: int = RATE_LIMIT,
        window_seconds: int = RATE_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1 or window_seconds < 1:
            raise ValueError("Invalid rate limit configuration")

        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._lock = Lock()
        self._requests: dict[str, deque[float]] = {}

    def check(self, key_id: str) -> int | None:
        with self._lock:
            now = self._clock()

            requests = self._requests.setdefault(
                key_id,
                deque(),
            )

            cutoff = now - self.window_seconds

            while requests and requests[0] <= cutoff:
                requests.popleft()

            if len(requests) >= self.limit:
                remaining = (
                    requests[0]
                    + self.window_seconds
                    - now
                )

                return max(
                    1,
                    math.ceil(remaining),
                )

            requests.append(now)

            return None


def require_controlled_api_key(
    request: Request,
    key_id: Annotated[str, Depends(require_api_key)],
) -> str:
    request.state.audit_key_id = key_id

    retry_after = (
        request.app.state.rate_limiter.check(key_id)
    )

    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="API key rate limit exceeded",
            headers={
                "Retry-After": str(retry_after),
            },
        )

    return key_id


class AuditMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started_at = datetime.now(UTC)
        started = time.monotonic()
        status_code = 500

        async def send_with_status(message):
            nonlocal status_code

            if message["type"] == "http.response.start":
                status_code = message["status"]

            await send(message)

        try:
            await self.app(
                scope,
                receive,
                send_with_status,
            )

        finally:
            state = scope.get("state", {})
            key_id = state.get("audit_key_id")

            route = scope.get("route")
            endpoint = getattr(route, "path", None)

            if endpoint is None:
                path = scope.get("path", "")

                if path in (
                    "/docs",
                    "/docs/oauth2-redirect",
                    "/redoc",
                    "/openapi.json",
                    "/author",
                    "/health",
                    "/version",
                    "/auth/check",
                ):
                    endpoint = path
                else:
                    endpoint = "<unmatched>"

            record = {
                "event": "http_request",
                "timestamp": started_at.isoformat(),
                "key_id": key_id,
                "method": scope["method"],
                "endpoint": endpoint,
                "status": status_code,
                "duration_ms": round(
                    (time.monotonic() - started) * 1000,
                    2,
                ),
            }

            logger.info(
                "%s",
                json.dumps(
                    record,
                    ensure_ascii=True,
                    separators=(",", ":"),
                ),
            )
