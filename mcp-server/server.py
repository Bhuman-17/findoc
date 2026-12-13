from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# One authoritative backend configuration; never serialize credential values.
load_dotenv(Path(__file__).resolve().parents[1] / '.env', override=False)
import asyncio
from functools import lru_cache
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException

app = FastAPI(title="FinDoc Financial MCP Gateway", version="5.0")
FRANKFURTER = "https://api.frankfurter.dev"
WORLD_BANK = "https://api.worldbank.org/v2"
ALPHA_VANTAGE = "https://www.alphavantage.co/query"
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_COMPANY_FACTS = "https://data.sec.gov/api/xbrl/companyfacts"
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart"
STOOQ_QUOTE = "https://stooq.com/q/l/"


def _sec_headers() -> dict[str, str]:
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent:
        raise HTTPException(
            status_code=503,
            detail="SEC_USER_AGENT is not configured. Set a descriptive user-agent containing an email address before using SEC tools.",
        )
    return {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate", "Host": "data.sec.gov"}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "protocol": "MCP-compatible financial tool gateway",
        "tools": ["get_fx_rate", "get_macro_indicator", "get_market_quote", "get_company_overview", "get_sec_company_facts", "get_gold_price", "get_market_ticker", "get_financial_news"],
        "fx_provider": "Frankfurter v2",
        "macro_provider": "World Bank Open Data",
        "market_configured": bool(os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()),
        "sec_configured": bool(os.getenv("SEC_USER_AGENT", "").strip()),
    }


@app.get("/tools/fx")
async def fx(base: str = "USD", quote: str = "INR"):
    base, quote = base.upper().strip(), quote.upper().strip()
    if base == quote:
        return {"base": base, "quote": quote, "rate": 1.0, "date": "latest", "provider": "Identity rate"}
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            response = await client.get(f"{FRANKFURTER}/v2/rate/{base}/{quote}")
            response.raise_for_status()
            data = response.json()
        rate = data.get("rate")
        if rate is None:
            raise HTTPException(status_code=404, detail=f"Currency pair {base}/{quote} was not returned")
        return {
            "base": data.get("base", base),
            "quote": data.get("quote", quote),
            "rate": float(rate),
            "date": data.get("date"),
            "provider": "Frankfurter v2 (central-bank reference data)",
        }
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        detail = f"HTTP {exc.response.status_code}" if exc.response is not None else type(exc).__name__
        raise HTTPException(status_code=503, detail=f"FX provider returned an error: {detail}") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"FX provider unavailable: {type(exc).__name__}") from exc


@app.get("/tools/macro")
async def macro(country: str = "US", indicator: str = "FP.CPI.TOTL.ZG"):
    try:
        url = f"{WORLD_BANK}/country/{country}/indicator/{indicator}"
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            response = await client.get(url, params={"format": "json", "per_page": 10})
            response.raise_for_status()
            data = response.json()
        observations = data[1] if isinstance(data, list) and len(data) > 1 else []
        latest = next((x for x in observations if x.get("value") is not None), None)
        return {"country": country.upper(), "indicator": indicator, "latest": latest, "provider": "World Bank Open Data"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Macro provider unavailable: {type(exc).__name__}") from exc


@app.get("/tools/market")
async def market(symbol: str):
    """Latest quote. Indian listings (.BSE/.BO/.NS) try Yahoo's NSE chart first, then Alpha Vantage; other
    symbols try Alpha Vantage first. Each provider gets 6 s (live eval 2026-11-12: Alpha Vantage 15 s +
    Yahoo 12 s timeouts in series made "What is Zomato's share price?" take 38 s)."""
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()
    symbol = symbol.upper().strip()
    indian = symbol.endswith((".BSE", ".BO", ".NS"))

    async def alpha():
        if not api_key:
            return None
        async with httpx.AsyncClient(timeout=6, follow_redirects=True) as client:
            response = await client.get(ALPHA_VANTAGE, params={"function": "GLOBAL_QUOTE", "symbol": symbol, "apikey": api_key})
            response.raise_for_status()
            payload = response.json()
        quote = payload.get("Global Quote") or {}
        if not quote.get("05. price"):
            return None
        return {
            "symbol": quote.get("01. symbol") or symbol, "price": float(quote["05. price"]),
            "open": float(quote["02. open"]) if quote.get("02. open") else None,
            "high": float(quote["03. high"]) if quote.get("03. high") else None,
            "low": float(quote["04. low"]) if quote.get("04. low") else None,
            "volume": int(float(quote["06. volume"])) if quote.get("06. volume") else None,
            "latest_trading_day": quote.get("07. latest trading day"),
            "previous_close": float(quote["08. previous close"]) if quote.get("08. previous close") else None,
            "change": float(quote["09. change"]) if quote.get("09. change") else None,
            "change_percent": quote.get("10. change percent"), "provider": "Alpha Vantage GLOBAL_QUOTE",
        }

    async def yahoo(ticker):
        async with httpx.AsyncClient(timeout=6, follow_redirects=True, headers={"User-Agent": "FinDoc/6.5 market-quote"}) as client:
            response = await client.get(f"{YAHOO_CHART}/{ticker}", params={"range": "5d", "interval": "1d"})
            response.raise_for_status(); payload = response.json()
        result = (((payload.get("chart") or {}).get("result") or [None])[0] or {})
        meta = result.get("meta") or {}; price = meta.get("regularMarketPrice"); prev = meta.get("chartPreviousClose") or meta.get("previousClose")
        if price is None or str(meta.get("symbol", "")).upper() != ticker.upper():
            return None
        change = (float(price) - float(prev)) if prev not in (None, 0) else None
        pct = (change / float(prev) * 100) if change is not None and prev not in (None, 0) else None
        return {"symbol": symbol, "price": float(price), "open": meta.get("regularMarketOpen"), "high": meta.get("regularMarketDayHigh"),
                "low": meta.get("regularMarketDayLow"), "volume": meta.get("regularMarketVolume"), "latest_trading_day": meta.get("regularMarketTime"),
                "previous_close": prev, "change": change, "change_percent": f"{pct:.2f}%" if pct is not None else None,
                "currency": meta.get("currency"),
                "provider": "Yahoo Finance chart" if indian else "Yahoo Finance chart fallback"}

    base = symbol.rsplit(".", 1)[0] if indian else symbol
    yahoo_tickers = [base + ".NS", base + ".BO"] if indian else [symbol]
    order = ([lambda t=t: yahoo(t) for t in yahoo_tickers] + [alpha]) if indian else ([alpha] + [lambda t=t: yahoo(t) for t in yahoo_tickers])
    last = None
    for attempt in order:
        try:
            got = await attempt()
            if got:
                return got
        except Exception as exc:
            last = exc
    raise HTTPException(status_code=503, detail=f"Market provider unavailable: {type(last).__name__ if last else 'NoQuote'}")



@app.get("/tools/company-overview")
async def company_overview(symbol: str):
    """Return market-cap and valuation inputs from Alpha Vantage OVERVIEW when configured."""
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="ALPHA_VANTAGE_API_KEY is not configured")
    symbol = symbol.upper().strip()
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(ALPHA_VANTAGE, params={"function": "OVERVIEW", "symbol": symbol, "apikey": api_key})
            response.raise_for_status()
            payload = response.json()
        if payload.get("Note"):
            raise HTTPException(status_code=429, detail="Alpha Vantage rate limit reached")
        if payload.get("Information"):
            raise HTTPException(status_code=503, detail="Company overview is unavailable under the current provider request or entitlement")
        if not payload or not payload.get("Symbol"):
            raise HTTPException(status_code=404, detail=f"No company overview returned for {symbol}")
        def num(key: str):
            value = payload.get(key)
            if value in (None, "", "None", "-"):
                return None
            try:
                return float(value)
            except Exception:
                return None
        return {
            "symbol": payload.get("Symbol") or symbol,
            "name": payload.get("Name"),
            "currency": payload.get("Currency"),
            "exchange": payload.get("Exchange"),
            "market_cap": num("MarketCapitalization"),
            "shares_outstanding": num("SharesOutstanding"),
            "pe_ratio": num("PERatio"),
            "price_to_book": num("PriceToBookRatio"),
            "ev_to_revenue": num("EVToRevenue"),
            "ev_to_ebitda": num("EVToEBITDA"),
            "dividend_yield": num("DividendYield"),
            "profit_margin": num("ProfitMargin"),
            "provider": "Alpha Vantage OVERVIEW",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Company overview provider unavailable: {type(exc).__name__}") from exc


def _alpha_gold_payload(payload: Any) -> dict[str, Any]:
    """Validate Alpha Vantage GOLD_SILVER_SPOT; reject FX or ambiguous units."""
    import math
    if isinstance(payload, list):
        if len(payload) != 1 or not isinstance(payload[0], dict):
            raise ValueError("Unexpected gold-spot response")
        payload = payload[0]
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        payload = payload["data"]
    if not isinstance(payload, dict) or any(x in payload for x in ("Note", "Information", "Error Message")):
        raise ValueError("Gold-spot provider returned no usable quote")
    symbol = str(payload.get("symbol") or payload.get("metal") or "gold").lower()
    if symbol not in {"gold", "xau"}:
        raise ValueError("Gold-spot provider returned a different instrument")
    # Only a spot quote in USD per troy ounce may be normalized to our contract.
    unit = str(payload.get("unit") or "USD/troy oz").lower().replace(" ", "")
    currency = str(payload.get("currency") or "USD").upper()
    if currency != "USD" or not any(u in unit for u in ("oz", "ounce")):
        raise ValueError("Gold-spot provider returned unsupported currency or unit")
    price = float(payload.get("price"))
    if not math.isfinite(price) or not (0 < price < 100000):
        raise ValueError("Invalid Alpha Vantage gold price")
    return {
        "symbol": "XAUUSD", "price_usd_per_oz": price,
        "as_of": str(payload.get("timestamp") or payload.get("date") or "Provider timestamp unavailable"),
        "provider": "Alpha Vantage GOLD_SILVER_SPOT", "quote_type": "spot_reference",
    }


@app.get("/tools/gold")
async def gold():
    """Validated USD/troy oz gold quotes, with optional key-backed fallback.

    Never replace a gold observation with FX data. Each provider is isolated and
    failures remain in server logs; consumer receives an explicit 503 if none work.
    """
    import logging
    log = logging.getLogger(__name__)
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()
    async with httpx.AsyncClient(timeout=7, follow_redirects=True, headers={"User-Agent": "FinDoc/6.4"}) as client:
        try:
            response = await client.get("https://api.gold-api.com/price/XAU")
            response.raise_for_status()
            payload = response.json()
            value = float(payload["price"])
            import math
            if not math.isfinite(value) or not (0 < value < 100000):
                raise ValueError("Invalid XAU spot quote")
            return {
                "symbol": "XAUUSD", "price_usd_per_oz": value,
                "as_of": str(payload.get("updatedAt") or "Provider timestamp unavailable"),
                "provider": "Gold API XAU/USD spot reference", "quote_type": "spot_reference",
            }
        except Exception as exc:
            log.warning("Gold API reference unavailable: %s", type(exc).__name__)
        # An existing configured premium provider is preferable to guessing from FX
        # or presenting a futures quote as a spot price. Never log the URL with key.
        if api_key:
            try:
                response = await client.get(ALPHA_VANTAGE, params={
                    "function": "GOLD_SILVER_SPOT", "symbol": "GOLD", "apikey": api_key,
                })
                response.raise_for_status()
                return _alpha_gold_payload(response.json())
            except Exception as exc:
                log.warning("Alpha Vantage gold spot unavailable: %s", type(exc).__name__)
        try:
            response = await client.get(STOOQ_QUOTE, params={"s": "xauusd", "f": "sd2t2ohlcv", "e": "csv"})
            response.raise_for_status()
            import csv, io, math
            records = list(csv.DictReader(io.StringIO(response.text)))
            if not records:
                raise ValueError("No gold closing price")
            row = {str(k).lower(): v for k, v in records[0].items()}
            if str(row.get("symbol", "")).lower() not in {"xauusd", "xauusd."}:
                raise ValueError("Invalid gold symbol")
            value = float(row["close"])
            if not math.isfinite(value) or not (0 < value < 100000):
                raise ValueError("Invalid gold closing price")
            return {
                "symbol": "XAUUSD", "price_usd_per_oz": value,
                "as_of": " ".join(x for x in (row.get("date"), row.get("time")) if x),
                "provider": "Stooq XAU/USD reference close", "quote_type": "delayed_or_close",
            }
        except Exception as exc:
            log.warning("Stooq gold reference unavailable: %s", type(exc).__name__)
    raise HTTPException(status_code=503, detail="Gold quotation temporarily unavailable from the configured providers")


async def _yahoo_index(symbol: str, label: str) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers={"User-Agent":"Mozilla/5.0 FinDoc/6.0"}) as client:
            response = await client.get(f"{YAHOO_CHART}/{symbol}", params={"range":"1d", "interval":"5m"})
            response.raise_for_status()
            payload = response.json()
        result = (((payload.get("chart") or {}).get("result") or [None])[0] or {})
        meta = result.get("meta") or {}
        price = meta.get("regularMarketPrice")
        previous = meta.get("chartPreviousClose") or meta.get("previousClose")
        change = (float(price)-float(previous)) if price is not None and previous not in (None,0) else None
        pct = (change/float(previous)*100) if change is not None and previous not in (None,0) else None
        return {"symbol":symbol, "label":label, "price":price, "change":change, "change_pct":pct, "currency":meta.get("currency"), "available":price is not None}
    except Exception as exc:
        return {"symbol":symbol, "label":label, "available":False, "error":str(exc)}


@app.get("/tools/ticker")
async def ticker():
    indexes = await asyncio.gather(
        _yahoo_index("%5EBSESN", "SENSEX"),
        _yahoo_index("%5ENSEI", "NIFTY 50"),
        _yahoo_index("%5EGSPC", "S&P 500"),
    )
    news = []
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()
    if api_key:
        try:
            async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
                r = await client.get(ALPHA_VANTAGE, params={"function":"NEWS_SENTIMENT", "topics":"financial_markets", "limit":8, "apikey":api_key})
                r.raise_for_status()
                payload = r.json()
            for item in (payload.get("feed") or [])[:8]:
                news.append({"title":item.get("title"), "url":item.get("url"), "source":item.get("source"), "time_published":item.get("time_published")})
        except Exception:
            pass
    gold_item = None
    try:
        gold_item = await gold()
    except Exception:
        gold_item = None
    items = list(indexes)
    if gold_item:
        items.append({"symbol":"XAUUSD", "label":"Gold", "price":gold_item.get("price_usd_per_oz"), "currency":"USD/oz", "available":True})
    return {"available":any(x.get("available") for x in items), "items":items, "news":news, "provider":"Yahoo Finance chart + Stooq + Alpha Vantage news"}

def _latest_fact(us_gaap: dict[str, Any], concepts: list[str], label: str) -> dict[str, Any] | None:
    for concept in concepts:
        node = us_gaap.get(concept)
        if not node:
            continue
        units = node.get("units") or {}
        # Prefer monetary USD, then shares/USD-per-share, then any unit.
        preferred_units = [u for u in ("USD", "shares", "USD/shares", "pure") if u in units]
        preferred_units.extend(u for u in units if u not in preferred_units)
        for unit in preferred_units:
            observations = [o for o in (units.get(unit) or []) if o.get("val") is not None]
            if not observations:
                continue
            # Filed date best approximates the newest public disclosure. End date breaks ties.
            observations.sort(key=lambda o: (str(o.get("filed") or ""), str(o.get("end") or "")), reverse=True)
            obs = observations[0]
            return {
                "concept": concept,
                "label": label,
                "value": obs.get("val"),
                "unit": unit,
                "period": obs.get("end") or obs.get("fy") or obs.get("frame"),
                "filed": obs.get("filed"),
                "form": obs.get("form"),
                "fy": obs.get("fy"),
                "fp": obs.get("fp"),
                "accession": obs.get("accn"),
            }
    return None


@app.get("/tools/sec/company-facts")
async def sec_company_facts(ticker: str):
    ticker = ticker.upper().strip()
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent:
        app_email = os.getenv("APPLICATION_EMAIL", "").strip()
        if app_email:
            user_agent = f"FinDoc Analyzer/6.2 contact={app_email}"
        else:
            raise HTTPException(status_code=503, detail="SEC identity is not configured; set SEC_USER_AGENT or APPLICATION_EMAIL")
    common_headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
    try:
        async with httpx.AsyncClient(timeout=18, follow_redirects=True, headers=common_headers) as client:
            tickers_response = await client.get(SEC_TICKERS)
            tickers_response.raise_for_status()
            mapping = tickers_response.json()
            company = next((v for v in mapping.values() if str(v.get("ticker", "")).upper() == ticker), None)
            if not company:
                raise HTTPException(status_code=404, detail=f"SEC ticker {ticker} was not found")
            cik = str(company["cik_str"]).zfill(10)
            facts_response = await client.get(f"{SEC_COMPANY_FACTS}/CIK{cik}.json")
            facts_response.raise_for_status()
            payload = facts_response.json()
        us_gaap = ((payload.get("facts") or {}).get("us-gaap") or {})
        mappings = [
            (["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"], "Revenue"),
            (["NetIncomeLoss", "ProfitLoss"], "Net income"),
            (["Assets"], "Total assets"),
            (["Liabilities"], "Total liabilities"),
            (["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"], "Stockholders' equity"),
            (["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"], "Cash and cash equivalents"),
            (["EarningsPerShareDiluted"], "Diluted EPS"),
        ]
        facts = [f for concepts, label in mappings if (f := _latest_fact(us_gaap, concepts, label))]
        return {
            "ticker": ticker,
            "cik": cik,
            "entity_name": payload.get("entityName") or company.get("title"),
            "latest_facts": facts,
            "provider": "SEC EDGAR Company Facts",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"SEC Company Facts unavailable: {type(exc).__name__}") from exc
