"""Per-request correlation id: inbound header, outbound header, log records."""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "x-request-id"

request_id: ContextVar[str] = ContextVar("request_id", default="-")


def current_request_id() -> str:
    return request_id.get()


class RequestIdMiddleware:
    """Bind X-Request-Id for the duration of each HTTP request.

    Uses the inbound header if the caller supplied one (so end-to-end traces
    line up); otherwise mints a uuid4. Always echoed back on the response.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        rid = _extract_request_id(scope) or uuid.uuid4().hex
        token = request_id.set(rid)

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.encode(), rid.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id.reset(token)


def _extract_request_id(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name.decode().lower() == REQUEST_ID_HEADER:
            v = value.decode().strip()
            if v:
                return v
    return None


class RequestIdLogFilter(logging.Filter):
    """Stamp every log record with the current request id (or '-')."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


def install_log_filter() -> None:
    """Add the filter to the root logger so every record carries request_id."""
    filt = RequestIdLogFilter()
    root = logging.getLogger()
    for handler in root.handlers:
        handler.addFilter(filt)
