"""Standards-based Model Context Protocol server for FinDoc Analyzer.

The main FinDoc app uses the local HTTP gateway on port 8010 for a predictable demo,
while this MCP server exposes the same finance tools to MCP clients/Inspector.
"""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# One authoritative backend configuration; never serialize credential values.
load_dotenv(Path(__file__).resolve().parents[1] / '.env', override=False)
from typing import Any
from functools import wraps

import httpx
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("FinDoc Financial Data")
FRANKFURTER = "https://api.frankfurter.dev"


def _safe_provider_errors(func):
    """Do not expose key-bearing request URLs or raw provider bodies to clients."""
    @wraps(func)
    async def safe(*args, **kwargs):
        try:
            return await func(*args, **kwargs)
        except Exception as exc:
            return {"error": "Financial provider unavailable", "error_type": type(exc).__name__}
    return safe


@mcp.tool()
@_safe_provider_errors
async def get_fx_rate(base: str, quote: str) -> dict:
    """Get the latest central-bank reference FX rate for an ISO currency pair."""
    base, quote = base.upper().strip(), quote.upper().strip()
    if base == quote:
        return {"base": base, "quote": quote, "rate": 1.0, "date": "latest", "provider": "Identity rate"}
    async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
        r = await client.get(f"{FRANKFURTER}/v2/rate/{base}/{quote}")
        r.raise_for_status()
        data = r.json()
    return {"base": data.get("base", base), "quote": data.get("quote", quote), "rate": float(data["rate"]), "date": data.get("date"), "provider": "Frankfurter v2"}


@mcp.tool()
@_safe_provider_errors
async def get_macro_indicator(country: str, indicator: str = "FP.CPI.TOTL.ZG") -> dict:
    """Get the latest non-null World Bank macroeconomic indicator observation."""
    async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
        r = await client.get(f"https://api.worldbank.org/v2/country/{country}/indicator/{indicator}", params={"format": "json", "per_page": 10})
        r.raise_for_status()
        data = r.json()
    observations = data[1] if isinstance(data, list) and len(data) > 1 else []
    latest = next((x for x in observations if x.get("value") is not None), None)
    return {"country": country.upper(), "indicator": indicator, "latest": latest, "provider": "World Bank Open Data"}


@mcp.tool()
@_safe_provider_errors
async def get_market_quote(symbol: str) -> dict:
    """Get a latest-available equity quote through Alpha Vantage when configured."""
    key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()
    if not key:
        return {"error": "ALPHA_VANTAGE_API_KEY is not configured"}
    symbol = symbol.upper().strip()
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        r = await client.get("https://www.alphavantage.co/query", params={"function": "GLOBAL_QUOTE", "symbol": symbol, "apikey": key})
        r.raise_for_status()
        payload = r.json()
    quote = payload.get("Global Quote") or {}
    if not quote.get("05. price"):
        return {"symbol": symbol, "error": "No quote returned; provider availability or entitlement may be limited"}
    return {
        "symbol": quote.get("01. symbol") or symbol,
        "price": float(quote["05. price"]),
        "latest_trading_day": quote.get("07. latest trading day"),
        "change": float(quote["09. change"]) if quote.get("09. change") else None,
        "change_percent": quote.get("10. change percent"),
        "provider": "Alpha Vantage GLOBAL_QUOTE",
    }



@mcp.tool()
@_safe_provider_errors
async def get_company_overview(symbol: str) -> dict:
    """Get market-cap and valuation inputs from Alpha Vantage OVERVIEW when configured."""
    key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()
    if not key:
        return {"error": "ALPHA_VANTAGE_API_KEY is not configured"}
    symbol = symbol.upper().strip()
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        r = await client.get("https://www.alphavantage.co/query", params={"function": "OVERVIEW", "symbol": symbol, "apikey": key})
        r.raise_for_status()
        payload = r.json()
    if not payload.get("Symbol"):
        return {"symbol": symbol, "error": "No company overview returned; provider availability or entitlement may be limited"}
    def num(key: str):
        value = payload.get(key)
        if value in (None, "", "None", "-"):
            return None
        try:
            return float(value)
        except Exception:
            return None
    return {
        "symbol": payload.get("Symbol") or symbol, "name": payload.get("Name"),
        "currency": payload.get("Currency"), "exchange": payload.get("Exchange"),
        "market_cap": num("MarketCapitalization"), "shares_outstanding": num("SharesOutstanding"),
        "pe_ratio": num("PERatio"), "price_to_book": num("PriceToBookRatio"),
        "ev_to_revenue": num("EVToRevenue"), "ev_to_ebitda": num("EVToEBITDA"),
        "dividend_yield": num("DividendYield"), "provider": "Alpha Vantage OVERVIEW",
    }

def _latest_fact(us_gaap: dict[str, Any], concepts: list[str], label: str) -> dict[str, Any] | None:
    for concept in concepts:
        node = us_gaap.get(concept)
        if not node:
            continue
        units = node.get("units") or {}
        for unit in [*(["USD"] if "USD" in units else []), *[u for u in units if u != "USD"]]:
            obs = [x for x in (units.get(unit) or []) if x.get("val") is not None]
            if not obs:
                continue
            obs.sort(key=lambda x: (str(x.get("filed") or ""), str(x.get("end") or "")), reverse=True)
            x = obs[0]
            return {"concept": concept, "label": label, "value": x.get("val"), "unit": unit, "period": x.get("end") or x.get("fy"), "filed": x.get("filed"), "form": x.get("form")}
    return None


@mcp.tool()
@_safe_provider_errors
async def get_sec_company_facts(ticker: str) -> dict:
    """Get headline standardized XBRL facts from SEC EDGAR Company Facts. Requires SEC_USER_AGENT."""
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent:
        return {"error": "SEC_USER_AGENT is not configured"}
    ticker = ticker.upper().strip()
    headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
    async with httpx.AsyncClient(timeout=18, follow_redirects=True, headers=headers) as client:
        t = await client.get("https://www.sec.gov/files/company_tickers.json")
        t.raise_for_status()
        company = next((v for v in t.json().values() if str(v.get("ticker", "")).upper() == ticker), None)
        if not company:
            return {"ticker": ticker, "error": "Ticker not found in SEC mapping"}
        cik = str(company["cik_str"]).zfill(10)
        r = await client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
        r.raise_for_status()
        payload = r.json()
    us_gaap = ((payload.get("facts") or {}).get("us-gaap") or {})
    specs = [
        (["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"], "Revenue"),
        (["NetIncomeLoss", "ProfitLoss"], "Net income"), (["Assets"], "Total assets"),
        (["Liabilities"], "Total liabilities"), (["StockholdersEquity"], "Stockholders' equity"),
        (["CashAndCashEquivalentsAtCarryingValue"], "Cash and cash equivalents"), (["EarningsPerShareDiluted"], "Diluted EPS"),
    ]
    facts = [f for concepts, label in specs if (f := _latest_fact(us_gaap, concepts, label))]
    return {"ticker": ticker, "cik": cik, "entity_name": payload.get("entityName") or company.get("title"), "latest_facts": facts, "provider": "SEC EDGAR Company Facts"}


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8011, stateless_http=True, json_response=True)
