"""ServiceNow REST API client: auth, retry, Table API helpers."""

from __future__ import annotations

import asyncio
import base64
import logging
import random
import time
from typing import Any

import httpx

from .config import Config
from .request_context import REQUEST_ID_HEADER, current_request_id

log = logging.getLogger(__name__)

# Cap parallel in-flight requests to ServiceNow. An AI agent firing many
# tool calls at once won't trip ServiceNow's own rate limits.
_MAX_CONCURRENT = 10

# One transparent retry on transient errors. Catches the common case where
# ServiceNow returns a 502 mid-call; avoids burning latency on multiple retries.
_MAX_RETRIES = 1

# HTTP statuses worth retrying. 429 included so we back off when SNOW rate-
# limits us; 5xx covers transient server issues.
_RETRY_STATUSES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


class ServiceNowError(Exception):
    """ServiceNow API call failed."""


class ServiceNowClient:
    def __init__(self, cfg: Config):
        self._cfg = cfg
        self._http = httpx.AsyncClient(
            base_url=cfg.instance_url,
            timeout=cfg.request_timeout,
            headers={
                "Accept": "application/json",
                "User-Agent": "servicenow-mcp/1.0",
            },
            # Connection pooling for better performance
            limits=httpx.Limits(
                max_keepalive_connections=20,
                max_connections=50,
                keepalive_expiry=30.0,
            ),
        )
        self._token: str | None = None
        self._token_expires_at: float = 0.0
        self._sem = asyncio.Semaphore(_MAX_CONCURRENT)
        self._request_count = 0
        self._error_count = 0

    async def close(self) -> None:
        await self._http.aclose()

    async def _auth_header(self) -> dict[str, str]:
        if self._cfg.auth_mode == "basic":
            raw = f"{self._cfg.username}:{self._cfg.password}".encode()
            return {"Authorization": "Basic " + base64.b64encode(raw).decode()}
        if self._token and time.time() < self._token_expires_at - 30:
            return {"Authorization": f"Bearer {self._token}"}
        await self._refresh_oauth_token()
        return {"Authorization": f"Bearer {self._token}"}

    async def _refresh_oauth_token(self) -> None:
        log.info("refreshing oauth token")
        r = await self._http.post(
            "/oauth_token.do",
            data={
                "grant_type": "client_credentials",
                "client_id": self._cfg.client_id,
                "client_secret": self._cfg.client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if r.status_code != 200:
            raise ServiceNowError(
                f"oauth token request failed: {r.status_code} {r.text[:200]}"
            )
        body = r.json()
        self._token = body["access_token"]
        self._token_expires_at = time.time() + int(body.get("expires_in", 1800))

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        attempt = 0
        retried_for_401 = False
        last_exc: Exception | None = None
        self._request_count += 1
        
        while True:
            attempt += 1
            try:
                async with self._sem:
                    headers = await self._auth_header()
                    headers[REQUEST_ID_HEADER] = current_request_id()
                    r = await self._http.request(
                        method, path, params=params, json=json, headers=headers
                    )
            except httpx.RequestError as e:
                last_exc = e
                self._error_count += 1
                if attempt > _MAX_RETRIES:
                    log.error(
                        "snow %s %s network error after %d attempts: %s",
                        method, path, attempt, e
                    )
                    raise ServiceNowError(
                        f"{method} {path} network error after {attempt} attempts: {e}"
                    ) from e
                await self._backoff(attempt)
                continue

            if (
                r.status_code == 401
                and not retried_for_401
                and self._cfg.auth_mode == "oauth"
            ):
                retried_for_401 = True
                self._token = None
                continue

            if r.status_code in _RETRY_STATUSES and attempt <= _MAX_RETRIES:
                log.warning(
                    "snow %s %s -> %d (attempt %d/%d), retrying",
                    method,
                    path,
                    r.status_code,
                    attempt,
                    _MAX_RETRIES + 1,
                )
                await self._backoff(attempt)
                continue

            if r.status_code == 404:
                self._error_count += 1
                raise ServiceNowError(f"404 not found: {method} {path}")
            if r.status_code >= 400:
                self._error_count += 1
                log.error(
                    "snow %s %s -> %d: %s",
                    method, path, r.status_code, r.text[:200]
                )
                raise ServiceNowError(
                    f"{method} {path} -> {r.status_code}: {r.text[:500]}"
                )
            if not r.content:
                return {}
            return r.json()

    @staticmethod
    async def _backoff(attempt: int) -> None:
        # Exponential backoff: 0.5, 1.5, 3.5 ... seconds with jitter
        base = 0.5 * (2 ** (attempt - 1))
        jitter = random.uniform(0, 0.25)
        sleep_time = base + jitter
        log.debug("backing off for %.2f seconds (attempt %d)", sleep_time, attempt)
        await asyncio.sleep(sleep_time)
    
    def get_stats(self) -> dict[str, int]:
        """Return client statistics for monitoring."""
        return {
            "total_requests": self._request_count,
            "total_errors": self._error_count,
        }

    async def list_records(
        self,
        table: str,
        *,
        query: str | None = None,
        fields: list[str] | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "sysparm_limit": min(max(limit, 1), 1000),
            "sysparm_offset": max(offset, 0),
            "sysparm_display_value": "all",
            "sysparm_exclude_reference_link": "true",
        }
        if query:
            params["sysparm_query"] = query
        if fields:
            params["sysparm_fields"] = ",".join(fields)
        body = await self._request("GET", f"/api/now/table/{table}", params=params)
        return [_flatten_record(r) for r in body.get("result", [])]

    async def get_record(
        self,
        table: str,
        sys_id: str,
        *,
        fields: list[str] | None = None,
    ) -> dict[str, Any] | None:
        params: dict[str, Any] = {
            "sysparm_display_value": "all",
            "sysparm_exclude_reference_link": "true",
        }
        if fields:
            params["sysparm_fields"] = ",".join(fields)
        try:
            body = await self._request(
                "GET", f"/api/now/table/{table}/{sys_id}", params=params
            )
        except ServiceNowError as e:
            if "404" in str(e):
                return None
            raise
        result = body.get("result")
        return _flatten_record(result) if result else None

    async def create_record(
        self, table: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        body = await self._request(
            "POST", f"/api/now/table/{table}", json=payload
        )
        result = body.get("result", {})
        return _flatten_record(result) if result else {}

    async def update_record(
        self, table: str, sys_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        body = await self._request(
            "PATCH", f"/api/now/table/{table}/{sys_id}", json=payload
        )
        result = body.get("result", {})
        return _flatten_record(result) if result else {}

    async def resolve_by_number(
        self,
        table: str,
        number: str,
        *,
        fields: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Look up a record by its `number` field (e.g. INC0012345)."""
        records = await self.list_records(
            table, query=f"number={number}", fields=fields, limit=1
        )
        return records[0] if records else None


def _flatten_record(record: dict[str, Any]) -> dict[str, Any]:
    """Collapse ServiceNow's `{value, display_value}` pairs into compact form.

    Scalar fields become scalars; reference fields with distinct display names
    become `{sys_id, display}` so the AI keeps both the id (for follow-up
    calls) and the human-readable label (for reasoning).
    """
    out: dict[str, Any] = {}
    for k, v in record.items():
        if isinstance(v, dict) and "value" in v and "display_value" in v:
            value = v.get("value")
            display = v.get("display_value")
            if value == display or display in (None, ""):
                out[k] = value
            elif value in (None, ""):
                out[k] = display
            else:
                out[k] = {"sys_id": value, "display": display}
        else:
            out[k] = v
    return out


def extract_sys_id(record: dict[str, Any] | None) -> str | None:
    """Pull the sys_id from a (possibly flattened) record."""
    if not record:
        return None
    v = record.get("sys_id")
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return v.get("sys_id") or v.get("value")
    return None
