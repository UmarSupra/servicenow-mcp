"""Prometheus-style metrics endpoint for monitoring."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Dict

from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

log = logging.getLogger(__name__)


class MetricsCollector:
    """Collect basic metrics for monitoring and alerting."""

    def __init__(self) -> None:
        self.request_count: Dict[str, int] = defaultdict(int)
        self.request_duration_sum: Dict[str, float] = defaultdict(float)
        self.error_count: Dict[str, int] = defaultdict(int)
        self.start_time = time.time()

    def record_request(self, method: str, path: str, status: int, duration: float) -> None:
        """Record a completed request."""
        key = f"{method}_{path}"
        self.request_count[key] += 1
        self.request_duration_sum[key] += duration
        if status >= 400:
            self.error_count[key] += 1

    def get_metrics(self) -> str:
        """Generate Prometheus-style metrics output."""
        uptime = time.time() - self.start_time
        lines = [
            "# HELP servicenow_mcp_uptime_seconds Time since server started",
            "# TYPE servicenow_mcp_uptime_seconds gauge",
            f"servicenow_mcp_uptime_seconds {uptime:.2f}",
            "",
            "# HELP servicenow_mcp_requests_total Total number of requests",
            "# TYPE servicenow_mcp_requests_total counter",
        ]
        
        for key, count in self.request_count.items():
            lines.append(f'servicenow_mcp_requests_total{{endpoint="{key}"}} {count}')
        
        lines.extend([
            "",
            "# HELP servicenow_mcp_request_duration_seconds_sum Sum of request durations",
            "# TYPE servicenow_mcp_request_duration_seconds_sum counter",
        ])
        
        for key, duration_sum in self.request_duration_sum.items():
            lines.append(f'servicenow_mcp_request_duration_seconds_sum{{endpoint="{key}"}} {duration_sum:.3f}')
        
        lines.extend([
            "",
            "# HELP servicenow_mcp_errors_total Total number of error responses",
            "# TYPE servicenow_mcp_errors_total counter",
        ])
        
        for key, errors in self.error_count.items():
            lines.append(f'servicenow_mcp_errors_total{{endpoint="{key}"}} {errors}')
        
        return "\n".join(lines) + "\n"


# Global metrics collector
_metrics = MetricsCollector()


class MetricsMiddleware:
    """Middleware to collect request metrics."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        method = request.method
        path = request.url.path
        start_time = time.time()
        status_code = 200

        async def send_with_metrics(message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message.get("status", 200)
            await send(message)

        try:
            await self.app(scope, receive, send_with_metrics)
        finally:
            duration = time.time() - start_time
            _metrics.record_request(method, path, status_code, duration)


def get_metrics_response() -> PlainTextResponse:
    """Generate metrics response for /metrics endpoint."""
    return PlainTextResponse(_metrics.get_metrics(), media_type="text/plain")

# Made with Bob
