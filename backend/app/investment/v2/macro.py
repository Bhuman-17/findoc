"""Macro & Fixed Income backdrop (P4.6): RBI repo rate, CPI inflation and the 10-year G-sec yield from dated
official or trusted web sources, plus market-implied indicators. Deterministic: no model call.

Each figure is copied from a dated source sentence (quoted in `evidence`) and range-checked; anything not
found is a stated limitation, never an estimate. Cached 6 h.
"""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

TTL = 6 * 3600
_CACHE: dict[str, tuple[float, dict]] = {}
_LOCK = threading.Lock()
_PCT = r"(\d{1,2}(?:\.\d{1,3})?)\s*(?:%|per\s*cent|percent)"
INDICATORS = (
    ("repo_rate", "RBI repo rate", "RBI repo rate latest monetary policy decision", "month",
     re.compile(r"repo rate[^.%]{0,90}?" + _PCT, re.I), (2.0, 10.0)),
    ("cpi_inflation", "CPI retail inflation", "India CPI retail inflation latest month MOSPI", "month",
     re.compile(r"(?:retail|consumer price|cpi)[^.%]{0,60}?inflation[^.%]{0,70}?" + _PCT + r"|inflation[^.%]{0,40}?(?:at|to|of|was|stood at|eased to|rose to)\s*" + _PCT, re.I), (-3.0, 15.0)),
    ("gsec_10y", "10-year G-sec yield", "India 10-year government bond yield today", "week",
     re.compile(r"10[- ]?year[^.%]{0,90}?(\d\.\d{1,4})\s*(?:%|per\s*cent|percent)?", re.I), (4.0, 10.0)),
)
MARKETS = (("^NSEI", "Nifty 50"), ("^INDIAVIX", "India VIX"), ("INR=X", "USD/INR"), ("GC=F", "Gold"), ("BZ=F", "Brent crude"))


def _first_number(match: re.Match) -> float | None:
    for g in match.groups():
        if g:
            try:
                return float(g)
            except ValueError:
                return None
    return None


def _official(key, label, query, recency, pattern, bounds) -> dict:
    from app.data.open_web import web_search
    try:
        found = web_search(query, recency=recency, max_pages=3)
    except Exception as exc:
        return {"key": key, "label": label, "available": False, "reason": f"Search failed ({type(exc).__name__})."}
    for src in found.get("sources") or []:
        text = re.sub(r"\s+", " ", str(src.get("excerpt") or ""))
        for m in pattern.finditer(text):
            value = _first_number(m)
            if value is not None and bounds[0] <= value <= bounds[1]:
                start = max(0, text.rfind(".", 0, m.start()) + 1)
                end = text.find(".", m.end())
                return {"key": key, "label": label, "available": True, "value": value, "unit": "%",
                        "as_of": src.get("publication_date"), "publisher": src.get("publisher"), "url": src.get("url"),
                        "evidence": text[start: end + 1 if end > 0 else m.end() + 40].strip()[:300],
                        "tier": src.get("tier")}
    return {"key": key, "label": label, "available": False,
            "reason": found.get("reason") or f"No dated source stated the {label.lower()} clearly."}


def _market(sym: str, label: str) -> dict:
    from app.data.instruments import history
    got = history(sym, 370)
    pts = got.get("series") or []
    if not got.get("available") or len(pts) < 2:
        return {"key": sym, "label": label, "available": False, "reason": got.get("reason") or "History unavailable."}
    first, last = pts[0], pts[-1]
    return {"key": sym, "label": label, "available": True, "value": last["close"], "unit": got.get("unit"), "as_of": last["date"],
            "change_1y_pct": round((last["close"] - first["close"]) / first["close"] * 100, 2) if first["close"] else None,
            "publisher": got.get("source"), "url": got.get("url")}


def backdrop(*, refresh: bool = False) -> dict:
    with _LOCK:
        hit = _CACHE.get("backdrop")
    if hit and not refresh and time.monotonic() - hit[0] < TTL:
        return dict(hit[1])
    with ThreadPoolExecutor(max_workers=8) as pool:
        official = list(pool.map(lambda args: _official(*args), INDICATORS))
        markets = list(pool.map(lambda args: _market(*args), MARKETS))
    rows = official + markets
    highlights, limits = [], []
    for r in official:
        if r["available"]:
            highlights.append(f"{r['label']}: {r['value']:g}% ({r.get('publisher')}, {r.get('as_of') or 'date not stated'})")
        else:
            limits.append(f"{r['label']}: {r['reason']}")
    for r in markets:
        if r["available"] and r.get("change_1y_pct") is not None:
            highlights.append(f"{r['label']}: {r['value']:,.2f} on {r['as_of']} ({'+' if r['change_1y_pct'] >= 0 else ''}{r['change_1y_pct']:.2f}% over 1 year)")
    out = {"available": any(r["available"] for r in rows), "indicators": rows, "highlights": highlights,
           "sources": [{"title": r["label"], "url": r.get("url"), "publisher": r.get("publisher"), "as_of": r.get("as_of")}
                       for r in rows if r["available"]],
           "limitations": limits + ["Rates and inflation are copied from the dated sources shown; check the latest RBI and MOSPI releases."],
           "method": "Official figures copied from dated trusted pages (sentence quoted); market levels from daily closes."}
    with _LOCK:
        _CACHE["backdrop"] = (time.monotonic(), out)
    return dict(out)
