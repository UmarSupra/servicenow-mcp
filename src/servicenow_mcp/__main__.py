"""Entry point for `python -m servicenow_mcp`."""

from __future__ import annotations

import logging
import os
import sys

from .config import load_config
from .server import build_server


def main() -> None:
    log_level = os.environ.get("SERVICENOW_MCP_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)-7s %(name)s %(message)s",
    )
    log = logging.getLogger("servicenow_mcp")

    try:
        cfg = load_config()
    except ValueError as e:
        log.error("configuration error: %s", e)
        sys.exit(2)

    log.info(
        "starting servicenow-mcp instance=%s auth=%s writes=%s transport=%s",
        cfg.instance_url,
        cfg.auth_mode,
        cfg.allow_writes,
        cfg.transport,
    )

    mcp = build_server(cfg)
    if cfg.transport == "sse":
        mcp.settings.host = cfg.host
        mcp.settings.port = cfg.port
        mcp.run(transport="sse")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
