"""Entry point for `python -m servicenow_mcp`."""

from __future__ import annotations

import contextlib
import logging
import os
import sys

from .auth import BearerAuthMiddleware
from .client import ServiceNowClient
from .config import load_config
from .rate_limit import RateLimitMiddleware
from .request_context import install_log_filter
from .server import build_server


def main() -> None:
    log_level = os.environ.get("SERVICENOW_MCP_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)-7s %(name)s [%(request_id)s] %(message)s",
    )
    install_log_filter()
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

    mcp, client = build_server(cfg)

    if cfg.transport == "streamable-http":
        import uvicorn
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        from .metrics import MetricsMiddleware, get_metrics_response
        from .request_context import RequestIdMiddleware

        mcp.settings.host = cfg.host
        mcp.settings.port = cfg.port
        mcp.settings.streamable_http_path = cfg.mcp_path
        mcp.settings.json_response = cfg.json_response
        mcp.settings.stateless_http = cfg.stateless_http

        app = mcp.streamable_http_app()

        async def healthz(_request):
            return JSONResponse({"status": "ok"})

        async def metrics(_request):
            return get_metrics_response()

        app.router.routes.insert(0, Route("/healthz", healthz, methods=["GET"]))
        app.router.routes.insert(1, Route("/metrics", metrics, methods=["GET"]))

        assert cfg.bearer_token is not None
        
        # Rate limiting (configurable via env)
        rate_limit_rpm = int(os.environ.get("SERVICENOW_MCP_RATE_LIMIT_RPM", "60"))
        rate_limit_burst = int(os.environ.get("SERVICENOW_MCP_RATE_LIMIT_BURST", "10"))
        app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=rate_limit_rpm,
            burst_size=rate_limit_burst,
        )
        
        app.add_middleware(
            BearerAuthMiddleware,
            token=cfg.bearer_token,
            protected_path=cfg.mcp_path,
        )
        app.add_middleware(RequestIdMiddleware)
        app.add_middleware(MetricsMiddleware)

        _wrap_lifespan_with_client_close(app, client)

        log.info(
            "streamable-http endpoint at http://%s:%d%s (json_response=%s stateless=%s)",
            cfg.host,
            cfg.port,
            cfg.mcp_path,
            cfg.json_response,
            cfg.stateless_http,
        )
        uvicorn.run(app, host=cfg.host, port=cfg.port, log_level=log_level.lower())
    else:
        mcp.run(transport="stdio")


def _wrap_lifespan_with_client_close(app, client: ServiceNowClient) -> None:
    """Add `client.close()` to the Starlette app's shutdown phase."""
    original = app.router.lifespan_context

    @contextlib.asynccontextmanager
    async def combined(scope):
        async with original(scope):
            try:
                yield
            finally:
                await client.close()

    app.router.lifespan_context = combined


if __name__ == "__main__":
    main()
