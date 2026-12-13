"""Offline regression cases for history failover and company-performance planning."""
from datetime import timedelta

import pytest

from app.data import instruments, public_history as ph
from app.chat.router import decide_from_calls
from app.services.chat_agent import PlanCall, finalize_calls


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    from app.services import cache_service
    monkeypatch.setattr(cache_service, "enabled", lambda: False)
    monkeypatch.setattr(ph, "_HIST_CACHE", {})
    monkeypatch.setattr(ph.time, "sleep", lambda seconds: None)


def payload(symbol, currency="INR", bad=None):
    days = [ph._now().date() - timedelta(days=i) for i in range(9, -1, -1)]
    closes = [80.0 + i for i in range(10)]
    if bad is not None:
        closes[0] = bad
    return {"chart": {"result": [{"meta": {"symbol": symbol, "currency": currency},
            "timestamp": [int(ph.datetime(d.year, d.month, d.day, tzinfo=ph.IST).timestamp()) for d in days],
            "indicators": {"quote": [{"close": closes}]}}]}}


@pytest.mark.parametrize("symbol", ["INR=X", "^GSPC", "INFY.NS"])
@pytest.mark.parametrize("failure", [None, {"chart": {"result": []}}, {"chart": {"result": None}}])
def test_empty_primary_uses_alternate_host(monkeypatch, symbol, failure):
    calls = []
    currency = "USD" if symbol == "^GSPC" else "INR"
    def transport(url, params):
        calls.append(url)
        return 200, failure if "query1." in url else payload(symbol, currency)
    monkeypatch.setattr(ph, "_http_json", transport)
    got = ph._yahoo_chart_series(symbol, "1y", currency)
    assert got and len(got["pairs"]) == 10
    assert len(calls) == 2 and "query2." in calls[1]
    assert all(url.endswith("/" + symbol) for url in calls)


@pytest.mark.parametrize("bad_payload", [payload("WRONG"), payload("INR=X", "USD"), payload("INR=X", bad=-1)])
def test_fallback_keeps_identity_currency_and_price_checks(monkeypatch, bad_payload):
    monkeypatch.setattr(ph, "_http_json", lambda *args: (200, bad_payload))
    assert not instruments.history("INR=X", 366)["available"]


@pytest.mark.parametrize("symbol", ["INR=X", "^NSEI", "INFY"])
def test_last_good_cached_series_survives_transport_outage(monkeypatch, symbol):
    fetch = instruments.history if symbol != "INFY" else ph.daily_closes
    ticker = symbol if symbol != "INFY" else "INFY.NS"
    calls = []
    def transport(url, params):
        calls.append(url)
        return 200, payload(ticker)
    monkeypatch.setattr(ph, "_http_json", transport)
    first = fetch(symbol, 366)
    assert first["available"]
    monkeypatch.setattr(ph, "_http_json", lambda *args: pytest.fail("Good history must be reused from cache"))
    assert fetch(symbol, 366)["series"] == first["series"]
    assert len(calls) == 1


def test_all_instrument_sources_fail_honestly(monkeypatch):
    calls = []
    def transport(url, params):
        calls.append(url)
        return 200, {"chart": {"result": []}}
    monkeypatch.setattr(ph, "_http_json", transport)
    got = instruments.history("^NSEI", 366)
    assert not got["available"] and "unavailable" in got["reason"]
    assert len(calls) == 2


@pytest.mark.parametrize("question", [
    "How is Infosys performing lately?",
    "How is HDFC Bank doing this quarter?",
    "What is the outlook for TCS?",
    "Tell me about Tata Steel earnings results",
])
@pytest.mark.parametrize("model_calls", [[], [{"name": "market_data", "args": {"query": "share price"}}]])
def test_company_health_includes_research(question, model_calls):
    decision = decide_from_calls(question, model_calls, document_labels=[])
    assert decision.route == "research"
    tools = [c.tool for c in decision.plan.calls]
    assert any(t in tools for t in ("web_search", "company_research"))


def test_quote_only_and_concept_questions_do_not_get_company_news():
    calls = finalize_calls("Infosys share price", [PlanCall(tool="market_data", query="Infosys share price")], [])
    assert [c.tool for c in calls] == ["market_data"]
    assert decide_from_calls("What are earnings results?", [], document_labels=[]).route == "general"


def test_existing_search_is_not_duplicated():
    calls = finalize_calls("How is Infosys doing lately?", [PlanCall(tool="web_search", query="Infosys results")], [])
    assert sum(c.tool == "web_search" for c in calls) == 1


def test_document_scoped_company_questions_get_no_extra_web_search():
    calls = finalize_calls("What were Infosys results in the annual report?", [PlanCall(tool="document_metrics", query="results")], ["Infosys AR"])
    assert all(c.tool != "web_search" for c in calls)
