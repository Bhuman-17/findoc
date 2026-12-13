"""Fast structured fundamentals for Board v2 (P4.5): revenue, profit, cash flow, debt, equity, EPS, P/E
and market cap, each with its as-of date and source.

Source: Yahoo Finance fundamentals timeseries (annual figures from company filings, trailing P/E and market
cap). One JSON request per company (~0.3 s), no cookie, no PDF parsing, small memory. Annual-report PDFs
are read only when a report is uploaded/linked or a deep dive is asked for (512 MB safety).
Cached 6 h per symbol in process. Never invented: a missing series is reported as missing.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any

URL = "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{ticker}"
SOURCE = "Yahoo Finance fundamentals (from company filings)"
TYPES = ("annualTotalRevenue", "annualNetIncome", "annualOperatingIncome", "annualOperatingCashFlow",
         "annualTotalDebt", "annualStockholdersEquity", "annualDilutedEPS", "trailingPeRatio", "trailingMarketCap")
TTL = 6 * 3600
_CACHE: dict[str, tuple[float, dict]] = {}
_LOCK = threading.Lock()
_LAST_STATUS: dict[str, int] = {}


def _get(ticker: str) -> dict | None:
    from app.data.public_history import _http_json
    now = int(time.time())
    status, data = _http_json(URL.format(ticker=ticker), {"type": ",".join(TYPES), "period1": now - 7 * 365 * 86400, "period2": now})
    _LAST_STATUS[ticker.split(".")[0]] = status
    return data if status == 200 and isinstance(data, dict) else None


def _series(data: dict) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, list[tuple[str, float]]] = {}
    for res in ((data.get("timeseries") or {}).get("result") or []):
        kind = ((res.get("meta") or {}).get("type") or [None])[0]
        rows = []
        for v in res.get(kind) or []:
            raw = ((v or {}).get("reportedValue") or {}).get("raw")
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw) and v.get("asOfDate"):
                rows.append((v["asOfDate"], float(raw)))
        if kind and rows:
            out[kind] = sorted(rows)
    return out


def _pct(a: float | None, b: float | None) -> float | None:
    return (b - a) / abs(a) * 100 if a not in (None, 0) and b is not None else None


def company(symbol: str) -> dict[str, Any]:
    """Latest annual figures and derived ratios for one NSE symbol, or available=False with a reason."""
    sym = str(symbol or "").upper().replace(".NS", "").replace(".BO", "").replace(".BSE", "")
    with _LOCK:
        hit = _CACHE.get(sym)
    if hit and time.monotonic() - hit[0] < TTL:
        return dict(hit[1])
    data = None
    for ticker in (sym + ".NS", sym + ".BO"):
        data = _get(ticker)
        if data and _series(data):
            break
        data = None
    if not data:
        code = _LAST_STATUS.get(sym)
        return {"symbol": sym, "available": False, "reason": "Structured company figures were not available from the public source"
                + (f" (HTTP {code})." if code else " (no response).")}
    s = _series(data)
    last = {k: v[-1] for k, v in s.items()}
    val = lambda k: last[k][1] if k in last else None
    rev = s.get("annualTotalRevenue", [])
    growth_1y = _pct(rev[-2][1], rev[-1][1]) if len(rev) >= 2 else None
    years = len(rev) - 1
    cagr = ((rev[-1][1] / rev[0][1]) ** (1 / years) - 1) * 100 if years >= 2 and rev[0][1] > 0 and rev[-1][1] > 0 else None
    revenue, net, op, debt, equity = (val("annualTotalRevenue"), val("annualNetIncome"), val("annualOperatingIncome"),
                                      val("annualTotalDebt"), val("annualStockholdersEquity"))
    metrics = {
        "revenue": revenue, "net_income": net, "operating_income": op, "operating_cash_flow": val("annualOperatingCashFlow"),
        "total_debt": debt, "equity": equity, "eps": val("annualDilutedEPS"),
        "pe": val("trailingPeRatio"), "market_cap": val("trailingMarketCap"),
        "revenue_growth_pct": growth_1y, "revenue_cagr_pct": cagr, "revenue_cagr_years": years if cagr is not None else None,
        "net_margin_pct": net / revenue * 100 if revenue and net is not None else None,
        "operating_margin_pct": op / revenue * 100 if revenue and op is not None else None,
        "debt_to_equity": debt / equity if equity and debt is not None and equity > 0 else None,
        "roe_pct": net / equity * 100 if equity and net is not None and equity > 0 else None,
    }
    as_of = {"annual": last["annualTotalRevenue"][0] if "annualTotalRevenue" in last else None,
             "pe": last["trailingPeRatio"][0] if "trailingPeRatio" in last else None,
             "market_cap": last["trailingMarketCap"][0] if "trailingMarketCap" in last else None}
    out = {"symbol": sym, "available": any(v is not None for v in metrics.values()), "metrics": metrics, "as_of": as_of,
           "currency": "INR", "source": SOURCE, "url": f"https://finance.yahoo.com/quote/{sym}.NS/financials/",
           "revenue_history": [{"date": d, "value": v} for d, v in rev],
           "operating_margin_history": [{"date": d, "value": round(o / r * 100, 2)} for d, r in rev
                                        for d2, o in s.get("annualOperatingIncome", []) if d2 == d and r],
           "net_income_history": [{"date": d, "value": v} for d, v in s.get("annualNetIncome", [])],
           "formulas": {"net_margin_pct": "net income / revenue x 100", "operating_margin_pct": "operating income / revenue x 100",
                        "debt_to_equity": "total debt / shareholders' equity", "roe_pct": "net income / shareholders' equity x 100",
                        "revenue_cagr_pct": "(latest revenue / first revenue) ^ (1 / years) - 1"},
           "limitations": ["Annual consolidated figures as reported to the exchange; trailing P/E and market cap are dated provider values."]}
    with _LOCK:
        _CACHE[sym] = (time.monotonic(), out)
    return dict(out)
