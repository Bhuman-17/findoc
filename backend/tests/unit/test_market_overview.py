"""Market overview (design v2 p5/p18): validation, dropping bad symbols, cache TTLs, auth (offline)."""
from datetime import datetime

import pytest

from app.data import market_overview as mo


def _chart(symbol, price=101.0, prev=100.0, n=20, currency="INR"):
    base = int(datetime(2026, 11, 12, 9, 15, tzinfo=mo.IST).timestamp())
    return {"chart": {"result": [{"meta": {"symbol": symbol, "currency": currency, "regularMarketPrice": price, "chartPreviousClose": prev},
                                  "timestamp": [base + 300 * i for i in range(n)],
                                  "indicators": {"quote": [{"close": [100 + i * 0.1 for i in range(n)]}]}}]}}


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    from app.services import cache_service
    monkeypatch.setattr(cache_service, "enabled", lambda: False)
    mo._CACHE.clear()
    yield
    mo._CACHE.clear()


def test_parse_validates_symbol_currency_and_prices():
    ok = mo.parse_intraday("^NSEI", _chart("^NSEI"))
    assert ok["change_pct"] == 1.0 and len(ok["intraday"]) == 20 and ok["intraday"][0]["time"] == "09:15"
    assert mo.parse_intraday("^NSEI", _chart("^BSESN")) is None              # answered for another symbol
    assert mo.parse_intraday("^NSEI", _chart("^NSEI", currency="USD")) is None
    assert mo.parse_intraday("^NSEI", _chart("^NSEI", price=float("nan"))) is None
    assert mo.parse_intraday("^NSEI", _chart("^NSEI", prev=0)) is None
    assert mo.parse_intraday("^NSEI", _chart("^NSEI", n=1)) is None           # no intraday line from one point
    assert mo.parse_intraday("^NSEI", None) is None


def test_overview_drops_failing_symbols_and_ranks_movers(monkeypatch):
    from app.investment.universe import UNIVERSE
    calls = []

    def fake(url, params):
        sym = url.rsplit("/", 1)[-1]
        calls.append(sym)
        if sym in ("^INDIAVIX", "^CNXIT"):
            return 404, None                                                   # dropped, never estimated
        if sym.endswith(".NS"):
            return 200, _chart(sym, price=100 + (hash(sym) % 7) - 3, prev=100)
        return 200, _chart(sym)
    monkeypatch.setattr(mo, "_http_json", fake)
    o = mo.overview()
    assert [i["label"] for i in o["indices"]] == ["Nifty 50", "Sensex", "Nifty Bank"]
    assert "IT" not in [s["label"] for s in o["sectors"]] and len(o["sectors"]) == 5
    assert all("intraday" not in s for s in o["sectors"])
    movers = o["gainers"] + o["losers"]
    assert all(m["symbol"] in UNIVERSE and not m["symbol"].endswith(".NS") for m in movers)
    assert sum(1 for c in calls if c.endswith(".NS")) <= mo.MAX_MOVERS
    changes = [m["change_pct"] for m in o["gainers"]]
    assert changes == sorted(changes, reverse=True)
    n = len(calls)
    mo.overview()
    assert len(calls) == n                                                     # served from cache


def test_cache_ttl_follows_market_hours():
    assert mo.ttl(datetime(2026, 11, 12, 10, 0, tzinfo=mo.IST)) == 300         # Thursday, open
    assert mo.ttl(datetime(2026, 11, 12, 16, 0, tzinfo=mo.IST)) == 12 * 3600   # after the close
    assert mo.ttl(datetime(2026, 11, 14, 11, 0, tzinfo=mo.IST)) == 12 * 3600   # Saturday
    assert mo.market_open(datetime(2026, 11, 12, 9, 15, tzinfo=mo.IST)) and not mo.market_open(datetime(2026, 11, 12, 9, 14, tzinfo=mo.IST))


def test_overview_route_requires_sign_in_and_is_budgeted():
    from pathlib import Path
    from app.core.rate_limit import bucket_for
    src = (Path(__file__).resolve().parents[2] / "app" / "api" / "market_history.py").read_text(encoding="utf-8")
    assert "def market_overview(user: CurrentUser = Depends(get_current_user))" in src
    assert bucket_for("GET", "/api/market/overview") == "chat"
