"""Shared pytest fixtures."""

from __future__ import annotations

import os
from typing import Iterator

import pytest

from servicenow_mcp.config import Config, load_config


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Pre-populated env that satisfies load_config()."""
    monkeypatch.setenv("SERVICENOW_INSTANCE_URL", "https://example.service-now.com")
    monkeypatch.setenv("SERVICENOW_AUTH_MODE", "basic")
    monkeypatch.setenv("SERVICENOW_USERNAME", "user")
    monkeypatch.setenv("SERVICENOW_PASSWORD", "pass")
    monkeypatch.setenv("SERVICENOW_MCP_BEARER_TOKEN", "test-token")
    return monkeypatch


@pytest.fixture
def cfg(env) -> Config:
    return load_config()
