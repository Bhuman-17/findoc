"""Market overview for "How is the market today?" and Markets & news (design v2 p5, p18).

Only data the no-key public chart source really returns, validated like answer charts:
  - indices  ^NSEI, ^BSESN, ^NSEBANK, ^INDIAVIX: day change + intraday 5-minute closes;
  - sectors  ^CNXIT, ^CNXAUTO, ^CNXPHARMA, ^CNXFMCG, ^CNXMETAL, ^CNXENERGY: day change only;
  - top movers: catalog stocks only (at most 20 per request), day change.
A symbol that fails validation is dropped, never estimated. Cached 5 minutes during market hours
(9:15-15:30 IST, Mon-Fri) and 12 hours otherwise, in memory and Redis (findoc:mkt:).
"""
from __future__ import annotations

import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from app.data.public_history import API_URL, IST, _http_json, _now

INDICES = [("^NSEI", "Nifty 50"), ("^BSESN", "Sensex"), ("^NSEBANK", "Nifty Bank"), ("^INDIAVIX", "India VIX")]
SECTORS = [("^CNXIT", "IT"), ("^CNXAUTO", "Auto"), ("^CNXPHARMA", "Pharma"), ("^CNXFMCG", "FMCG"),
           ("^CNXMETAL", "Metal"), ("^CNXENERGY", "Energy")]
MAX_MOVERS = 20
_CACHE: dict = {}
_LOCK = threading.RLock()


def market_open(now: datetime | None = None) -> bool:
    now = now or _now()
    if now.weekday() >= 5:
        return False
    minutes = now.hour * 60 + now.minute
    return 9 * 60 + 15 <= minutes <= 15 * 60 + 30


def ttl(now: datetime | None = None) -> int:
    return 5 * 60 if market_open(now) else 12 * 3600


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0


def parse_intraday(symbol: str, data: dict | None, *, currency: str = "INR", series: bool = True) -> dict | None:
    """Validated day snapshot from a chart response: price, previous close, change %, and the
    intraday 5-minute closes when asked. None when anything does not check out."""
    try:
        row = data["chart"]["result"][0]
        meta = row["meta"]
        if str(meta.get("symbol", "")).upper() != symbol.upper() or meta.get("currency") != currency:
            return None
        price, prev = meta.get("regularMarketPrice"), meta.get("chartPreviousClose") or meta.get("previousClose")
        if not (_finite(price) and _finite(prev)):
            return None
        out = {"symbol": symbol, "price": round(float(price), 2), "previous_close": round(float(prev), 2),
               "change_pct": round((float(price) / float(prev) - 1) * 100, 2)}
        if series:
            stamps, closes = row.get("timestamp") or [], (row.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
            points = [{"time": datetime.fromtimestamp(s, IST).strftime("%H:%M"), "value": round(float(c), 2)}
                      for s, c in zip(stamps, closes) if _finite(c) and isinstance(s, (int, float))]
            if len(points) < 2:
                return None
            out["intraday"] = points
        return out
    except (KeyError, IndexError, TypeError, ValueError, OverflowError):
        return None


def _snapshot(symbol: str, series: bool) -> dict | None:
    status, data = _http_json(API_URL + "/" + symbol, {"range": "1d", "interval": "5m"})
    return parse_intraday(symbol, data, series=series) if status == 200 else None


def _cached(key: str, build):
    now = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now < hit[0]:
            return hit[1]
    from app.services import cache_service
    if cache_service.enabled():
        try:
            raw = cache_service.client().get("findoc:mkt:" + key)
            if raw:
                value = json.loads(raw)
                with _LOCK:
                    _CACHE[key] = (now + ttl(), value)
                return value
        except Exception:
            pass
    value = build()
    with _LOCK:
        _CACHE[key] = (time.monotonic() + ttl(), value)
    if cache_service.enabled():
        try:
            cache_service.client().set("findoc:mkt:" + key, json.dumps(value), ex=ttl())
        except Exception:
            pass
    return value


def _many(symbols: list[str], series: bool) -> dict[str, dict]:
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda s: _snapshot(s, series), symbols))
    return {s: r for s, r in zip(symbols, results) if r}


def overview() -> dict:
    """Indices (with intraday), sectors and catalog top movers; empty lists when the source is down."""
    def build():
        idx = _many([s for s, _ in INDICES], series=True)
        sec = _many([s for s, _ in SECTORS], series=False)
        from app.investment.universe import UNIVERSE
        catalog = [k for k in UNIVERSE if k.replace("&", "").isalnum()][:MAX_MOVERS]
        movers_raw = _many([f"{k}.NS" for k in catalog], series=False)
        movers = sorted(({**movers_raw[f"{k}.NS"], "symbol": k, "name": UNIVERSE[k]["name"]}
                         for k in catalog if f"{k}.NS" in movers_raw), key=lambda m: m["change_pct"], reverse=True)
        return {
            "as_of": _now().isoformat(timespec="minutes"), "market_open": market_open(),
            "source": "Yahoo Finance public chart data (delayed, not a live executable quote)",
            "indices": [{"label": label, **idx[s]} for s, label in INDICES if s in idx],
            "sectors": [{"label": label, **sec[s]} for s, label in SECTORS if s in sec],
            "gainers": movers[:3], "losers": list(reversed(movers[-3:])) if len(movers) > 3 else [],
        }
    return _cached("overview:v1", build)
