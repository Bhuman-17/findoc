"""Indices, commodities and FX pairs FinDoc can chart, and their daily history.

Names users type ("Sensex", "Bank Nifty", "gold") map to one public Yahoo Finance symbol. The
history is validated the same way as stock history (symbol echoed back, expected currency, finite
positive closes, at least 5 points, newest within 10 days) and cached the same way (12 h success,
10 min failure, memory + Redis). Indices are in points, never rupees. Nothing is estimated: a
failed source means no chart and a plain reason.
"""
from __future__ import annotations

import re
from datetime import datetime

# key -> symbol, label, kind, unit (what one value means), currency Yahoo must report
INSTRUMENTS: dict[str, dict] = {
    "^BSESN": {"label": "Sensex", "kind": "index", "unit": "points", "currency": "INR"},
    "^NSEI": {"label": "Nifty 50", "kind": "index", "unit": "points", "currency": "INR"},
    "^NSEBANK": {"label": "Nifty Bank", "kind": "index", "unit": "points", "currency": "INR"},
    "^INDIAVIX": {"label": "India VIX", "kind": "index", "unit": "points", "currency": "INR"},
    "^CNXIT": {"label": "Nifty IT", "kind": "index", "unit": "points", "currency": "INR"},
    "^CNXAUTO": {"label": "Nifty Auto", "kind": "index", "unit": "points", "currency": "INR"},
    "^CNXPHARMA": {"label": "Nifty Pharma", "kind": "index", "unit": "points", "currency": "INR"},
    "^CNXFMCG": {"label": "Nifty FMCG", "kind": "index", "unit": "points", "currency": "INR"},
    "^CNXMETAL": {"label": "Nifty Metal", "kind": "index", "unit": "points", "currency": "INR"},
    "^CNXENERGY": {"label": "Nifty Energy", "kind": "index", "unit": "points", "currency": "INR"},
    "^GSPC": {"label": "S&P 500", "kind": "index", "unit": "points", "currency": "USD"},
    "^IXIC": {"label": "Nasdaq Composite", "kind": "index", "unit": "points", "currency": "USD"},
    "^DJI": {"label": "Dow Jones Industrial Average", "kind": "index", "unit": "points", "currency": "USD"},
    "GC=F": {"label": "Gold (COMEX futures)", "kind": "commodity", "unit": "USD per troy ounce", "currency": "USD"},
    "SI=F": {"label": "Silver (COMEX futures)", "kind": "commodity", "unit": "USD per troy ounce", "currency": "USD"},
    "CL=F": {"label": "Crude oil (WTI futures)", "kind": "commodity", "unit": "USD per barrel", "currency": "USD"},
    "BZ=F": {"label": "Brent crude (futures)", "kind": "commodity", "unit": "USD per barrel", "currency": "USD"},
    "INR=X": {"label": "USD to INR", "kind": "fx", "unit": "INR per USD", "currency": "INR"},
}

# Longest aliases first so "nifty bank" wins over "nifty", "nifty it" over "nifty".
_ALIASES: list[tuple[str, str]] = sorted([
    ("sensex", "^BSESN"), ("bse sensex", "^BSESN"), ("bse 30", "^BSESN"), ("s&p bse sensex", "^BSESN"),
    ("nifty", "^NSEI"), ("nifty 50", "^NSEI"), ("nifty50", "^NSEI"), ("nifty fifty", "^NSEI"),
    ("bank nifty", "^NSEBANK"), ("banknifty", "^NSEBANK"), ("nifty bank", "^NSEBANK"),
    ("india vix", "^INDIAVIX"), ("indiavix", "^INDIAVIX"), ("vix", "^INDIAVIX"),
    ("nifty it", "^CNXIT"), ("nifty auto", "^CNXAUTO"), ("nifty pharma", "^CNXPHARMA"),
    ("nifty fmcg", "^CNXFMCG"), ("nifty metal", "^CNXMETAL"), ("nifty energy", "^CNXENERGY"),
    ("s&p 500", "^GSPC"), ("s&p500", "^GSPC"), ("sp500", "^GSPC"), ("s and p 500", "^GSPC"),
    ("nasdaq", "^IXIC"), ("nasdaq composite", "^IXIC"),
    ("dow", "^DJI"), ("dow jones", "^DJI"), ("djia", "^DJI"),
    ("gold", "GC=F"), ("gold price", "GC=F"), ("silver", "SI=F"),
    ("crude", "CL=F"), ("crude oil", "CL=F"), ("wti", "CL=F"), ("brent", "BZ=F"), ("brent crude", "BZ=F"),
    ("usd inr", "INR=X"), ("usd-inr", "INR=X"), ("usd/inr", "INR=X"), ("usdinr", "INR=X"),
    ("dollar rupee", "INR=X"), ("rupee dollar", "INR=X"), ("usd to inr", "INR=X"), ("dollar to rupee", "INR=X"),
    ("rupee vs dollar", "INR=X"), ("dollar vs rupee", "INR=X"),
],key=lambda kv: -len(kv[0]))
_SYMBOL_RE = re.compile(r"^(?:\^[A-Z0-9]{2,12}|[A-Z]{1,6}=[FX])$")


def resolve(text: str) -> list[str]:
    """Instrument symbols named in the text, in order of first mention (at most 3)."""
    low = " " + re.sub(r"\s+", " ", (text or "").lower()) + " "
    hits: dict[str, int] = {}
    taken: list[tuple[int, int]] = []
    for alias, symbol in _ALIASES:
        for m in re.finditer(r"(?<![a-z0-9&])" + re.escape(alias) + r"(?![a-z0-9])", low):
            span = (m.start(), m.end())
            if any(s < span[1] and span[0] < e for s, e in taken):
                continue                     # "nifty" inside an already matched "nifty bank"
            taken.append(span)
            if symbol not in hits or m.start() < hits[symbol]:
                hits[symbol] = m.start()
    return [s for s, _ in sorted(hits.items(), key=lambda kv: kv[1])][:3]


def is_instrument(symbol: str) -> bool:
    return str(symbol or "").upper() in INSTRUMENTS


def describe(symbol: str) -> dict | None:
    info = INSTRUMENTS.get(str(symbol or "").upper())
    return {"symbol": str(symbol).upper(), **info} if info else None


def _span(days: int) -> str:
    for limit, span in ((7, "5d"), (31, "1mo"), (93, "3mo"), (186, "6mo"), (366, "1y"), (740, "2y"), (1830, "5y")):
        if days <= limit:
            return span
    return "10y"


def _fetch(symbol: str, span: str, currency: str) -> dict | None:
    from app.data import public_history as ph
    return ph._yahoo_chart_series(symbol, span, currency)


def history(symbol: str, days: int = 31) -> dict:
    """Daily closes for one instrument over `days` calendar days, or available=False with a reason."""
    from app.data import public_history as ph
    sym = str(symbol or "").strip().upper()
    info = INSTRUMENTS.get(sym)
    if info is None or not _SYMBOL_RE.match(sym):
        return {"symbol": sym, "available": False, "reason": "Not an index, commodity or currency pair FinDoc can chart."}
    days = max(7, min(int(days), 3660))
    span = _span(days)
    got = ph._cached_source("yahoo-inst", sym, span, lambda: _fetch(sym, span, info["currency"]))
    points = None
    if got:
        points = ph._valid_points([(datetime.strptime(d, "%Y-%m-%d").date(), c) for d, c in got["pairs"]], days)
    if not points:
        return {"symbol": sym, "entity": info["label"], "kind": info["kind"], "unit": info["unit"], "available": False,
                "reason": f"{info['label']} history is unavailable from the public source right now, so no chart is shown."}
    return {"symbol": sym, "entity": info["label"], "kind": info["kind"], "unit": info["unit"], "currency": info["currency"],
            "interval": "daily", "source": ph.SOURCE_NAMES["yahoo"], "provider_symbol": sym,
            "url": "https://finance.yahoo.com/quote/" + sym.replace("^", "%5E") + "/history/", "available": True,
            "series": points, "as_of": points[-1]["date"], "fetched_at": ph._now().isoformat(),
            "ranges": got.get("ranges") or {},
            "limitations": ["Daily closing values; not a live quote."]}
