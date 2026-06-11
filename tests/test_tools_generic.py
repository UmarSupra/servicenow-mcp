"""Generic query_table tool: allowlist enforcement."""

from __future__ import annotations

import httpx
import pytest
import respx

from servicenow_mcp.client import ServiceNowClient
from servicenow_mcp.server import build_server


async def _call_tool(mcp, name: str, args: dict):
    return await mcp.call_tool(name, args)


async def test_query_table_refuses_non_allowlisted(cfg):
    mcp, client = build_server(cfg)
    try:
        result = await _call_tool(mcp, "query_table", {"table": "sys_user_password"})
        # FastMCP wraps tool returns; pull out the JSON payload.
        payload = _extract_payload(result)
        assert "error" in payload
        assert "not in allowlist" in payload["error"]
    finally:
        await client.close()


@respx.mock
async def test_query_table_allowed_table_calls_snow(cfg):
    respx.get("https://example.service-now.com/api/now/table/incident").mock(
        return_value=httpx.Response(200, json={"result": [{"sys_id": "i1"}]})
    )
    mcp, client = build_server(cfg)
    try:
        result = await _call_tool(mcp, "query_table", {"table": "incident"})
        payload = _extract_payload(result)
        assert payload["count"] == 1
        assert payload["records"][0]["sys_id"] == "i1"
    finally:
        await client.close()


def _extract_payload(result):
    """FastMCP's call_tool returns a tuple (content, structured) in 1.27+."""
    # result is e.g. (list[TextContent], dict). We want the dict.
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
        return result[1]
    if isinstance(result, list):
        # legacy: list of TextContent — parse the first text as json
        import json
        return json.loads(result[0].text)
    raise AssertionError(f"unexpected call_tool return shape: {type(result)!r}")
