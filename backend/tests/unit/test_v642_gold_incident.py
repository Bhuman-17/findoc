"""October 11 incident: a misspelled gold quote request returned USD/INR.

These tests mock external providers; live network integration remains manual.
"""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

from app.services.market_intents import is_gold_quote_request
from app.services.mcp_service import financial_mcp
from app.services.router_service import query_router
from app.services.guardrails.financial import FinancialGuardrails

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("question", [
    "What is the rate og gold",  # Exact reported typo
    "What is the rate of gold?", "price gold?", "gold price today",
    "how much is 10g gold in INR?", "XAU spot in USD", "convert gold to rupees",
    "how much does one ounce of gold cost?", "gold?",
])
def test_gold_routes_to_gold_never_fx(question):
    assert is_gold_quote_request(question)
    assert query_router.route(question).route == "MCP"
    assert financial_mcp.should_use(question)
    assert financial_mcp._tool_kind(question) == "gold"
    assert FinancialGuardrails().check_input(question).allowed


@pytest.mark.parametrize("question", [
    "What is the USD/INR exchange rate?", "convert EUR to INR",
    "Goldman Sachs revenue and margins", "gold mining annual report revenue",
])
def test_no_false_gold_quote(question):
    assert not is_gold_quote_request(question)
    assert financial_mcp._tool_kind(question) != "gold"


def test_unknown_mcp_query_never_defaults_to_usd_inr():
    assert financial_mcp._tool_kind("I need a market data answer") == "unsupported"


@pytest.mark.asyncio
async def test_mcp_tool_unavailable_never_calls_fx(monkeypatch):
    import app.services.mcp_service as svc
    monkeypatch.setattr(svc, "settings", types.SimpleNamespace(mcp_enabled=True))
    called = []

    async def failing_request(path, params):
        called.append(path)
        raise httpx.HTTPStatusError("503", request=httpx.Request("GET", "http://local/gold"), response=httpx.Response(503))

    monkeypatch.setattr(financial_mcp, "_get", failing_request)
    result = await financial_mcp.query("What is the rate og gold")
    assert called == ["/tools/gold"]
    assert result["tool"] == "get_gold"
    assert not result["evidence"] and result["available"] is False
    assert "gold price" in result["answer"]
    assert "96.64" not in result["answer"]
    assert "http://" not in result["answer"]
    assert "USD/INR" not in result["answer"]


def load_gateway():
    spec = importlib.util.spec_from_file_location("gold_gateway_incident", ROOT / "mcp-server/server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_alpha_vantage_quote_structure_and_safety():
    g = load_gateway()
    gold = g._alpha_gold_payload({"symbol": "GOLD", "price": "3017.45", "unit": "USD/troy ounce", "timestamp": "2026-10-11"})
    assert gold["price_usd_per_oz"] == 3017.45
    assert gold["symbol"] == "XAUUSD"
    with pytest.raises(ValueError):
        g._alpha_gold_payload({"symbol":"GOLD", "price": 96.64, "currency": "INR", "unit": "INR"})
    with pytest.raises(ValueError):
        g._alpha_gold_payload({"symbol":"SILVER", "price": 3017.45})
    with pytest.raises(ValueError):
        g._alpha_gold_payload({"symbol":"GOLD", "price":"nan"})
    with pytest.raises(ValueError):
        g._alpha_gold_payload({"Note": "API rate limit"})


@pytest.mark.asyncio
async def test_alpha_fallback_activated_only_when_configured(monkeypatch):
    g = load_gateway()
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "dummy-key-do-not-log")
    endpoints = []

    class FakeResponse:
        def __init__(self, payload): self.payload = payload
        def raise_for_status(self): return None
        def json(self): return self.payload

    class FakeClient:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url, **kwargs):
            endpoints.append(url)
            if "gold-api" in url: raise httpx.ConnectError("gold API offline")
            if "alphavantage" in url:
                assert kwargs["params"]["function"] == "GOLD_SILVER_SPOT"
                return FakeResponse({"symbol":"GOLD", "price": 3050.0, "unit": "USD/troy ounce", "timestamp":"2026-10-11T10:00"})
            raise AssertionError("Stooq should not be called after a valid Alpha quote")

    monkeypatch.setattr(g.httpx, "AsyncClient", FakeClient)
    value = await g.gold()
    assert len(endpoints) == 2
    assert value["provider"] == "Alpha Vantage GOLD_SILVER_SPOT"
    assert value["price_usd_per_oz"] == 3050.0


@pytest.mark.asyncio
async def test_every_gold_provider_down_returns_503_not_fx(monkeypatch):
    g = load_gateway()
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "dummy-key-do-not-log")
    endpoints = []

    class FakeClient:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url, **kwargs):
            endpoints.append(url)
            if "stooq" in url: raise httpx.ConnectTimeout("stooq slow")
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(g.httpx, "AsyncClient", FakeClient)
    with pytest.raises(HTTPException) as err:
        await g.gold()
    assert err.value.status_code == 503
    assert len(endpoints) == 3
    assert "USD" not in err.value.detail and "96.64" not in err.value.detail


@pytest.mark.asyncio
async def test_stooq_fallback_is_labeled_delayed_not_spot(monkeypatch):
    g = load_gateway()
    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY", raising=False)

    class FakeResponse:
        text = "Symbol,Date,Time,Open,High,Low,Close,Volume\nXAUUSD,2026-10-10,13:00,2990,3010,2980,3001,N/D"
        def raise_for_status(self): pass

    class FakeClient:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, url, **kwargs):
            if "gold-api" in url: raise httpx.ConnectError("offline")
            return FakeResponse()

    monkeypatch.setattr(g.httpx, "AsyncClient", FakeClient)
    result = await g.gold()
    assert result["quote_type"] == "delayed_or_close"
    assert result["price_usd_per_oz"] == 3001
    assert result["as_of"].startswith("2026-10-10")
