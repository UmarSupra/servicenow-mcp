"""Request id middleware: inbound passthrough, mint when absent, echo on response."""

from __future__ import annotations

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from servicenow_mcp.request_context import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
    current_request_id,
)


def _build_app() -> Starlette:
    async def handler(_request):
        return PlainTextResponse(current_request_id())

    app = Starlette(routes=[Route("/echo", handler, methods=["GET"])])
    app.add_middleware(RequestIdMiddleware)
    return app


def test_inbound_id_is_used():
    with TestClient(_build_app()) as client:
        r = client.get("/echo", headers={REQUEST_ID_HEADER: "abc-123"})
    assert r.status_code == 200
    assert r.text == "abc-123"
    assert r.headers[REQUEST_ID_HEADER] == "abc-123"


def test_minted_when_absent():
    with TestClient(_build_app()) as client:
        r = client.get("/echo")
    assert r.status_code == 200
    body = r.text
    assert body and body != "-"
    assert r.headers[REQUEST_ID_HEADER] == body


def test_blank_inbound_is_replaced():
    with TestClient(_build_app()) as client:
        r = client.get("/echo", headers={REQUEST_ID_HEADER: "   "})
    assert r.status_code == 200
    assert r.text not in ("", "   ", "-")
