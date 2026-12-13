from __future__ import annotations

import asyncio

import asyncio
import logging
import re
from typing import Any

import httpx

from app.core.settings import settings
from app.services.market_intents import is_gold_quote_request

logger = logging.getLogger(__name__)

_CURRENCY_PATTERNS = {
    "USD": (r"\busd\b", r"\bu\.?s\.?\s+dollar\w*\b", r"\bus\s+dollar\w*\b"),
    "INR": (r"\binr\b", r"\bindian\s+rupee\w*\b", r"\brupee\w*\b"),
    "EUR": (r"\beur\b", r"\beuro\w*\b"),
    "GBP": (r"\bgbp\b", r"\bbritish\s+pound\w*\b", r"\bpound\s+sterling\b", r"\bpound\w*\b"),
    "JPY": (r"\bjpy\b", r"\bjapanese\s+yen\b", r"\byen\b"),
    "CAD": (r"\bcad\b", r"\bcanadian\s+dollar\w*\b"),
    "AUD": (r"\baud\b", r"\baustralian\s+dollar\w*\b"),
    "CHF": (r"\bchf\b", r"\bswiss\s+franc\w*\b"),
    "SGD": (r"\bsgd\b", r"\bsingapore\s+dollar\w*\b", r"\bsingaporean\s+dollar\w*\b"),
    "AED": (r"\baed\b", r"\buae\s+dirham\w*\b", r"\bemirati\s+dirham\w*\b"),
    "CNY": (r"\bcny\b", r"\bchinese\s+yuan\b", r"\byuan\b", r"\brmb\b"),
    "HKD": (r"\bhkd\b", r"\bhong\s+kong\s+dollar\w*\b"),
    "SAR": (r"\bsar\b", r"\bsaudi\s+riyal\w*\b"),
}

_COUNTRIES = {
    "india": "IN", "indian": "IN", "united states": "US", "usa": "US", "us": "US", "america": "US",
    "uk": "GB", "united kingdom": "GB", "germany": "DE", "france": "FR", "china": "CN", "japan": "JP",
    "singapore": "SG", "uae": "AE", "saudi arabia": "SA", "canada": "CA", "australia": "AU",
}

_MACRO = {
    "inflation": ("FP.CPI.TOTL.ZG", "Inflation, consumer prices (annual %)"),
    "gdp growth": ("NY.GDP.MKTP.KD.ZG", "GDP growth (annual %)"),
    "gdp": ("NY.GDP.MKTP.CD", "GDP (current US$)"),
    "unemployment": ("SL.UEM.TOTL.ZS", "Unemployment, total (% of labor force)"),
}


_IN_PROCESS = {"", "inprocess", "in-process", "internal"}
_GATEWAY_APP = None


def _gateway_app():
    """The MCP gateway FastAPI app (mcp-server/server.py), loaded once into this process."""
    global _GATEWAY_APP
    if _GATEWAY_APP is None:
        import importlib.util
        from app.core.settings import PROJECT_ROOT
        spec = importlib.util.spec_from_file_location("findoc_mcp_gateway", PROJECT_ROOT / "mcp-server" / "server.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _GATEWAY_APP = module.app
    return _GATEWAY_APP


def in_process() -> bool:
    """In-process gateway when configured, and also in production when the URL points at this machine's loopback:
    the single-process 512 MB plan never runs a second gateway port, so a copied local value such as
    http://127.0.0.1:8010 would otherwise make every tool call and the health check fail ("Offline", 2.7)."""
    url = (settings.mcp_server_url or "").strip().lower()
    if url in _IN_PROCESS:
        return True
    if (settings.app_env or "").lower() == "production":
        from urllib.parse import urlparse
        host = (urlparse(url if "://" in url else "http://" + url).hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "0.0.0.0", "::1"}
    return False


def gateway_client(timeout: float) -> httpx.AsyncClient:
    """MCP_SERVER_URL=inprocess runs the gateway inside this API process over ASGI (one process on the
    512 MB Render plan; nothing listens on a second port and the tool routes are never public).
    Any other value is the URL of a separately running gateway (local OneClick)."""
    if in_process():
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=_gateway_app()), base_url="http://mcp-gateway.internal",
                                 timeout=timeout)
    return httpx.AsyncClient(base_url=settings.mcp_server_url.rstrip("/"), timeout=timeout, follow_redirects=True)


class FinancialMCPService:
    """External finance context via a local MCP-compatible gateway.

    Core no-key tools: FX (Frankfurter) and macro indicators (World Bank).
    Optional enterprise enrichments: Alpha Vantage market quotes and SEC Company
    Facts, both explicitly configured through environment variables.
    """

    def _pair(self, query: str) -> tuple[str, str]:
        text = re.sub(r"[^a-zA-Z0-9/. ]+", " ", query).lower()
        hits: list[tuple[int, str]] = []
        for code, patterns in _CURRENCY_PATTERNS.items():
            best = None
            for pattern in patterns:
                m = re.search(pattern, text)
                if m and (best is None or m.start() < best):
                    best = m.start()
            if best is not None:
                hits.append((best, code))
        hits.sort()
        ordered: list[str] = []
        for _, code in hits:
            if code not in ordered:
                ordered.append(code)
        if len(ordered) >= 2:
            return ordered[0], ordered[1]
        if len(ordered) == 1:
            code = ordered[0]
            return ("USD", "INR") if code == "INR" else (code, "INR")
        return "USD", "INR"

    def _amount(self, query: str) -> float:
        for token in re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", query.replace(",", "")):
            value = float(token)
            if 1900 <= value <= 2100 and value.is_integer():
                continue
            return value
        return 1.0

    @staticmethod
    def _country(query: str) -> str:
        q = query.lower()
        for name, code in sorted(_COUNTRIES.items(), key=lambda x: len(x[0]), reverse=True):
            if re.search(rf"\b{re.escape(name)}\b", q):
                return code
        return "US"

    @staticmethod
    def _ticker(query: str) -> str | None:
        # Explicit $MSFT / ticker MSFT / uppercase token. Exclude currencies/periods.
        m = re.search(r"\$([A-Z][A-Z0-9.-]{0,19})\b", query)
        if m:
            return m.group(1)
        m = re.search(r"\bticker\s+([A-Z][A-Z0-9.-]{0,19})\b", query, re.I)
        if m:
            return m.group(1).upper()
        # Resolve verified Indian company names to their configured exchange mapping.
        from app.investment.request_binding import explicit_inputs
        from app.investment.universe import UNIVERSE
        symbols,_,_=explicit_inputs(query)
        if len(symbols)==1:
            return UNIVERSE[symbols[0]].get('provider_symbol')
        excluded = set(_CURRENCY_PATTERNS) | {"GDP", "CPI", "FY", "PAT", "EBIT", "EBITDA", "SEC", "USA", "INR", "USD"}
        for token in re.findall(r"\b[A-Z][A-Z0-9.-]{1,19}\b", query):
            if token not in excluded:
                return token
        return None

    @staticmethod
    def should_use(query: str) -> bool:
        """Return True only when the query explicitly asks for external/live finance data.

        This prevents generic words such as ``latest`` from escaping a selected document
        and accidentally calling an external provider.
        """
        q = query.lower()
        if is_gold_quote_request(query):
            return True
        currency_hits = sum(1 for _code, pats in _CURRENCY_PATTERNS.items() if any(re.search(p, q) for p in pats))
        if currency_hits >= 2 or any(x in q for x in ("exchange rate", "fx rate", "convert", "conversion", " to inr", " to usd", " to eur", " to sgd")):
            return True
        return any(x in q for x in (
            "inflation", "gdp", "unemployment", "macro indicator", "world bank",
            "sec company facts", "sec facts", "company facts", "xbrl facts",
            "stock price", "share price", "market price", "market quote", "current price", "market cap",
            "gold price", "price of gold", "gold rate", "xau", "bullion", "gold today", "rate of gold", "cost of gold",
        ))

    @staticmethod
    def _tool_kind(query: str) -> str:
        q = query.lower()
        # Asset intent outranks generic conversion words. "Convert the gold price to
        # INR" is still a gold request with a deterministic currency conversion; it
        # must never collapse into a plain USD/INR FX quote.
        if is_gold_quote_request(query):
            return "gold"
        if any(x in q for x in ("inflation", "gdp", "unemployment", "macro indicator", "world bank")):
            return "macro"
        if any(x in q for x in ("sec company facts", "sec facts", "company facts", "xbrl facts")):
            return "sec"
        if any(x in q for x in ("stock price", "share price", "market price", "market quote", "current price", "market cap")):
            return "market"
        currency_hits = sum(1 for code, pats in _CURRENCY_PATTERNS.items() if any(re.search(p, q) for p in pats))
        if currency_hits >= 2 or any(x in q for x in ("exchange rate", "fx rate", "convert", "conversion", " to inr", " to usd", " to eur", " to sgd")):
            return "fx"
        # Never silently call USD/INR for a query that lacks an FX pair.
        return "unsupported"

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        async with gateway_client(18) as client:
            response = await client.get(path, params=params)
            response.raise_for_status()
            data = response.json()
        data["_endpoint"] = f"{client.base_url}{path}"
        return data

    async def _public_market_reference(self,query):
        from app.data.public_history import reference_quote
        try:
            ticker=self._ticker(query)
            if not ticker:return None
            data=await asyncio.to_thread(reference_quote,ticker)
        except ValueError:return None
        if not data.get('available'):return None
        day=data['as_of'][:10];display=f"{data['price']:,.2f} INR"
        # Plain words only (live 2026-11-13: "public reference observation", "provider was unavailable" reached the answer).
        return {'tool':'get_market_quote','available':True,'source':data['source'],'data':data,
                'source_url':data['url'],'endpoint':data['url'],'quote_type':'dated reference',
                'answer':f"{data['entity']} ({data['exchange']}) last traded at ₹{data['price']:,.2f}.",
                'evidence':[{'metric':data['entity']+' share price','raw_value':data['price'],
                  'display_value':display,'unit':'INR','period':data['as_of'],'source_type':'MCP','source':data['source'],
                  'inputs':['observation_date='+day]}]}

    async def _indian_live_quote(self, ticker: str):
        """NSE first, then BSE, via the public chart transport the answer charts use (works on Render)."""
        from app.data.public_history import live_quote
        data = await asyncio.to_thread(live_quote, ticker)
        if not data.get('available'):
            return None
        display = f"{data['price']:,.2f} INR"
        return {'tool': 'get_market_quote', 'available': True, 'source': data['source'], 'data': data,
                'source_url': data['url'], 'endpoint': data['url'], 'quote_type': 'last traded price',
                'answer': f"{data['entity']} ({data['exchange']}: {data['symbol']}) last traded at ₹{data['price']:,.2f}.",
                'evidence': [{'metric': data['entity'] + ' share price', 'raw_value': data['price'], 'display_value': display,
                              'unit': 'INR', 'period': data['as_of'], 'source_type': 'MCP', 'source': data['source'],
                              'formula': None, 'inputs': ['exchange=' + data['exchange']]}]}

    async def query(self, query: str) -> dict[str, Any]:
        if not settings.mcp_enabled:
            return {"tool": "disabled", "data": {}, "source": "MCP disabled", "answer": "External finance tools are disabled."}

        kind = self._tool_kind(query)
        if kind == "unsupported":
            return {
                "tool": "unsupported_market_intent", "data": {}, "source": "FinDoc financial tools",
                "answer": "Please specify which financial market rate or instrument you want, such as gold (USD/troy oz) or USD/INR exchange rate.",
                "evidence": [], "available": False,
            }
        try:
            if kind == "macro":
                q = query.lower()
                indicator_key = "inflation" if "inflation" in q else "unemployment" if "unemployment" in q else "gdp growth" if "gdp growth" in q else "gdp"
                indicator, label = _MACRO[indicator_key]
                country = self._country(query)
                data = await self._get("/tools/macro", {"country": country, "indicator": indicator})
                latest = data.get("latest") or {}
                value = latest.get("value")
                date = latest.get("date")
                if value is None:
                    raise RuntimeError("World Bank returned no non-null observation")
                unit = "%" if indicator_key in {"inflation", "gdp growth", "unemployment"} else "USD"
                display = f"{float(value):.2f}%" if unit == "%" else f"${float(value):,.0f}"
                return {
                    "tool": "get_macro_indicator",
                    "data": data,
                    "source": data.get("provider") or "World Bank Open Data",
                    "endpoint": data.get("_endpoint"),
                    "answer": f"The latest available **{label}** observation for **{country}** is **{display}** for **{date}**.",
                    "evidence": [{
                        "metric": label, "raw_value": float(value), "display_value": display, "unit": unit,
                        "period": str(date), "source_type": "MCP", "source": data.get("provider") or "World Bank Open Data",
                        "formula": None, "inputs": [],
                    }],
                }

            if kind == "gold":
                data = await self._get("/tools/gold", {})
                price = data.get("price_usd_per_oz")
                if price is None:
                    raise RuntimeError("Gold provider returned no price")
                usd_oz = float(price)
                display = f"${usd_oz:,.2f}/troy oz"
                evidence = [{
                    "metric": "Gold price", "raw_value": usd_oz, "display_value": display, "unit": "USD/troy oz",
                    "period": str(data.get("as_of") or "latest"), "source_type": "MCP", "source": data.get("provider") or "FinDoc Financial MCP",
                    "formula": None, "inputs": [],
                }]
                inr_line = ""
                try:
                    fx = await self._get("/tools/fx", {"base": "USD", "quote": "INR"})
                    rate = float(fx.get("rate"))
                    inr_10g = usd_oz * rate / 31.1034768 * 10.0
                    inr_display = f"₹{inr_10g:,.0f}/10g"
                    inr_line = f" Approximate INR reference: **{inr_display}**, using USD/INR **{rate:,.4f}**."
                    evidence.append({
                        "metric": "Gold price converted to INR per 10g", "raw_value": inr_10g, "display_value": inr_display, "unit": "INR/10g",
                        "period": str(fx.get("date") or data.get("as_of") or "latest"), "source_type": "CALCULATOR",
                        "source": f"{data.get('provider') or 'Gold MCP'} + {fx.get('provider') or 'FX MCP'}",
                        "formula": "USD/oz × USDINR ÷ 31.1034768 × 10",
                        "inputs": [f"gold_usd_per_oz={usd_oz}", f"usd_inr={rate}"],
                    })
                    data["usd_inr"] = rate
                    data["price_inr_per_10g"] = round(inr_10g, 2)
                except Exception as fx_exc:
                    logger.info("Gold INR conversion unavailable: %s", fx_exc)
                return {
                    "tool": "get_gold_price", "data": data, "source": data.get("provider") or "FinDoc Financial MCP",
                    "available": True, "quote_type": data.get("quote_type") or "reference",
                    "endpoint": data.get("_endpoint"),
                    "answer": (
                        f"The gold {data.get('quote_type') or 'reference'} price from {data.get('provider') or 'the connected gold provider'} "
                        f"is **{display}** (observation: {data.get('as_of') or 'time not provided'})."
                        f"{inr_line}"
                    ),
                    "evidence": evidence,
                }

            if kind == "market":
                ticker = self._ticker(query)
                if not ticker:
                    return {
                        "tool": "get_market_quote", "data": {}, "source": "Alpha Vantage MCP",
                        "answer": "For a live market quote, include a ticker symbol such as MSFT, AAPL, or RELIANCE.BSE.", "evidence": [],
                    }
                if ticker.upper().endswith((".BSE", ".BO", ".NS", ".NSE")):
                    live = await self._indian_live_quote(ticker)
                    if live:
                        return live
                data = await self._get("/tools/market", {"symbol": ticker})
                price = data.get("price")
                if price is None:
                    raise RuntimeError("Market provider returned no price")
                display = f"{float(price):,.2f}"
                day = data.get("latest_trading_day")
                if isinstance(day, (int, float)) and not isinstance(day, bool):   # Yahoo epoch seconds, not a date
                    from datetime import datetime, timedelta, timezone
                    day = datetime.fromtimestamp(float(day), timezone(timedelta(hours=5, minutes=30))).isoformat(timespec="minutes")
                    data["latest_trading_day"] = day
                return {
                    "tool": "get_market_quote", "data": data, "source": data.get("provider") or "Alpha Vantage",
                    "endpoint": data.get("_endpoint"),
                    "answer": f"{ticker} last traded at {display}.",
                    "evidence": [{
                        "metric": f"{ticker} market price", "raw_value": float(price), "display_value": display, "unit": data.get("currency") or "market currency",
                        "period": str(data.get("latest_trading_day") or "latest"), "source_type": "MCP", "source": data.get("provider") or "Alpha Vantage",
                        "formula": None, "inputs": [],
                    }],
                }

            if kind == "sec":
                ticker = self._ticker(query)
                if not ticker:
                    return {
                        "tool": "get_sec_company_facts", "data": {}, "source": "SEC EDGAR",
                        "answer": "For SEC Company Facts, include the company ticker (for example, AAPL).", "evidence": [],
                    }
                data = await self._get("/tools/sec/company-facts", {"ticker": ticker})
                facts = data.get("latest_facts") or []
                evidence = []
                lines = []
                for fact in facts[:6]:
                    value = fact.get("value")
                    if value is None:
                        continue
                    unit = fact.get("unit") or ""
                    display = f"{value:,.2f}" if isinstance(value, (int, float)) else str(value)
                    lines.append(f"{fact.get('label')}: {display} {unit}".strip())
                    evidence.append({
                        "metric": fact.get("label") or fact.get("concept"), "raw_value": float(value) if isinstance(value, (int, float)) else None,
                        "display_value": f"{display} {unit}".strip(), "unit": unit, "period": fact.get("period"),
                        "source_type": "MCP", "source": "SEC EDGAR Company Facts", "formula": None, "inputs": [],
                    })
                return {
                    "tool": "get_sec_company_facts", "data": data, "source": "SEC EDGAR Company Facts", "endpoint": data.get("_endpoint"),
                    "answer": f"Latest SEC Company Facts available for **{ticker}**: " + ("; ".join(lines) if lines else "no mapped headline facts were returned."),
                    "evidence": evidence,
                }

            # Default: FX
            base, quote = self._pair(query)
            data = await self._get("/tools/fx", {"base": base, "quote": quote})
            rate = data.get("rate")
            if rate is None:
                raise RuntimeError("FX provider returned no rate")
            amount = self._amount(query)
            converted = round(float(rate) * amount, 6)
            data["requested_amount"] = amount
            data["converted_amount"] = converted
            return {
                "tool": "get_fx_rate",
                "data": data,
                "source": data.get("provider") or "FinDoc Financial MCP",
                "endpoint": data.get("_endpoint"),
                "answer": (
                    f"The latest {data.get('base')}/{data.get('quote')} reference rate is **{rate}**. "
                    f"So **{amount:g} {data.get('base')} = {converted:g} {data.get('quote')}**, dated {data.get('date') or 'latest available'}."
                ),
                "evidence": [{
                    "metric": f"{data.get('base')}/{data.get('quote')} FX rate", "raw_value": float(rate), "display_value": str(rate),
                    "unit": "FX rate", "period": str(data.get("date") or "latest"), "source_type": "MCP",
                    "source": data.get("provider") or "FinDoc Financial MCP", "formula": None, "inputs": [],
                }, {
                    "metric": f"{amount:g} {data.get('base')} converted to {data.get('quote')}", "raw_value": converted,
                    "display_value": f"{converted:g} {data.get('quote')}", "unit": data.get("quote"),
                    "period": str(data.get("date") or "latest"), "source_type": "MCP",
                    "source": data.get("provider") or "FinDoc Financial MCP", "formula": f"{amount:g} × {rate}",
                    "inputs": [f"amount={amount:g}", f"rate={rate}"],
                }],
            }
        except Exception as exc:
            # Detailed failures are Admin telemetry, not customer-visible financial evidence.
            logger.warning("Financial MCP tool unavailable (%s): %s", kind, type(exc).__name__)
            if kind=='market':
                try:
                    public=await self._public_market_reference(query)
                    if public:return public
                except Exception:
                    logger.info('Public market fallback unavailable; no quote substituted')
            return {
                "tool": f"get_{kind}", "data": {}, "source": "MCP unavailable", "available": False,
                "error_code": "PROVIDER_UNAVAILABLE", "error_type": type(exc).__name__,
                "answer": (f"I couldn't verify a current {('gold price' if kind == 'gold' else kind.upper() + ' quote')} from the connected market providers right now. No price is shown because the sources are unavailable. Please retry later."), "evidence": [],
            }

    async def company_overview(self, symbol: str) -> dict[str, Any]:
        """Return live/reference company valuation inputs from the MCP gateway."""
        if not settings.mcp_enabled:
            return {"available": False, "symbol": symbol.upper(), "error": "MCP disabled"}
        try:
            data = await self._get("/tools/company-overview", {"symbol": symbol.upper().strip()})
            return {**data, "available": data.get("market_cap") is not None}
        except Exception as exc:
            return {"available": False, "symbol": symbol.upper().strip(), "error": str(exc), "provider": "Alpha Vantage OVERVIEW"}

    async def fx_dashboard(self, quote: str = "INR") -> dict[str, Any]:
        """Return a compact live FX board for the home dashboard.

        The board intentionally uses one common quote currency so users can compare
        USD/EUR/SGD at a glance. Provider failures are isolated per currency and do
        not make the rest of FinDoc unavailable.
        """
        quote = (quote or "INR").upper().strip()
        bases = ("USD", "EUR", "SGD")
        if not settings.mcp_enabled:
            return {
                "quote": quote,
                "pairs": [{"base": base, "quote": quote, "rate": None, "date": None, "provider": None, "available": False, "error": "MCP disabled"} for base in bases],
                "available": False, "provider": "Frankfurter v2", "as_of": None,
            }

        async def one(base: str) -> dict[str, Any]:
            try:
                # The dashboard must remain responsive even when an external gateway is down.
                data = await asyncio.wait_for(self._get("/tools/fx", {"base": base, "quote": quote}), timeout=5.0)
                return {
                    "base": data.get("base") or base,
                    "quote": data.get("quote") or quote,
                    "rate": float(data.get("rate")) if data.get("rate") is not None else None,
                    "date": data.get("date"),
                    "provider": data.get("provider") or "FinDoc Financial MCP",
                    "available": data.get("rate") is not None,
                }
            except Exception as exc:
                return {"base": base, "quote": quote, "rate": None, "date": None, "provider": None, "available": False, "error": str(exc)}

        rows = await asyncio.gather(*(one(base) for base in bases))
        return {
            "quote": quote,
            "pairs": rows,
            "available": any(x.get("available") for x in rows),
            "provider": next((x.get("provider") for x in rows if x.get("provider")), "Frankfurter v2"),
            "as_of": next((x.get("date") for x in rows if x.get("date")), None),
        }


    async def market_ticker(self) -> dict[str, Any]:
        if not settings.mcp_enabled or not settings.news_ticker_enabled:
            return {"available": False, "items": [], "news": []}
        try:
            data = await self._get("/tools/ticker", {})
            return data
        except Exception as exc:
            return {"available": False, "items": [], "news": [], "error": str(exc)}

    async def status(self) -> dict[str, Any]:
        if not settings.mcp_enabled:
            return {"enabled": False, "gateway": False}
        try:
            async with gateway_client(4) as client:
                health = (await client.get("/health")).json()
                # A slow FX provider is not a gateway outage: report them separately.
                try:
                    smoke = (await client.get("/tools/fx", params={"base": "INR", "quote": "EUR"})).json()
                except Exception:
                    smoke = {}
            return {
                "enabled": True, "gateway": health.get("status") == "ok", "fx_live": smoke.get("rate") is not None,
                "macro_available": "get_macro_indicator" in (health.get("tools") or []),
                "market_configured": health.get("market_configured", False),
                "sec_configured": health.get("sec_configured", False),
                "test_pair": "INR/EUR", "test_rate": smoke.get("rate"), "provider": smoke.get("provider"),
            }
        except Exception as exc:
            from app.services.document_reading import _short_reason
            return {"enabled": True, "gateway": False, "fx_live": False, "error": _short_reason(f"{type(exc).__name__}: {exc}"),
                    "mode": "in-process" if in_process() else "separate gateway"}

    async def huggingface_tools(self) -> dict[str, Any]:
        if not settings.hf_token:
            return {"configured": False, "tools": [], "error": "HF_TOKEN is not configured"}
        try:
            from llama_index.tools.mcp import BasicMCPClient, McpToolSpec

            client = BasicMCPClient(command_or_url=settings.hf_mcp_url, headers={"Authorization": f"Bearer {settings.hf_token}"})
            spec = McpToolSpec(client=client)
            tools = await spec.to_tool_list_async()
            return {"configured": True, "endpoint": settings.hf_mcp_url, "tools": [getattr(t.metadata, "name", "unknown") for t in tools]}
        except Exception as exc:
            return {"configured": True, "endpoint": settings.hf_mcp_url, "tools": [], "error": str(exc)}


financial_mcp = FinancialMCPService()
