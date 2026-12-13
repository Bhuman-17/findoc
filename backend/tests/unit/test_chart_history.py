"""Answer-chart price history: source order, validation and caching (offline, mocked HTTP)."""
from datetime import timedelta

import pytest

from app.data import public_history as ph


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    from app.services import cache_service
    monkeypatch.setattr(cache_service, "enabled", lambda: False)
    ph._HIST_CACHE.clear()
    yield
    ph._HIST_CACHE.clear()


def _days(n, newest_age=0):
    today = ph._now().date()
    return [today - timedelta(days=newest_age + k) for k in range(n - 1, -1, -1)]


def _yahoo(ticker, n=40, currency="INR", newest_age=0, bad=None):
    dates = _days(n, newest_age)
    stamps = [int(ph.datetime(d.year, d.month, d.day, 15, 30, tzinfo=ph.IST).timestamp()) for d in dates]
    closes = [800.0 + i for i in range(n)]
    if bad is not None:
        closes[2] = bad
    return {"chart": {"result": [{"meta": {"symbol": ticker, "currency": currency, "longName": "Test Co"},
                                  "timestamp": stamps, "indicators": {"quote": [{"close": closes}]}}]}}


def _twelve(symbol, n=40):
    return {"status": "ok", "meta": {"symbol": symbol, "currency": "INR", "name": "Test Co"},
            "values": [{"datetime": d.isoformat(), "close": str(900 + i)} for i, d in enumerate(reversed(_days(n)))]}


def _alpha(symbol, n=40):
    return {"Meta Data": {"2. Symbol": symbol + ".BSE"},
            "Time Series (Daily)": {d.isoformat(): {"4. close": str(700 + i)} for i, d in enumerate(_days(n))}}


class Net:
    """Mock for _http_json: maps a URL/ticker key to a response and counts calls."""
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, params):
        key = url.rsplit("/", 1)[-1] if "yahoo" in url else ("twelvedata" if "twelvedata" in url else "alphavantage")
        self.calls.append(key)
        got = self.routes.get(key)
        return (200, got) if got is not None else (404, None)


def _keys(monkeypatch, twelve="", alpha=""):
    from app.core.settings import settings
    monkeypatch.setattr(settings, "twelve_data_api_key", twelve, raising=False)
    monkeypatch.setattr(settings, "alpha_vantage_api_key", alpha, raising=False)


def test_yahoo_ns_is_first_and_reports_its_source(monkeypatch):
    _keys(monkeypatch)
    net = Net({"TMPV.NS": _yahoo("TMPV.NS")})
    monkeypatch.setattr(ph, "_http_json", net)
    got = ph.daily_closes("TMPV", 366)
    assert got["available"] and got["source"] == "Yahoo Finance public history" and got["interval"] == "daily"
    assert got["provider_symbol"] == "TMPV.NS" and got["exchange"] == "NSE" and len(got["series"]) == 40
    dates = [p["date"] for p in got["series"]]
    assert dates == sorted(dates) and len(set(dates)) == len(dates)
    assert net.calls == ["TMPV.NS"]


def test_falls_back_in_order_yahoo_bo_then_twelve_then_alpha(monkeypatch):
    _keys(monkeypatch, twelve="k1", alpha="k2")
    net = Net({"TMPV.BO": _yahoo("TMPV.BO")})
    monkeypatch.setattr(ph, "_http_json", net)
    assert ph.daily_closes("TMPV", 366)["provider_symbol"] == "TMPV.BO"
    ph._HIST_CACHE.clear()
    net = Net({"twelvedata": _twelve("TMPV")})
    monkeypatch.setattr(ph, "_http_json", net)
    got = ph.daily_closes("TMPV", 366)
    assert got["source"] == "Twelve Data" and net.calls == ["TMPV.NS", "TMPV.NS", "TMPV.BO", "TMPV.BO", "twelvedata"]
    ph._HIST_CACHE.clear()
    net = Net({"alphavantage": _alpha("TMPV")})
    monkeypatch.setattr(ph, "_http_json", net)
    got = ph.daily_closes("TMPV", 366)
    assert got["source"] == "Alpha Vantage" and got["exchange"] == "BSE" and len(got["series"]) == 40
    assert net.calls == ["TMPV.NS", "TMPV.NS", "TMPV.BO", "TMPV.BO", "twelvedata", "alphavantage"]


def test_keyless_providers_are_skipped_without_a_call(monkeypatch):
    _keys(monkeypatch)
    net = Net({})
    monkeypatch.setattr(ph, "_http_json", net)
    assert ph.daily_closes("TMPV", 366)["available"] is False
    assert net.calls == ["TMPV.NS", "TMPV.NS", "TMPV.BO", "TMPV.BO"]


@pytest.mark.parametrize("payload", [
    _yahoo("TMPV.NS", n=4),                      # fewer than 5 points
    _yahoo("TMPV.NS", newest_age=15),            # newest point older than 10 days
    _yahoo("TMPV.NS", currency="USD"),           # wrong currency
    _yahoo("OTHER.NS"),                          # provider answered for another symbol
    _yahoo("TMPV.NS", bad=-1.0),                 # non-positive price
    _yahoo("TMPV.NS", bad=float("nan")),         # non-finite price
])
def test_invalid_series_are_rejected(monkeypatch, payload):
    _keys(monkeypatch)
    monkeypatch.setattr(ph, "_http_json", Net({"TMPV.NS": payload}))
    assert ph.daily_closes("TMPV", 366)["available"] is False


def test_success_cached_12h_and_failure_cached_10min(monkeypatch):
    _keys(monkeypatch)
    net = Net({"TMPV.NS": _yahoo("TMPV.NS")})
    monkeypatch.setattr(ph, "_http_json", net)
    ph.daily_closes("TMPV", 366)
    ph.daily_closes("TMPV", 30)              # same 1y span: served from cache, re-sliced
    assert net.calls == ["TMPV.NS"]
    expiry = ph._HIST_CACHE["yahoo:v2:TMPV.NS:1y"][0] - ph.time.monotonic()
    assert ph.HIST_OK_TTL - 60 < expiry <= ph.HIST_OK_TTL
    ph._HIST_CACHE.clear()
    net = Net({})
    monkeypatch.setattr(ph, "_http_json", net)
    ph.daily_closes("TMPV", 366)
    ph.daily_closes("TMPV", 366)
    assert net.calls == ["TMPV.NS", "TMPV.NS", "TMPV.BO", "TMPV.BO"]   # failures not retried within 10 minutes
    expiry = ph._HIST_CACHE["yahoo:v2:TMPV.NS:1y"][0] - ph.time.monotonic()
    assert ph.HIST_FAIL_TTL - 60 < expiry <= ph.HIST_FAIL_TTL


def test_redis_is_used_when_enabled(monkeypatch):
    from app.services import cache_service
    store = {}

    class FakeRedis:
        def get(self, k):
            return store.get(k)

        def set(self, k, v, ex):
            store[k] = (v.encode() if isinstance(v, str) else v)
            assert k.startswith("findoc:hist:") and ex in (ph.HIST_OK_TTL, ph.HIST_FAIL_TTL)
    monkeypatch.setattr(cache_service, "enabled", lambda: True)
    monkeypatch.setattr(cache_service, "client", lambda: FakeRedis())
    _keys(monkeypatch)
    net = Net({"TMPV.NS": _yahoo("TMPV.NS")})
    monkeypatch.setattr(ph, "_http_json", net)
    ph.daily_closes("TMPV", 366)
    assert "findoc:hist:yahoo:v2:TMPV.NS:1y" in store
    ph._HIST_CACHE.clear()                   # a new process: Redis answers, no provider call
    assert ph.daily_closes("TMPV", 366)["available"] and net.calls == ["TMPV.NS"]


def test_weekly_provider_chain_is_the_last_fallback(monkeypatch):
    from app.investment import market_data as imd
    from app.investment.universe import UNIVERSE
    _keys(monkeypatch)
    monkeypatch.setitem(UNIVERSE, "HDFCBANK", {**UNIVERSE.get("HDFCBANK", {}), "name": "HDFC Bank", "exchange": "BSE",
                                               "provider_symbol": "HDFCBANK.BSE", "public_symbol": "HDFCBANK.BO"})
    monkeypatch.setattr(ph, "_http_json", Net({}))
    today = ph._now().date()
    weekly = [{"date": (today - timedelta(days=7 * k)).isoformat(), "adjusted_close": 800.0 + k} for k in range(20, 0, -1)]
    monkeypatch.setattr(imd, "weekly_history", lambda *a, **k: {"available": True, "source": "Twelve Data", "series": weekly})
    got = ph.daily_closes("HDFCBANK", 60)
    assert got["available"] and got["interval"] == "weekly" and got["source"] == "Twelve Data"


def test_unknown_ticker_text_is_refused_before_any_call(monkeypatch):
    net = Net({})
    monkeypatch.setattr(ph, "_http_json", net)
    assert ph.daily_closes("../x", 30)["available"] is False and net.calls == []


def test_quote_ranges_only_when_present_finite_and_ordered(monkeypatch):
    _keys(monkeypatch)
    good = _yahoo("TMPV.NS")
    good["chart"]["result"][0]["meta"].update({"regularMarketDayLow": 293.6, "regularMarketDayHigh": 301.85,
                                               "fiftyTwoWeekLow": 259.1, "fiftyTwoWeekHigh": 411.4})
    monkeypatch.setattr(ph, "_http_json", Net({"TMPV.NS": good}))
    assert ph.daily_closes("TMPV", 366)["ranges"] == {"day": {"low": 293.6, "high": 301.85}, "week52": {"low": 259.1, "high": 411.4}}
    ph._HIST_CACHE.clear()
    bad = _yahoo("TMPV.NS")
    bad["chart"]["result"][0]["meta"].update({"regularMarketDayLow": float("nan"), "regularMarketDayHigh": 301.0,
                                              "fiftyTwoWeekLow": 420.0, "fiftyTwoWeekHigh": 300.0})
    monkeypatch.setattr(ph, "_http_json", Net({"TMPV.NS": bad}))
    assert ph.daily_closes("TMPV", 366)["ranges"] == {}       # NaN and low > high are left out
