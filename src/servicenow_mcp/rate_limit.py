"""Rate limiting middleware for inbound requests."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Dict, Tuple

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

log = logging.getLogger(__name__)


class RateLimitMiddleware:
    """Token bucket rate limiter per client IP.
    
    Prevents abuse and protects ServiceNow from excessive requests.
    Configurable via environment variables.
    """

    def __init__(
        self,
        app: ASGIApp,
        requests_per_minute: int = 60,
        burst_size: int = 10,
    ) -> None:
        self.app = app
        self.rate = requests_per_minute / 60.0  # requests per second
        self.burst = burst_size
        # client_ip -> (tokens, last_update_time)
        self._buckets: Dict[str, Tuple[float, float]] = defaultdict(
            lambda: (float(burst_size), time.time())
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        client_ip = self._get_client_ip(request)

        if not self._allow_request(client_ip):
            log.warning("rate limit exceeded for client %s", client_ip)
            response = JSONResponse(
                {
                    "error": "rate_limit_exceeded",
                    "detail": f"Maximum {int(self.rate * 60)} requests per minute exceeded",
                },
                status_code=429,
                headers={"Retry-After": "60"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)

    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP, respecting X-Forwarded-For for proxied requests."""
        # Check X-Forwarded-For header (Alibaba Cloud SLB adds this)
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            # Take the first IP (original client)
            return forwarded.split(",")[0].strip()
        
        # Check X-Real-IP header
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()
        
        # Fall back to direct connection IP
        return request.client.host if request.client else "unknown"

    def _allow_request(self, client_ip: str) -> bool:
        """Token bucket algorithm: refill tokens over time, consume one per request."""
        now = time.time()
        tokens, last_update = self._buckets[client_ip]

        # Refill tokens based on time elapsed
        elapsed = now - last_update
        tokens = min(self.burst, tokens + elapsed * self.rate)

        # Try to consume a token
        if tokens >= 1.0:
            self._buckets[client_ip] = (tokens - 1.0, now)
            return True
        else:
            self._buckets[client_ip] = (tokens, now)
            return False

# Made with Bob
