"""MCP server wiring: registers all ServiceNow tools."""

from __future__ import annotations

import logging

from mcp.server.fastmcp import FastMCP

from .client import ServiceNowClient
from .config import Config
from .tools import cmdb, changes, generic, incidents, knowledge, problems, users

log = logging.getLogger(__name__)


def build_server(cfg: Config) -> tuple[FastMCP, ServiceNowClient]:
    mcp = FastMCP("servicenow-mcp")
    client = ServiceNowClient(cfg)

    cmdb.register(mcp, client)
    incidents.register(mcp, client, allow_writes=cfg.allow_writes)
    problems.register(mcp, client, allow_writes=cfg.allow_writes)
    changes.register(mcp, client, allow_writes=cfg.allow_writes)
    users.register(mcp, client)
    knowledge.register(mcp, client)
    generic.register(mcp, client, cfg=cfg)

    log.info("tools registered; writes_enabled=%s", cfg.allow_writes)
    return mcp, client
