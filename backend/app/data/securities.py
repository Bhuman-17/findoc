"""Resolve company/ETF names to exchange tickers for live quotes.

Order: curated universe (verified mappings) -> configured market-data provider's
symbol search (Twelve Data symbol_search, else Alpha Vantage SYMBOL_SEARCH).
Indian listings rank first (FinDoc's primary market), then US. Results are
cached in Upstash Redis (7 days) and in-process; a shared per-minute budget
protects provider quotas. Resolution is identification only: the quote itself
still comes from the existing MCP market tool, and the answer states which
listing was used so a wrong match is visible, never silent.
"""
from __future__ import annotations

import re
import threading
import time

from app.core.settings import settings

TWELVE_SEARCH = "https://api.twelvedata.com/symbol_search"
ALPHA_SEARCH = "https://www.alphavantage.co/query"
_LOCAL: dict[str, tuple[float, list[dict]]] = {}
_LOCK = threading.Lock()
_TTL = 7 * 86400
_EXCHANGE_RANK = {"NSE": 0, "BSE": 1, "NASDAQ": 2, "NYSE": 3}
_NOISE = re.compile(r"\b(?:share|stock|price|quote|current|latest|today|live|market|cap|of|the|for|what|is|s|ltd|limited|"
                    r"inc|corp|corporation|plc|company|co|now|trading|at|on)\b", re.I)


# Brand or former names -> current listed name (live run: "Zomato" found nothing
# because the listed company is now Eternal Ltd).
ALIASES = {
    "zomato": "Eternal",
    "paytm": "One 97 Communications",
    "nykaa": "FSN E-Commerce Ventures",
    "policybazaar": "PB Fintech",
    "policy bazaar": "PB Fintech",
    "mamaearth": "Honasa Consumer",
    "ola electric": "Ola Electric Mobility",
}


def canonical_name(name: str) -> str:
    lowered = name.lower()
    for brand, listed in ALIASES.items():
        if re.search(r"(?<![a-z])" + re.escape(brand) + r"(?![a-z])", lowered):
            return listed
    return name


def clean_name(text: str) -> str:
    text = re.sub(r"[^\w&.\- ]+", " ", str(text or ""))
    return re.sub(r"\s+", " ", _NOISE.sub(" ", text)).strip()[:80]


def _quote_symbol(symbol: str, exchange: str, country: str) -> str:
    """Format accepted by the MCP market tool (Alpha Vantage first)."""
    if exchange in ("NSE", "BSE") or country == "India":
        return symbol.split(".")[0] + ".BSE"
    return symbol


def _rank(row: dict, wanted: str) -> tuple:
    name = (row.get("name") or "").lower()
    w = wanted.lower()
    # Any mention counts, including "(formerly Zomato)"; then Indian listings first.
    exactish = 0 if w in name else 1
    return (exactish, _EXCHANGE_RANK.get(row.get("exchange"), 9), 0 if row.get("type") in ("Equity", "Common Stock", "ETF") else 1)


def _from_universe(text: str) -> list[dict]:
    try:
        from app.investment.request_binding import explicit_inputs
        from app.investment.universe import UNIVERSE
        symbols, _, _ = explicit_inputs(text)
    except Exception:
        return []
    out = []
    for s in symbols:
        row = UNIVERSE.get(s) or {}
        if row.get("provider_symbol"):
            out.append({"symbol": s, "name": row.get("name") or s, "exchange": row.get("exchange") or "BSE",
                        "country": "India", "type": "Equity", "currency": "INR",
                        "quote_symbol": row["provider_symbol"], "source": "FinDoc verified universe"})
    return out


def _twelve(name: str) -> list[dict]:
    from app.data.transport import read_json
    params = {"symbol": name, "outputsize": 12}
    if settings.twelve_data_api_key:
        params["apikey"] = settings.twelve_data_api_key
    data = read_json(TWELVE_SEARCH, params=params, max_bytes=256 * 1024, seconds=8)
    rows = []
    for r in data.get("data") or []:
        if not isinstance(r, dict) or not r.get("symbol"):
            continue
        exchange, country = str(r.get("exchange") or ""), str(r.get("country") or "")
        rows.append({"symbol": str(r["symbol"])[:20], "name": str(r.get("instrument_name") or "")[:160],
                     "exchange": exchange[:20], "country": country[:40], "type": str(r.get("instrument_type") or "")[:40],
                     "currency": str(r.get("currency") or "")[:8], "quote_symbol": _quote_symbol(str(r["symbol"]), exchange, country),
                     "source": "Twelve Data symbol_search"})
    return rows


def _alpha(name: str) -> list[dict]:
    from app.data.transport import read_json
    if not settings.alpha_vantage_api_key:
        return []
    data = read_json(ALPHA_SEARCH, params={"function": "SYMBOL_SEARCH", "keywords": name, "apikey": settings.alpha_vantage_api_key},
                     max_bytes=256 * 1024, seconds=8)
    rows = []
    for r in data.get("bestMatches") or []:
        symbol = str(r.get("1. symbol") or "")
        if not symbol:
            continue
        region = str(r.get("4. region") or "")
        exchange = "BSE" if symbol.endswith(".BSE") else "NSE" if symbol.endswith(".NSE") else ("NYSE/NASDAQ" if region == "United States" else region)
        country = "India" if region.startswith("India") else region
        rows.append({"symbol": symbol.split(".")[0][:20], "name": str(r.get("2. name") or "")[:160], "exchange": exchange[:20],
                     "country": country[:40], "type": str(r.get("3. type") or "")[:40], "currency": str(r.get("8. currency") or "")[:8],
                     "quote_symbol": symbol if "." in symbol else _quote_symbol(symbol, exchange, country),
                     "source": "Alpha Vantage SYMBOL_SEARCH"})
    return rows


def resolve(text: str, *, search=None) -> list[dict]:
    """Best matches for a company/ETF name, best first. Empty list when unknown."""
    curated = _from_universe(text)
    if curated:
        return curated
    name = canonical_name(clean_name(text))
    if len(name) < 2:
        return []
    key = name.lower()
    with _LOCK:
        hit = _LOCAL.get(key)
        if hit and time.monotonic() - hit[0] < _TTL:
            return hit[1]
    from app.services import cache_service as cache
    shared = cache.get("symbol-search", {"name": key, "v": 1})
    if isinstance(shared, list):
        with _LOCK:
            _LOCAL[key] = (time.monotonic(), shared)
        return shared
    if not cache.admit("symbol-search", limit=30, seconds=60):
        return []
    if search is None:
        provider = (settings.market_data_provider or "").lower()
        search = _twelve if (provider == "twelvedata" or not settings.alpha_vantage_api_key) else _alpha
    try:
        rows = search(name)
    except Exception:
        return []
    rows = sorted(rows, key=lambda r: _rank(r, name))[:5]
    if rows:
        cache.put("symbol-search", {"name": key, "v": 1}, rows, ttl=_TTL)
        with _LOCK:
            if len(_LOCAL) > 512:
                _LOCAL.pop(next(iter(_LOCAL)))
            _LOCAL[key] = (time.monotonic(), rows)
    return rows


_EXPLICIT_TICKER = re.compile(r"\$[A-Z][A-Z0-9.-]{0,19}\b|\bticker\s+[A-Z]", re.I)


def quote_query(query: str, *, search=None) -> tuple[str, dict | None]:
    """Rewrite a quote request to the resolved listing ("share price of $HDFCBANK.BSE").

    Explicit tickers are left untouched. Returns (query, resolved listing or None).
    """
    if _EXPLICIT_TICKER.search(query or ""):
        return query, None
    matches = resolve(query, search=search)
    if not matches:
        return query, None
    best = matches[0]
    return f"share price of ${best['quote_symbol']}", best
