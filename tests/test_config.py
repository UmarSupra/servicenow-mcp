"""Configuration loading and defaults."""

from __future__ import annotations

import pytest

from servicenow_mcp.config import load_config


def test_streamable_http_requires_bearer(monkeypatch):
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_AUTH_MODE", "basic")
    monkeypatch.setenv("SERVICENOW_USERNAME", "u")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "p")
    monkeypatch.delenv("SERVICENOW_MCP_BEARER_TOKEN", raising=False)
    with pytest.raises(ValueError, match="SERVICENOW_MCP_BEARER_TOKEN is required"):
        load_config()


def test_stdio_does_not_require_bearer(monkeypatch):
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_AUTH_MODE", "basic")
    monkeypatch.setenv("SERVICENOW_USERNAME", "u")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "p")
    monkeypatch.setenv("SERVICENOW_MCP_TRANSPORT", "stdio")
    monkeypatch.delenv("SERVICENOW_MCP_BEARER_TOKEN", raising=False)
    cfg = load_config()
    assert cfg.bearer_token is None
    assert cfg.transport == "stdio"


def test_defaults_favor_ini_compatibility(cfg):
    assert cfg.json_response is True
    assert cfg.stateless_http is True
    assert cfg.transport == "streamable-http"
    assert cfg.mcp_path == "/mcp"
    assert cfg.max_concurrent == 10
    assert cfg.max_retries == 2


def test_mcp_path_normalised(env, monkeypatch):
    monkeypatch.setenv("SERVICENOW_MCP_PATH", "v1/mcp")
    cfg = load_config()
    assert cfg.mcp_path == "/v1/mcp"


def test_oauth_requires_credentials(monkeypatch):
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_AUTH_MODE", "oauth")
    monkeypatch.delenv("SERVICENOW_CLIENT_ID", raising=False)
    monkeypatch.delenv("SERVICENOW_CLIENT_SECRET", raising=False)
    with pytest.raises(ValueError, match="oauth mode requires"):
        load_config()
