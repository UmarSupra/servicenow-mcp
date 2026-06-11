"""ServiceNow client: retry on transient errors, outbound concurrency cap."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import respx

from servicenow_mcp.client import ServiceNowClient, ServiceNowError


@respx.mock
async def test_retries_once_then_succeeds(cfg, monkeypatch):
    monkeypatch.setattr(ServiceNowClient, "_backoff", staticmethod(lambda _a: asyncio.sleep(0)))
    client = ServiceNowClient(cfg)
    route = respx.get("https://example.service-now.com/api/now/table/incident").mock(
        side_effect=[
            httpx.Response(502, text="bad gateway"),
            httpx.Response(200, json={"result": [{"sys_id": "abc"}]}),
        ]
    )
    out = await client.list_records("incident")
    assert route.call_count == 2
    assert out == [{"sys_id": "abc"}]
    await client.close()


@respx.mock
async def test_gives_up_after_one_retry(cfg, monkeypatch):
    monkeypatch.setattr(ServiceNowClient, "_backoff", staticmethod(lambda _a: asyncio.sleep(0)))
    client = ServiceNowClient(cfg)
    route = respx.get("https://example.service-now.com/api/now/table/incident").mock(
        return_value=httpx.Response(502, text="bad gateway")
    )
    with pytest.raises(ServiceNowError):
        await client.list_records("incident")
    assert route.call_count == 2  # initial + 1 retry
    await client.close()


@respx.mock
async def test_network_error_retried(cfg, monkeypatch):
    monkeypatch.setattr(ServiceNowClient, "_backoff", staticmethod(lambda _a: asyncio.sleep(0)))
    client = ServiceNowClient(cfg)
    respx.get("https://example.service-now.com/api/now/table/incident").mock(
        side_effect=[
            httpx.ConnectError("conn refused"),
            httpx.Response(200, json={"result": []}),
        ]
    )
    out = await client.list_records("incident")
    assert out == []
    await client.close()


@respx.mock
async def test_4xx_not_retried(cfg, monkeypatch):
    monkeypatch.setattr(ServiceNowClient, "_backoff", staticmethod(lambda _a: asyncio.sleep(0)))
    client = ServiceNowClient(cfg)
    route = respx.get("https://example.service-now.com/api/now/table/incident").mock(
        return_value=httpx.Response(400, text="bad query")
    )
    with pytest.raises(ServiceNowError):
        await client.list_records("incident")
    assert route.call_count == 1
    await client.close()


@respx.mock
async def test_concurrency_cap_serialises(cfg, monkeypatch):
    # Force a tiny cap so the test runs fast.
    monkeypatch.setattr("servicenow_mcp.client._MAX_CONCURRENT", 1)
    client = ServiceNowClient(cfg)
    # The semaphore was created in __init__, so patch the instance one too.
    client._sem = asyncio.Semaphore(1)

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
