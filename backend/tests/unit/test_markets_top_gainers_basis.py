"""Markets "Top gainers": the day change must come from one price basis (offline, recorded Yahoo shapes).

Regression for the live bug of 27-29 Nov 2026: Tech Mahindra showed as the top Nifty 50 gainer at +95.60 %
(price 1,813.90). Yahoo's chart meta.regularMarketPrice was still unadjusted while its daily bars were already
adjusted for a corporate action, and the old code divided the meta price by the bar close.
"""
from datetime import datetime, timezone

import pytest

from app.services import markets_today as svc


def _ts(y, m, d, hh, mm):
    """Unix time for an IST wall-clock time (IST = UTC+5:30)."""
    return int(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp()) - (5 * 3600 + 30 * 60)


def _chart(symbol, meta_price, quote_time, bars):
    return {"chart": {"result": [{
        "meta": {"symbol": symbol, "currency": "INR", "regularMarketPrice": meta_price,
                 "chartPreviousClose": bars[0][1], "regularMarketTime": quote_time},
        "timestamp": [t for t, _ in bars],
        "indicators": {"quote": [{"close": [c for _, c in bars]}]},
    }]}}


TECHM_27_NOV = _chart(
    "TECHM.NS", 1813.9, _ts(2026, 11, 27, 15, 30),
    [(_ts(2026, 11, 25, 9, 15), 900.6), (_ts(2026, 11, 26, 9, 15), 927.35), (_ts(2026, 11, 27, 9, 15), 906.95)])


@pytest.fixture
def serve(monkeypatch):
    def install(payloads):
        monkeypatch.setattr(svc, "_http_json", lambda url, params: (200, payloads[url.rsplit("/", 1)[-1]]))
    return install


def test_tech_mahindra_unadjusted_meta_price_is_not_a_95_percent_gainer(serve):
    serve({"TECHM.NS": TECHM_27_NOV})
    got = svc.snapshot("TECHM.NS")
    assert got["previous_close"] == 927.35
    assert got["price"] == 906.95                       # today's bar, not the unadjusted 1,813.90
    assert got["change_pct"] == -2.2                    # 906.95 / 927.35 - 1, was +95.6
    assert got["change"] == -20.4


def test_movers_rank_tech_mahindra_by_its_real_move(serve, monkeypatch):
    from app.data import nse_catalog as cat
    bel = _chart("BEL.NS", 411.45, _ts(2026, 11, 27, 15, 30),
                 [(_ts(2026, 11, 26, 9, 15), 404.5), (_ts(2026, 11, 27, 9, 15), 411.45)])
    serve({"TECHM.NS": TECHM_27_NOV, "BEL.NS": bel})
    monkeypatch.setattr(cat, "NIFTY50", ("TECHM", "BEL"))
    monkeypatch.setattr(svc, "SECTORS", [])
    movers = svc._movers()
    assert [m["symbol"] for m in movers["gainers"]] == ["BEL"]
    assert [(m["symbol"], m["change_pct"]) for m in movers["losers"]] == [("TECHM", -2.2)]


def test_normal_day_keeps_the_live_meta_price(serve):
    live = _chart("INFY.NS", 1501.0, _ts(2026, 11, 27, 11, 5),
                  [(_ts(2026, 11, 26, 9, 15), 1480.0), (_ts(2026, 11, 27, 9, 15), 1500.0)])
    serve({"INFY.NS": live})
    got = svc.snapshot("INFY.NS")
    assert got["price"] == 1501.0                       # agrees with today's bar within 2 %: keep the live price
    assert got["previous_close"] == 1480.0
    assert got["change_pct"] == round((1501.0 / 1480.0 - 1) * 100, 2)


def test_quote_day_without_its_bar_compares_with_the_last_bar(serve):
    early = _chart("SBIN.NS", 820.0, _ts(2026, 11, 30, 9, 20),
                   [(_ts(2026, 11, 26, 9, 15), 790.0), (_ts(2026, 11, 27, 9, 15), 800.0)])
    serve({"SBIN.NS": early})
    got = svc.snapshot("SBIN.NS")
    assert got["previous_close"] == 800.0               # the previous session is the last bar (27 Nov)
    assert got["change_pct"] == 2.5
