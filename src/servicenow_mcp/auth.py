"""Inbound bearer-token authentication for the streamable-http transport."""

from __future__ import annotations

import hmac
import logging
from typing import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

log = logging.getLogger(__name__)


class BearerAuthMiddleware:
    """Require `Authorization: Bearer <token>` on requests under `protected_path`.

    Comparison is constant-time so timing cannot leak the token. Health checks
    or other paths outside `protected_path` are passed through untouched.
    """

    def __init__(self, app: ASGIApp, token: str, protected_path: str) -> None:
        self.app = app
        self._token = token
        self._protected_path = protected_path.rstrip("/") or "/"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if not (path == self._protected_path or path.startswith(self._protected_path + "/")):
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        header = request.headers.get("authorization", "")
        scheme, _, presented = header.partition(" ")
        if scheme.lower() != "bearer" or not presented or not hmac.compare_digest(
            presented.strip(), self._token
        ):
            log.warning(
                "rejected unauthenticated request to %s from %s",
                path,
                request.client.host if request.client else "unknown",
            )
            response = JSONResponse(
                {"error": "unauthorized", "detail": "missing or invalid bearer token"},
                status_code=401,
                headers={"WWW-Authenticate": 'Bearer realm="servicenow-mcp"'},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
