"""Fixed-clock market status and cache checks; no provider calls."""
from datetime import date, datetime

import pytest

from app.services import markets_today as markets


@pytest.mark.parametrize("clock,opened", [
    ("2026-11-13T09:14:00+05:30", False),
    ("2026-11-13T09:15:00+05:30", True),
    ("2026-11-13T12:00:00+05:30", True),
    ("2026-11-13T15:30:00+05:30", False),
    ("2026-11-13T16:00:00+05:30", False),
    ("2026-11-14T12:00:00+05:30", False),
    ("2026-11-15T12:00:00+05:30", False),
    ("2026-11-13T06:30:00+00:00", True),
])
def test_session(clock, opened):
    status = markets.market_status({}, now=datetime.fromisoformat(clock), cached=False)
    assert status["open"] is opened
    assert status["cache_seconds"] == 60


def test_close_is_observed_not_check_time():
    status = markets.market_status({"cards": [{"as_of": "2026-11-13T15:30:00+05:30"}]},
                                   now=datetime.fromisoformat("2026-11-15T12:00:00+05:30"), cached=True)
    assert status["last_close"] == "2026-11-13T15:30+05:30"
    assert status["checked_at"] == "2026-11-15T12:00:00+05:30"
    assert status["cached"] is True


def test_missing_or_invalid_quote_uses_session_close():
    status = markets.market_status({"cards": [{"as_of": "invalid"}, {"as_of": "2099-01-01T00:00:00+05:30"}]},
                                   now=datetime.fromisoformat("2026-11-15T12:00:00+05:30"), cached=False)
    assert status["last_close"] == "2026-11-13T15:30+05:30"


@pytest.mark.parametrize("age,cached", [(0, True), (59, True), (61, False)])
def test_snapshot_cache_metadata(monkeypatch, age, cached):
    monkeypatch.setattr(markets.time, "monotonic", lambda: 1000)
    monkeypatch.setattr(markets, "_now", lambda: datetime.fromisoformat("2026-11-15T12:00:00+05:30"))
    monkeypatch.setattr(markets, "_CACHE", {"prices": (1000 - age, {})})
    monkeypatch.setattr(markets, "_part", lambda part, **kw: ({}, age))
    result = markets.today(include_news=False)
    assert result["market_status"]["cached"] is cached
    assert result["market_open"] is False


def test_cold_snapshot_not_cached(monkeypatch):
    monkeypatch.setattr(markets, "_CACHE", {})
    monkeypatch.setattr(markets, "_part", lambda part, **kw: ({}, 0))
    assert markets.today(include_news=False)["market_status"]["cached"] is False


@pytest.mark.parametrize("clock,expected", [
    ("2026-11-16T08:00:00+05:30", "2026-11-13T15:30+05:30"),
    ("2026-11-14T12:00:00+05:30", "2026-11-13T15:30+05:30"),
    ("2026-11-18T16:10:00+05:30", "2026-11-18T15:30+05:30"),
    ("2026-11-18T11:00:00+05:30", None),
])
def test_last_completed_session_ignores_unrelated_quote(clock, expected):
    status = markets.market_status({"cards": [{"as_of": clock}]},
                                   now=datetime.fromisoformat(clock), cached=False)
    assert status["last_close"] == expected


def test_same_close_date_retains_earlier_trade_time():
    status = markets.market_status({"cards": [{"as_of": "2026-11-13T07:30:00Z"}]},
                                   now=datetime.fromisoformat("2026-11-16T08:00:00+05:30"), cached=False)
    assert status["last_close"] == "2026-11-13T13:00+05:30"


def test_holiday_skips_closed_session():
    status = markets.market_status({}, now=datetime.fromisoformat("2026-11-18T11:00:00+05:30"),
                                   cached=False, holidays=frozenset({date(2026, 11, 18), date(2026, 11, 17)}))
    assert status["open"] is False
    assert status["last_close"] == "2026-11-16T15:30+05:30"
