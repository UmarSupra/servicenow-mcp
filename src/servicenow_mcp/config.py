"""Configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal

AuthMode = Literal["oauth", "basic"]
Transport = Literal["stdio", "sse"]


@dataclass(frozen=True)
class Config:
    instance_url: str
    auth_mode: AuthMode
    client_id: str | None
    client_secret: str | None
    username: str | None
    password: str | None
    allow_writes: bool
    default_limit: int
    request_timeout: float
    transport: Transport
    host: str
    port: int
    table_allowlist: frozenset[str] = field(default_factory=frozenset)


def load_config() -> Config:
    instance_url = _require("SERVICENOW_INSTANCE_URL").rstrip("/")

    auth_mode = os.environ.get("SERVICENOW_AUTH_MODE", "oauth").lower()
    if auth_mode not in ("oauth", "basic"):
        raise ValueError(
            f"SERVICENOW_AUTH_MODE must be 'oauth' or 'basic', got: {auth_mode!r}"
        )

    client_id = os.environ.get("SERVICENOW_CLIENT_ID") or None
    client_secret = os.environ.get("SERVICENOW_CLIENT_SECRET") or None
    username = os.environ.get("SERVICENOW_USERNAME") or None
    password = os.environ.get("SERVICENOW_PASSWORD") or None

    if auth_mode == "oauth" and not (client_id and client_secret):
        raise ValueError(
            "oauth mode requires SERVICENOW_CLIENT_ID and SERVICENOW_CLIENT_SECRET"
        )
    if auth_mode == "basic" and not (username and password):
        raise ValueError(
            "basic mode requires SERVICENOW_USERNAME and SERVICENOW_PASSWORD"
        )

    allow_writes = os.environ.get("SERVICENOW_MCP_ALLOW_WRITES", "").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    default_limit = int(os.environ.get("SERVICENOW_MCP_DEFAULT_LIMIT", "25"))
    request_timeout = float(os.environ.get("SERVICENOW_MCP_REQUEST_TIMEOUT", "30"))

    transport = os.environ.get("SERVICENOW_MCP_TRANSPORT", "sse").lower()
    if transport not in ("stdio", "sse"):
        raise ValueError(
            f"SERVICENOW_MCP_TRANSPORT must be 'stdio' or 'sse', got: {transport!r}"
        )

    host = os.environ.get("SERVICENOW_MCP_HOST", "0.0.0.0")
    port = int(os.environ.get("SERVICENOW_MCP_PORT", "8080"))

    allowlist_raw = os.environ.get("SERVICENOW_MCP_TABLE_ALLOWLIST", "").strip()
    table_allowlist: frozenset[str] = (
        frozenset(t.strip() for t in allowlist_raw.split(",") if t.strip())
        if allowlist_raw
        else frozenset()
    )

    return Config(
        instance_url=instance_url,
        auth_mode=auth_mode,  # type: ignore[arg-type]
        client_id=client_id,
        client_secret=client_secret,
        username=username,
        password=password,
        allow_writes=allow_writes,
        default_limit=default_limit,
        request_timeout=request_timeout,
        transport=transport,  # type: ignore[arg-type]
        host=host,
        port=port,
        table_allowlist=table_allowlist,
    )


def _require(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise ValueError(f"required env var not set: {name}")
    return val
