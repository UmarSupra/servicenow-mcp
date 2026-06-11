"""Bearer auth middleware contract."""

from __future__ import annotations

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from servicenow_mcp.auth import BearerAuthMiddleware


def _build_app(token: str, protected_path: str = "/mcp") -> Starlette:
    async def mcp_handler(_request):
        return PlainTextResponse("mcp-ok")

    async def health_handler(_request):
        return PlainTextResponse("health-ok")

    app = Starlette(
        routes=[
            Route("/mcp", mcp_handler, methods=["POST"]),
            Route("/healthz", health_handler, methods=["GET"]),
        ]
    )
    app.add_middleware(BearerAuthMiddleware, token=token, protected_path=protected_path)
    return app


def test_no_header_is_401():
    with TestClient(_build_app("secret")) as client:
        r = client.post("/mcp")
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


def test_wrong_token_is_401():
    with TestClient(_build_app("secret")) as client:
        r = client.post("/mcp", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_wrong_scheme_is_401():
    with TestClient(_build_app("secret")) as client:
        r = client.post("/mcp", headers={"Authorization": "Basic secret"})
    assert r.status_code == 401


def test_correct_token_passes_through():
    with TestClient(_build_app("secret")) as client:
        r = client.post("/mcp", headers={"Authorization": "Bearer secret"})
    assert r.status_code == 200
    assert r.text == "mcp-ok"


def test_unprotected_path_skips_auth():
    with TestClient(_build_app("secret")) as client:
        r = client.get("/healthz")
    assert r.status_code == 200
    assert r.text == "health-ok"


def test_www_authenticate_header_on_401():
    with TestClient(_build_app("secret")) as client:
        r = client.post("/mcp")
    assert "WWW-Authenticate" in r.headers
    assert r.headers["WWW-Authenticate"].startswith("Bearer")
