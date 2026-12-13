"""P1.3 quote answers (golden-50 M01 / M05 / X01). Offline: price sources are stubbed."""
from datetime import datetime, timedelta

import pytest

from app.chat import quotes
from app.data import public_history as ph


@pytest.fixture(autouse=True)
def _no_model_calls(monkeypatch):
    from app.services.llm_service import llm_service

    def refuse(*a, **k):
        raise AssertionError("model call in an offline test")
    for name in ("json", "complete"):
        monkeypatch.setattr(llm_service, name, refuse)


@pytest.fixture()
def nse(monkeypatch):
    def fake(symbol):
        return {"available": True, "symbol": "INFY", "entity": "Infosys", "exchange": "NSE", "provider_symbol": "INFY.NS",
                "currency": "INR", "price": 1149.5, "previous_close": 1151.2, "as_of": "2026-11-13T10:08+05:30",
                "source": "Yahoo Finance (NSE)", "url": "https://finance.yahoo.com/quote/INFY.NS/"}
    monkeypatch.setattr(ph, "live_quote", fake)


def test_m01_one_price_feeds_text_tile_and_chart(nse):
    out = quotes.stock_quote("What is Infosys trading at?")
    card = out["cards"][0]
    assert "₹1,149.50" in out["answer"] and "Infosys" in out["answer"] and "[M1]" in out["answer"]
    assert card["type"] == "quote" and card["exchange"] == "NSE" and card["symbol"] == "INFY.NS" and card["price"] == 1149.5
    assert card["as_of"] == "2026-11-13 10:08" and out["answer"].count("2026") == 0      # the time is shown once, on the tile
    assert "down 0.15% from the previous close of ₹1,151.20" in out["answer"]
    for audit_words in ("reference observation", "provider", "unavailable", "tile", "the app"):
        assert audit_words not in out["answer"].lower()
    assert out["citations"][0]["citation_id"] == "M1"


@pytest.mark.parametrize("q", ["Why is Infosys falling?", "Compare Infosys and TCS share price", "Infosys share price over the last year",
                               "Should I buy Infosys at this price?", "Infosys news today"])
def test_reasoning_or_history_questions_are_not_the_quote_lane(nse, q):
    assert quotes.stock_quote(q) is None


def test_x01_group_name_asks_which_company():
    out = quotes.group_clarification("What is Tata trading at?")
    assert out and out["answer"].startswith("Which Tata company") and len(out["followups"]) >= 2
    assert all(f.startswith("What is Tata") for f in out["followups"])
    assert quotes.group_clarification("What is Tata Steel trading at?") is None   # a named company is not ambiguous


def test_m05_index_level_from_the_latest_daily_close(monkeypatch):
    from app.data import instruments
    from app.services import markets_today
    # Exercise the history fallback, independently of snapshots populated by
    # other tests. The shared-snapshot path has its own consistency test.
    monkeypatch.setattr(markets_today, 'level', lambda symbol: None)
    today = datetime(2026, 11, 13).date()
    pts = [{"date": (today - timedelta(days=i)).isoformat(), "close": c} for i, c in ((2, 25200.0), (1, 25299.35), (0, 25215.95))]
    monkeypatch.setattr(instruments, "history", lambda sym, days=31: {"available": True, "series": pts, "source": "Yahoo Finance public history",
                                                                     "url": "https://finance.yahoo.com/quote/%5ENSEI/history/", "unit": "points"})
    out = quotes.index_level("Where is the Nifty 50 today?")
    assert out["cards"][0]["type"] == "quote" and out["cards"][0]["symbol"] == "^NSEI" and out["cards"][0]["unit"] == "points"
    assert "25,215.95 points" in out["answer"] and "down 0.33%" in out["answer"] and "₹" not in out["answer"]


def test_live_quote_previous_close_is_yesterday_not_the_window_start(monkeypatch):
    ist = ph.IST
    now = datetime(2026, 11, 13, 10, 8, tzinfo=ist)
    stamps = [int((now - timedelta(days=d)).timestamp()) for d in (4, 3, 2, 1, 0)]
    payload = {"chart": {"result": [{"meta": {"symbol": "INFY.NS", "currency": "INR", "regularMarketPrice": 1149.5,
                                              "regularMarketTime": stamps[-1], "chartPreviousClose": 1181.4},
                                     "timestamp": stamps, "indicators": {"quote": [{"close": [1170, 1165, 1160, 1151.2, 1149.5]}]}}]}}
    monkeypatch.setattr(ph, "_http_json", lambda url, params: (200, payload))
    monkeypatch.setattr(ph, "_now", lambda: now)
    ph._QUOTE_CACHE.clear()
    got = ph.live_quote("INFY.BSE")
    assert got["available"] and got["exchange"] == "NSE" and got["price"] == 1149.5 and got["previous_close"] == 1151.2
