"""ServiceNow client: retry on 5xx, write allowlist, concurrency cap."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import respx

from servicenow_mcp.client import ServiceNowClient, ServiceNowError


@pytest.fixture
def fast_cfg(env, monkeypatch):
    from servicenow_mcp.config import load_config

    monkeypatch.setenv("SERVICENOW_MCP_MAX_RETRIES", "2")
    return load_config()


@respx.mock
async def test_retries_5xx_then_succeeds(fast_cfg, monkeypatch):
    # Backoff is fine but slow in CI; squash it.
    monkeypatch.setattr(ServiceNowClient, "_backoff", staticmethod(lambda _a: asyncio.sleep(0)))
    client = ServiceNowClient(fast_cfg)
    route = respx.get("https://example.service-now.com/api/now/table/incident").mock(
        side_effect=[
            httpx.Response(502, text="bad gateway"),
            httpx.Response(503, text="unavailable"),
            httpx.Response(200, json={"result": [{"sys_id": "abc"}]}),
        ]
    )
    out = await client.list_records("incident")
    assert route.call_count == 3
    assert out == [{"sys_id": "abc"}]
    await client.close()


@respx.mock
async def test_gives_up_after_max_retries(fast_cfg, monkeypatch):
    monkeypatch.setattr(ServiceNowClient, "_backoff", staticmethod(lambda _a: asyncio.sleep(0)))
    client = ServiceNowClient(fast_cfg)
    respx.get("https://example.service-now.com/api/now/table/incident").mock(
        return_value=httpx.Response(502, text="bad gateway")
    )
    with pytest.raises(ServiceNowError):
        await client.list_records("incident")
    await client.close()


@respx.mock
async def test_network_error_retried(fast_cfg, monkeypatch):
    monkeypatch.setattr(ServiceNowClient, "_backoff", staticmethod(lambda _a: asyncio.sleep(0)))
    client = ServiceNowClient(fast_cfg)
    respx.get("https://example.service-now.com/api/now/table/incident").mock(
        side_effect=[
            httpx.ConnectError("conn refused"),
            httpx.Response(200, json={"result": []}),
        ]
    )
    out = await client.list_records("incident")
    assert out == []
    await client.close()


async def test_write_allowlist_blocks_unknown_table(cfg):
    client = ServiceNowClient(cfg)
    with pytest.raises(ServiceNowError, match="write refused"):
        await client.create_record("sys_user", {"name": "x"})
    with pytest.raises(ServiceNowError, match="write refused"):
        await client.update_record("sys_user", "abc", {"name": "x"})
    await client.close()


@respx.mock
async def test_write_allowlist_permits_incident(cfg):
    client = ServiceNowClient(cfg)
    respx.post("https://example.service-now.com/api/now/table/incident").mock(
        return_value=httpx.Response(201, json={"result": {"sys_id": "abc", "number": "INC0001"}})
    )
    out = await client.create_record("incident", {"short_description": "x"})
    assert out["sys_id"] == "abc"
    await client.close()


@respx.mock
async def test_concurrency_cap_serialises(env, monkeypatch):
    from servicenow_mcp.config import load_config

    monkeypatch.setenv("SERVICENOW_MCP_MAX_CONCURRENT", "1")
    cfg = load_config()
    client = ServiceNowClient(cfg)

    in_flight = 0
    peak = 0
    sync_lock = asyncio.Lock()

    async def slow_response(_request):
        nonlocal in_flight, peak
        async with sync_lock:
            in_flight += 1
            peak = max(peak, in_flight)
        await asyncio.sleep(0.05)
        async with sync_lock:
            in_flight -= 1
        return httpx.Response(200, json={"result": []})

    respx.get("https://example.service-now.com/api/now/table/incident").mock(
        side_effect=slow_response
    )
    await asyncio.gather(*(client.list_records("incident") for _ in range(5)))
    assert peak == 1
    await client.close()
