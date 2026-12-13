"""Markets today (screen 3): "Today's market at a glance."

Agents (shared registry): Market & Technical (prices, index cards, movers, sectors), Financial Research (dated
news), Macro & Fixed Income (gold, silver, Brent, USD/INR), Critic (every number validated: symbol echoed back,
expected currency, finite positive values; a failed symbol is dropped, never estimated).

Speed: the page reads a cached snapshot (prices 60 s, movers and sectors 5 min, news 15 min) and stale data is
served at once while a refresh runs in the background, so the page loads in about a second. The same
`level()` snapshot answers Ask FinDoc's "Where is Nifty 50 now?", so the ticker and the chat show one number.
"""
from __future__ import annotations

import logging
import json
from hashlib import sha256
from collections import OrderedDict
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any, Callable

from app.data.market_overview import market_open, parse_intraday
from app.data.public_history import API_URL, IST, _http_json, _now

logger = logging.getLogger(__name__)
TROY_OZ_G = 31.1034768
SOURCE = "Yahoo Finance public chart data (delayed; not a live executable quote)"

INDEX_CARDS = [("^NSEI", "Nifty 50"), ("^BSESN", "Sensex"), ("^NSEBANK", "Bank Nifty"), ("^INDIAVIX", "India VIX")]
SECTORS = [("^CNXIT", "IT"), ("^NSEBANK", "Banks"), ("^CNXAUTO", "Auto"), ("^CNXPHARMA", "Pharma"),
           ("^CNXFMCG", "FMCG"), ("^CNXMETAL", "Metals"), ("^CNXENERGY", "Energy"), ("^CNXREALTY", "Realty")]
NEWS_TOPICS = [("Markets", "india", "Indian stock market Nifty Sensex today"),
               ("Economy", "economy_india", "India economy RBI inflation GDP rupee"),
               ("Companies", "companies_india", "Indian company quarterly results announcement deal"),
               ("Global", "global", "global markets Wall Street oil Federal Reserve")]
TTL = {"prices": 60, "movers": 300, "news": 900}
_CACHE: dict[str, tuple[float, Any]] = {}
_BUSY: set[str] = set()
_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="markets-today")


# -- validated snapshots ---------------------------------------------------------------------------------
def snapshot(symbol: str, *, currency: str = "INR", series: bool = False) -> dict | None:
    params = {"range": "1d", "interval": "5m"} if series else {"range": "5d", "interval": "1d"}
    status, data = _http_json(API_URL + "/" + symbol, params)
    if status != 200:
        return None
    got = parse_intraday(symbol, data, currency=currency, series=series)
    if got and not series:
        _same_basis_day_change(got, data)
    if got:
        got["change"] = round(got["price"] - got["previous_close"], 2)
        try:
            stamp = data["chart"]["result"][0]["meta"].get("regularMarketTime")
            got["as_of"] = datetime.fromtimestamp(stamp, IST).isoformat(timespec="minutes") if stamp else None
        except (KeyError, IndexError, TypeError, ValueError, OSError):
            got["as_of"] = None
    return got


def _same_basis_day_change(got: dict, data: dict) -> None:
    """Day change from ONE price basis (range=5d daily bars).

    chartPreviousClose is the close before the 5-day window, so the previous session comes from the bars.
    meta.regularMarketPrice and the daily bars can sit on different bases around a corporate action: on 27-29 Nov
    2026 Yahoo returned Tech Mahindra's meta price unadjusted (1,813.90) while the bars were already adjusted
    (26 Nov 927.35, 27 Nov 906.95); dividing one by the other listed TECHM as a +95.6% top gainer. When the bars
    contain the quote's own trading day, today's price and the previous close both come from those bars, and the
    meta price is kept only when it agrees with today's bar.
    """
    try:
        row = data["chart"]["result"][0]
        stamps = row.get("timestamp") or []
        closes = row["indicators"]["quote"][0]["close"]
        bars = [(s, float(c)) for s, c in zip(stamps, closes) if isinstance(s, (int, float)) and c and float(c) > 0]
        if len(bars) < 2:
            return
        quote_time = row["meta"].get("regularMarketTime")
        if not isinstance(quote_time, (int, float)):
            previous = bars[-2][1]                                  # no quote time: previous session = second-last bar
        elif datetime.fromtimestamp(quote_time, IST).date() == datetime.fromtimestamp(bars[-1][0], IST).date():
            today_close, previous = bars[-1][1], bars[-2][1]
            if abs(got["price"] / today_close - 1) > 0.02:          # meta price on another basis than the bars
                got["price"] = round(today_close, 2)
        else:
            previous = bars[-1][1]                                  # no bar for the quote's day yet
        got["previous_close"] = round(previous, 2)
        got["change_pct"] = round((got["price"] / got["previous_close"] - 1) * 100, 2)
    except (KeyError, IndexError, TypeError, ValueError, OverflowError, OSError):
        pass


def _many(items: list[tuple[str, str]], fetch: Callable[[str, str], dict | None]) -> dict[str, dict]:
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda kv: fetch(*kv), items))
    return {k: r for (k, _), r in zip(items, results) if r}


def _prices() -> dict:
    snaps = _many([(s, "INR") for s, _ in INDEX_CARDS] + [("GC=F", "USD"), ("SI=F", "USD"), ("BZ=F", "USD"), ("INR=X", "INR")],
                  lambda s, c: snapshot(s, currency=c, series=s.startswith("^")))
    cards = [{"symbol": s, "label": label, **snaps[s]} for s, label in INDEX_CARDS if s in snaps]
    ticker = [{"key": c["symbol"], "label": c["label"].upper(), "value": c["price"], "change_pct": c["change_pct"],
               "unit": "points"} for c in cards]
    fx = snaps.get("INR=X")
    for sym, label, grams, unit in (("GC=F", "GOLD ₹/10g", 10.0, "₹ per 10 g"), ("SI=F", "SILVER ₹/kg", 1000.0, "₹ per kg")):
        if sym in snaps and fx:
            usd, prev = snaps[sym]["price"], snaps[sym]["previous_close"]
            value, before = usd * fx["price"] / TROY_OZ_G * grams, prev * fx["previous_close"] / TROY_OZ_G * grams
            ticker.append({"key": sym, "label": label, "value": round(value, 0), "change_pct": round((value / before - 1) * 100, 2),
                           "unit": unit, "formula": f"COMEX USD/oz × USD/INR ÷ {TROY_OZ_G} × {grams:g}",
                           "usd_per_oz": usd, "usd_inr": fx["price"], "as_of": snaps[sym].get("as_of"),
                           "note": "International price converted to rupees; excludes import duty and GST."})
    if "BZ=F" in snaps:
        ticker.append({"key": "BZ=F", "label": "BRENT $", "value": snaps["BZ=F"]["price"], "change_pct": snaps["BZ=F"]["change_pct"],
                       "unit": "USD per barrel"})
    if fx:
        ticker.append({"key": "INR=X", "label": "USD/INR", "value": fx["price"], "change_pct": fx["change_pct"], "unit": "₹ per US$"})
    return {"cards": cards, "ticker": ticker, "levels": {s: snaps[s] for s, _ in INDEX_CARDS if s in snaps}}


def _movers() -> dict:
    from app.data import nse_catalog as cat
    rows = _many([(f"{s}.NS", "INR") for s in cat.NIFTY50], lambda s, c: snapshot(s, currency=c))
    movers = sorted(({"symbol": s, "name": cat.info(s)["name"], "price": rows[f"{s}.NS"]["price"],
                      "change_pct": rows[f"{s}.NS"]["change_pct"]} for s in cat.NIFTY50 if f"{s}.NS" in rows),
                    key=lambda m: m["change_pct"], reverse=True)
    sectors = _many(SECTORS, lambda s, label: snapshot(s))
    return {"gainers": [m for m in movers if m["change_pct"] > 0][:5],
            "losers": [m for m in reversed(movers) if m["change_pct"] < 0][:5],
            "covered": len(movers), "list": f"Nifty 50 constituents ({cat.NIFTY50_AS_OF})",
            "sectors": [{"label": label, "symbol": s, "change_pct": sectors[s]["change_pct"]} for s, label in SECTORS if s in sectors]}


_WHY_LOCK=threading.Lock()
_WHY_MEMO=OrderedDict()
_WHY_LAST=None


def _why(items: list[dict]) -> None:
    """Preserve AI explanations in production, capped at one batch per 900 seconds."""
    global _WHY_LAST
    from app.core.settings import settings
    from app.services import cache_service as cache
    from app.services.provider_health import MESSAGE,unavailable
    def fallback(it):
        text=re.sub(r"\s+"," ",str(it.get('excerpt') or '')).strip()
        return re.split(r"(?<=[.!?])\s",text)[0][:180] if text else ''
    for item in items:
        item['why_it_matters']=fallback(item);item['annotation_status']='source_excerpt'
    if not items or not settings.markets_model_explanations_enabled or settings.app_env!='production' or not settings.model_configured:return
    batch=sha256(json.dumps([(x.get('url'),x.get('headline'),x.get('excerpt')) for x in items],ensure_ascii=False).encode()).hexdigest()
    identity={'batch':batch,'provider':settings.llm_provider,'model':settings.llm_model}
    memo_key=(settings.llm_provider,settings.llm_model,batch)
    now=time.monotonic()
    shared=cache.get('news-annotation',identity) if cache.enabled() else None
    with _WHY_LOCK:
        saved=_WHY_MEMO.get(memo_key)
        cached=shared if isinstance(shared,list) else (saved[1] if saved and now-saved[0]<900 else None)
        if isinstance(cached,list) and len(cached)==len(items):
            for item,row in zip(items,cached):item.update(row)
            return
        if _WHY_LAST is not None and now-_WHY_LAST<900:return
        _WHY_LAST=now  # failure is also capped; no retry loop
        if cache.enabled() and not cache.reserve_paid_window('news-annotation-budget',
                {'provider':settings.llm_provider,'model':settings.llm_model},seconds=900):return
    try:
        from app.services.llm_service import llm_service
        system=('For each public news headline write one plain sentence, at most 20 words, on why it matters to an investor. '
                'Only use facts and numbers in its headline/excerpt, no advice. Return JSON {"why":["sentence",...]} in the same order.')
        user="\n".join(f"{i}. {it['headline']} - {str(it.get('excerpt') or '')[:240]}" for i,it in enumerate(items))
        output=llm_service.json(system,user,allow_parameter_retry=False) or {};lines=output.get('why',[]) if isinstance(output,dict) else []
        for index,item in enumerate(items):
            line=lines[index] if index<len(lines) and isinstance(lines[index],str) else ''
            reference=str(item['headline'])+' '+str(item.get('excerpt') or '')
            if line.strip() and all(number.replace(',','').rstrip('.') in {value.replace(',','').rstrip('.') for value in re.findall(r"[-+]?\d[\d,.]*",reference)} for number in re.findall(r"[-+]?\d[\d,.]*",line)):
                item['why_it_matters']=line.strip();item['annotation_status']='generated'
    except Exception as exc:
        error=unavailable(exc,'news_annotation')
        if error is not None:
            for item in items:item['why_it_matters']=MESSAGE;item['annotation_status']='unavailable'
    rows=[{'why_it_matters':item['why_it_matters'],'annotation_status':item['annotation_status']} for item in items]
    with _WHY_LOCK:
        _WHY_MEMO[memo_key]=(now,rows);_WHY_MEMO.move_to_end(memo_key)
        while len(_WHY_MEMO)>32:_WHY_MEMO.popitem(last=False)
    if cache.enabled():cache.put('news-annotation',identity,rows,ttl=900)


def _news() -> dict:
    from app.services.news_research import public_news_report
    items, gaps = [], []
    for category, key, _ in NEWS_TOPICS:
        try:
            report = public_news_report({"kind": "topic", "key": key})
        except Exception as exc:
            gaps.append(f"{category}: news search unavailable ({type(exc).__name__}).")
            continue
        from app.data.news_quality import display_date
        for a in ((report.get("financial_report") or {}).get("news") or [])[:6]:
            if a.get("recency") != "recent":
                continue                                    # only dated, this-week items in the feed
            items.append({"category": category, "headline": str(a.get("title") or "")[:200], "url": a.get("url"),
                          "publisher": a.get("publisher"), "date": str(a.get("publication_date") or "")[:25] or None,
                          "display_date": display_date(a.get("publication_date")), "excerpt": str(a.get("excerpt") or "")[:400]})
    seen, unique = set(), []
    for it in items:
        if it["url"] and it["url"] not in seen and it["headline"]:
            seen.add(it["url"])
            unique.append(it)
    unique.sort(key=lambda it: str(it.get("date") or ""), reverse=True)
    unique = unique[:24]
    if unique:
        _why(unique)
    return {"items": unique, "limitations": gaps, "categories": [c for c, _, _ in NEWS_TOPICS]}


_BUILDERS = {"prices": _prices, "movers": _movers, "news": _news}


def _refresh(part: str) -> None:
    try:
        value = _BUILDERS[part]()
        with _LOCK:
            _CACHE[part] = (time.monotonic(), value)
    except Exception:
        logger.exception("Markets today: %s refresh failed", part)
    finally:
        with _LOCK:
            _BUSY.discard(part)


def _part(part: str, *, wait: bool) -> tuple[Any, float | None]:
    """Cached value (possibly stale) and its age; a refresh starts in the background when it is older than its TTL."""
    with _LOCK:
        hit = _CACHE.get(part)
        stale = hit is None or time.monotonic() - hit[0] > TTL[part]
        start = stale and part not in _BUSY
        if start:
            _BUSY.add(part)
    if start:
        if hit is None and wait:
            _refresh(part)
            with _LOCK:
                hit = _CACHE.get(part)
        else:
            _POOL.submit(_refresh, part)
    return (hit[1], time.monotonic() - hit[0]) if hit else (None, None)


def market_status(prices: dict | None, *, now: datetime, cached: bool,
                  holidays: frozenset[date] = frozenset()) -> dict:
    """IST session close, with same-session observed trade time when available.

    Holiday dates may be supplied by a verified calendar; no local calendar exists yet.
    """
    now = now.astimezone(IST)
    def trading_day(day: date) -> bool:
        return day.weekday() < 5 and day not in holidays

    opened = trading_day(now.date()) and (9, 15) <= (now.hour, now.minute) < (15, 30)
    close = now.replace(hour=15, minute=30, second=0, microsecond=0)
    if now < close or not trading_day(close.date()):
        close -= timedelta(days=1)
    while not trading_day(close.date()):
        close -= timedelta(days=1)
    stamps = []
    for card in (prices or {}).get("cards", []):
        try:
            stamp = datetime.fromisoformat(card.get("as_of") or "")
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone(IST)
                if stamp.date() == close.date() and stamp <= close and stamp <= now:
                    stamps.append(stamp)
        except (TypeError, ValueError):
            continue
    return {"open": opened, "last_close": (max(stamps) if stamps else close).isoformat(timespec="minutes") if not opened else None,
            "checked_at": now.isoformat(), "cache_seconds": TTL["prices"], "cached": cached}


def today(*, wait: bool = True, include_news: bool = True) -> dict:
    with _LOCK:
        hit = _CACHE.get("prices")
        cached = hit is not None and time.monotonic() - hit[0] <= TTL["prices"]
    prices, p_age = _part("prices", wait=wait)
    movers, m_age = _part("movers", wait=wait)
    news, n_age = _part("news", wait=False) if include_news else (None, None)   # news never blocks the page
    status = market_status(prices, now=_now(), cached=cached)
    return {"as_of": status["checked_at"], "market_open": status["open"], "market_status": status, "source": SOURCE,
            "ticker": (prices or {}).get("ticker", []), "cards": (prices or {}).get("cards", []),
            "gainers": (movers or {}).get("gainers", []), "losers": (movers or {}).get("losers", []),
            "movers_list": (movers or {}).get("list"), "sectors": (movers or {}).get("sectors", []),
            "news": (news or {}).get("items", []), "news_loading": news is None and include_news,
            "news_categories": [c for c, _, _ in NEWS_TOPICS], "news_limitations": (news or {}).get("limitations", []),
            "ages_s": {"prices": p_age, "movers": m_age, "news": n_age},
            "refresh": {"prices_s": TTL["prices"], "movers_s": TTL["movers"], "news_s": TTL["news"]},
            "agents": [{"id": a, "name": n} for a, n in (("market", "Market & Technical Analyst"),
                                                          ("research", "Financial Research Analyst"),
                                                          ("macro", "Macro & Fixed Income Analyst"),
                                                          ("critic", "Critic / Quality Reviewer"))],
            "chips": list(EXAMPLES)}


# One-click examples on the page (MASTER RUN 3, task 3): each opens Ask FinDoc with the question.
EXAMPLES = ("Why did Nifty move today?", "What is driving gold prices?", "Which sector did best this week?")


def _down(symbol: str, prices: dict | None) -> bool:
    lvl = ((prices or {}).get("levels") or {}).get(symbol) or {}
    return float(lvl.get("change_pct") or 0) < 0


def level(symbol: str) -> dict | None:
    """The page's own snapshot for one index (Ask FinDoc uses this, so both show the same number)."""
    prices, _ = _part("prices", wait=True)
    return ((prices or {}).get("levels") or {}).get(symbol)


def metal_inr(symbol: str) -> dict | None:
    """Gold (GC=F) in ₹ per 10 g or silver (SI=F) in ₹ per kg: the same converted figure as the ticker."""
    prices, _ = _part("prices", wait=True)
    return next((t for t in (prices or {}).get("ticker", []) if t.get("key") == symbol), None)


def warm() -> None:
    """Start-up warm-up (background): the first visitor gets cached prices."""
    for part in ("prices", "movers", "news"):
        _part(part, wait=False)
