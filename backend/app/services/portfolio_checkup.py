"""Portfolio check-up (screen 6): "Is my portfolio healthy?"

Input: holdings typed as ₹ amount, quantity (priced live) or %; an Excel/CSV file, including Zerodha, Groww and
Upstox holdings exports as they are downloaded; the template; or the sample. Risk level Low/Medium/High.

Agents (shared registry): Market & Technical (prices, history vs Nifty 50, drawdown), Mutual Fund & ETF (official
NAVs for funds), Fundamental (sector and asset type of each holding), Risk & Stress (volatility, worst fall,
risk vs return), Portfolio & Allocation (mix and health score), Compliance & Policy (single-issuer limit from the
Investment Strategy & Portfolio Allocation Guide p.1: 10% ordinary, 5% for a high-risk portfolio), Critic (weights
add up, every number finite and sourced). Constant-weight history (rebalanced weekly) is an approximation and is
labelled so. A research view: "what to consider", never buy/sell orders.
"""
from __future__ import annotations

import csv
import io
import math
import re
from datetime import date, timedelta
from typing import Any

from app.services.page_jobs import Job

POLICY = {
          "ordinary_pct": 10.0, "high_risk_pct": 5.0}
VOL_FIT = {"low": 16.0, "medium": 22.0, "high": 30.0}       # annual volatility a risk level is usually comfortable with
LAKH = 1e5

SAMPLE = [{"name": "Reliance Industries", "amount": 3 * LAKH}, {"name": "Bajaj Finance", "amount": 2 * LAKH},
          {"name": "Asian Paints", "amount": 1 * LAKH}, {"name": "State Bank of India", "amount": 1 * LAKH},
          {"name": "Nippon India Small Cap Fund", "amount": 1 * LAKH}]
# One-click sample portfolios (MASTER RUN 3, task 3). Names resolve through the NSE catalog / AMFI list.
SAMPLES = {
    "beginner": {"label": "Beginner: 3 large caps", "risk": "low",
                 "holdings": [{"name": "Reliance Industries", "amount": 50000}, {"name": "HDFC Bank", "amount": 50000},
                              {"name": "Tata Consultancy Services", "amount": 50000}]},
    "it-heavy": {"label": "IT-heavy", "risk": "medium",
                 "holdings": [{"name": "Tata Consultancy Services", "amount": 100000}, {"name": "Infosys", "amount": 100000},
                              {"name": "HCL Technologies", "amount": 60000}, {"name": "Wipro", "amount": 40000},
                              {"name": "HDFC Bank", "amount": 50000}]},
    "balanced": {"label": "Balanced: stocks + funds + gold ETF", "risk": "medium",
                 "holdings": [{"name": "HDFC Bank", "amount": 100000}, {"name": "Larsen & Toubro", "amount": 75000},
                              {"name": "ITC", "amount": 75000}, {"name": "Parag Parikh Flexi Cap Fund", "amount": 100000},
                              {"name": "Nippon India ETF Gold BeES", "amount": 50000}]},
}
TEMPLATE = "Holding,Amount (Rs),Quantity,Weight (%)\nReliance Industries,300000,,\nTitan,,20,\nNippon India Small Cap Fund,100000,,\n"

# Broker exports: the column names their holdings downloads use (matched loosely, any order).
_COLS = {
    "name": ("instrument", "stock name", "scrip name", "scrip", "symbol", "trading symbol", "tradingsymbol", "company name",
             "company", "holding", "name", "stock", "scheme name", "scheme", "fund name", "security", "security name"),
    "quantity": ("qty", "qty.", "quantity", "shares", "units", "no. of shares", "holding qty", "available qty", "net qty"),
    "amount": ("cur. val", "cur val", "current value", "closing value", "present value", "market value", "value", "amount",
               "amount (rs)", "amount (inr)", "amount (₹)", "value (inr)", "current value (inr)", "invested value"),
    "pct": ("weight", "weight (%)", "weight %", "allocation", "allocation %", "allocation (%)", "%", "% of portfolio"),
    "price": ("ltp", "closing price", "last price", "current price", "market price", "cmp"),
}


class CheckupInputError(ValueError):
    pass


# -- input -----------------------------------------------------------------------------------------------------
def _num(v: Any) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) if math.isfinite(v) else None
    s = re.sub(r"[₹,\s]|rs\.?|inr", "", str(v).lower())
    lakh = s.endswith(("lakh", "lakhs", "l")) and not s.endswith("al")
    crore = s.endswith(("crore", "crores", "cr"))
    s = re.sub(r"(lakhs?|l|crores?|cr|%)$", "", s)
    try:
        x = float(s)
    except ValueError:
        return None
    return x * LAKH if lakh else x * 1e7 if crore else x


def _norm(h: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9%.()₹ ]+", " ", str(h or "").lower())).strip()


def parse_file(filename: str, raw: bytes) -> dict:
    """Holdings from a CSV/Excel file or a broker export, as typed rows the page can show and edit."""
    from app.services.portfolio_review import PortfolioFileError, _rows_from_bytes
    try:
        rows = _rows_from_bytes(filename, raw)
    except PortfolioFileError as exc:
        raise CheckupInputError(str(exc)) from None
    header, cols = None, {}
    for i, row in enumerate(rows[:20]):
        found = {}
        for j, cell in enumerate(row):
            h = _norm(cell)
            for field, names in _COLS.items():
                if field not in found and (h in names or any(h.startswith(n + " ") for n in names if len(n) > 3)):
                    found[field] = j
        if "name" in found and ({"quantity", "amount", "pct"} & set(found)):
            header, cols = i, found
            break
    if header is None:
        raise CheckupInputError("No holdings table found. The file needs a column for the holding name and one for "
                                "amount, quantity or weight. Download the template to see the layout.")
    out, skipped = [], 0
    for row in rows[header + 1:]:
        cell = lambda f: row[cols[f]] if f in cols and cols[f] < len(row) else None
        name = str(cell("name") or "").strip()
        if not name or name.lower() in ("total", "grand total"):
            continue
        qty, amount, pct, price = _num(cell("quantity")), _num(cell("amount")), _num(cell("pct")), _num(cell("price"))
        if amount is None and qty and price:
            amount = qty * price
        if not any(v for v in (qty, amount, pct)):
            skipped += 1
            continue
        out.append({"name": re.sub(r"-(EQ|BE|BZ)$", "", name, flags=re.I), "quantity": qty, "amount": amount, "pct": pct})
    if not out:
        raise CheckupInputError("The holdings table was found but no row had an amount, quantity or weight.")
    return {"holdings": out[:60], "skipped_rows": skipped,
            "format": "broker export" if "quantity" in cols and ("price" in cols or "amount" in cols) else "holdings table"}


def template_csv() -> str:
    return TEMPLATE


# -- data per holding ------------------------------------------------------------------------------------------
def _weekly_stock(symbol: str) -> dict:
    from app.investment.v2.agents import align_weeks, yahoo_weekly
    return align_weeks(yahoo_weekly(symbol))


def _weekly_fund(code: str) -> dict:
    from app.data.mutual_funds import _history
    try:
        pts, meta = _history(code)
    except Exception:
        return {"available": False, "reason": "NAV history unavailable."}
    pts = sorted(pts)
    by_week: dict[str, float] = {}
    for d, nav in pts:
        friday = (d + timedelta(days=4 - d.weekday())).isoformat()
        by_week[friday] = nav
    series = [{"date": k, "adjusted_close": v} for k, v in sorted(by_week.items()) if v > 0]
    cutoff = (date.today() - timedelta(days=5 * 366)).isoformat()
    series = [p for p in series if p["date"] >= cutoff]
    return {"available": len(series) >= 30, "series": series, "source": "AMFI NAV history (mfapi.in mirror)", "meta": meta}


def _nifty_weekly() -> dict:
    from app.data.instruments import history
    h = history("^NSEI", 1830)
    if not h.get("available"):
        return {"available": False}
    by_week: dict[str, float] = {}
    for p in h["series"]:
        d = date.fromisoformat(p["date"])
        by_week[(d + timedelta(days=4 - d.weekday())).isoformat()] = float(p["close"])
    return {"available": True, "series": [{"date": k, "adjusted_close": v} for k, v in sorted(by_week.items())],
            "source": h.get("source")}


def inr(amount: float) -> str:
    """₹3 lakh, ₹1.25 crore, ₹45,000 (Indian grouping)."""
    a = float(amount)
    if a >= 1e7:
        return f"₹{a / 1e7:,.2f}".rstrip("0").rstrip(".") + " crore"
    if a >= LAKH:
        return f"₹{a / LAKH:,.2f}".rstrip("0").rstrip(".") + " lakh"
    return f"₹{a:,.0f}"


def short_fund_name(name: str) -> str:
    """"Nippon India Small Cap Fund - Direct Plan - Growth Option" -> "Nippon India Small Cap Fund (Direct, Growth)"."""
    parts = [p.strip() for p in re.split(r"\s+-\s+", name) if p.strip()]
    if len(parts) == 1:
        return name
    tags = []
    rest = " ".join(parts[1:]).lower()
    if "direct" in rest:
        tags.append("Direct")
    elif "regular" in rest:
        tags.append("Regular")
    if "growth" in rest:
        tags.append("Growth")
    elif re.search(r"idcw|dividend", rest):
        tags.append("IDCW")
    return parts[0] + (f" ({', '.join(tags)})" if tags else "")


def _resolve(row: dict) -> dict:
    from app.data import nse_catalog as cat
    entry = cat.resolve(row["name"])
    if entry:
        return {**row, "symbol": entry["symbol"], "label": entry["name"], "sector": entry["sector"], "asset_type": entry["asset_type"],
                "kind": "listed"}
    from app.data import mutual_funds as mf
    try:
        matches = mf.search(row["name"], mf.schemes())
    except Exception:
        matches = []
    if matches:
        best = matches[0]
        category = "Equity fund"
        low = best["name"].lower()
        if re.search(r"liquid|overnight|money market", low):
            category = "Cash & liquid"
        elif re.search(r"gold", low):
            category = "Gold"
        elif re.search(r"debt|bond|gilt|duration|credit|corporate", low):
            category = "Debt fund"
        return {**row, "symbol": None, "fund_code": best["code"], "label": short_fund_name(best["name"]), "scheme_name": best["name"], "nav": best.get("nav"),
                "nav_date": best.get("nav_date"), "sector": "Diversified (fund)", "asset_type": category, "kind": "fund"}
    return {**row, "symbol": None, "label": row["name"], "sector": "Unknown", "asset_type": "Unknown", "kind": "unknown"}


# -- maths ---------------------------------------------------------------------------------------------------------
def _returns(series: list[dict]) -> dict[str, float]:
    out = {}
    for prev, cur in zip(series, series[1:]):
        a, b = float(prev["adjusted_close"]), float(cur["adjusted_close"])
        if a > 0 and b > 0:
            out[cur["date"]] = b / a - 1
    return out


def _stats(rets: list[float]) -> dict:
    if len(rets) < 20:
        return {"cagr_pct": None, "vol_pct": None}
    growth = 1.0
    for r in rets:
        growth *= 1 + r
    years = len(rets) / 52
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return {"cagr_pct": round((growth ** (1 / years) - 1) * 100, 2) if growth > 0 else None,
            "vol_pct": round(math.sqrt(var) * math.sqrt(52) * 100, 2)}


def _index_path(rets_by_date: list[tuple[str, float]]) -> list[dict]:
    v, out = 100.0, []
    for d, r in rets_by_date:
        v *= 1 + r
        out.append({"date": d, "value": round(v, 2)})
    return out


def _drawdown(path: list[dict]) -> tuple[list[dict], float | None]:
    peak, worst, out = 0.0, 0.0, []
    for p in path:
        peak = max(peak, p["value"])
        dd = (p["value"] / peak - 1) * 100 if peak else 0.0
        worst = min(worst, dd)
        out.append({"date": p["date"], "value": round(dd, 2)})
    return out, (round(worst, 2) if out else None)


# -- the job ---------------------------------------------------------------------------------------------------------
def build(job: Job, holdings_in: list[dict], risk: str, extra_inr: float | None = None) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from app.data.public_history import live_quote
    risk = (risk or "medium").lower()
    if risk not in VOL_FIT:
        risk = "medium"
    rows = [h for h in holdings_in if str(h.get("name") or "").strip()][:40]
    if not rows:
        job.fail("summary", "Add at least one holding.")
        return

    job.step("fundamental", f"Identifying your {len(rows)} holdings (stock, ETF or mutual fund)…")
    with ThreadPoolExecutor(max_workers=4) as pool:
        resolved = list(pool.map(_resolve, [{"name": str(h["name"]).strip(), "amount": _num(h.get("amount")),
                                             "quantity": _num(h.get("quantity")), "pct": _num(h.get("pct"))} for h in rows]))
    job.check()

    job.step("market", "Fetching live prices…")
    notes = []
    for h in resolved:
        if h.get("amount") is None and h.get("quantity"):
            if h["kind"] == "listed":
                q = live_quote(h["symbol"]) or {}
                price = q.get("price") if q.get("available", True) else None
                if price:
                    h["price"], h["price_as_of"] = float(price), q.get("as_of")
                    h["amount"] = h["quantity"] * float(price)
            elif h["kind"] == "fund" and h.get("nav"):
                h["price"], h["price_as_of"] = float(h["nav"]), h.get("nav_date")
                h["amount"] = h["quantity"] * float(h["nav"])
            if h.get("amount") is None:
                notes.append(f"{h['label']}: no live price, so its quantity could not be valued.")
    job.check()
    total = sum(h["amount"] for h in resolved if h.get("amount"))
    pct_only = all(h.get("amount") is None for h in resolved)
    if pct_only:
        tp = sum(h.get("pct") or 0 for h in resolved)
        for h in resolved:
            h["weight"] = (h.get("pct") or 0) / tp * 100 if tp else 0
    else:
        for h in resolved:
            h["weight"] = (h["amount"] or 0) / total * 100 if total else 0
    holdings = [h for h in resolved if h["weight"] > 0]
    if not holdings:
        job.fail("summary", "None of the holdings could be valued. Add an amount or a weight for each one.")
        return

    by = lambda key: sorted(({"label": k, "pct": round(sum(h["weight"] for h in holdings if h[key] == k), 2)}
                             for k in {h[key] for h in holdings}), key=lambda x: -x["pct"])
    mix = {"by_holding": [{"label": h["label"], "pct": round(h["weight"], 2), "amount": round(h["amount"], 0) if h.get("amount") else None}
                          for h in sorted(holdings, key=lambda h: -h["weight"])],
           "by_sector": by("sector"), "by_asset": by("asset_type"), "total_inr": round(total, 0) if not pct_only else None}
    job.put("mix", mix, agent="market")

    # Policy check (Compliance & Policy): single-issuer limit by risk level.
    from app.services.policy_rules import reference_ref
    policy = {**POLICY, **reference_ref("single_issuer")}
    policy_label = policy["label"] or "Reference policy source unavailable"
    job.step("compliance", f"Checking the {policy['high_risk_pct' if risk == 'high' else 'ordinary_pct']:.0f}% policy limit…")
    limit = policy["high_risk_pct"] if risk == "high" else policy["ordinary_pct"]
    checks = []
    for h in sorted(holdings, key=lambda h: -h["weight"]):
        pooled = h["kind"] == "fund" or h["asset_type"] not in ("Stock",)
        status = "info" if pooled else ("red" if h["weight"] > limit + 1e-9 else "amber" if h["weight"] > limit * 0.8 else "green")
        checks.append({"holding": h["label"], "weight_pct": round(h["weight"], 2), "limit_pct": limit, "status": status,
                       "rule": f"Single issuer at most {limit:g}% ({'high-risk' if risk == 'high' else 'ordinary'} portfolio)",
                       "note": "Pooled fund or ETF: the single-issuer rule applies to the companies inside it, not the fund."
                       if pooled else (f"Over the limit by {h['weight'] - limit:.1f} points." if status == "red" else "")})
    breaches = [c for c in checks if c["status"] == "red"]
    job.put("policy", {"checks": checks, "limit_pct": limit, "breaches": len(breaches),
                       "source": {**policy, "label": policy_label}}, agent="compliance")
    job.check()

    # History (Market & Technical, Mutual Fund & ETF).
    job.step("market", "Fetching 5 years of weekly prices and the Nifty 50…")
    if any(h["kind"] == "fund" for h in holdings):
        job.step("mutual_fund", "Reading official NAV history for your funds…")

    def hist(h):
        if h["kind"] == "listed":
            return _weekly_stock(h["symbol"])
        if h["kind"] == "fund":
            return _weekly_fund(h["fund_code"])
        return {"available": False}
    with ThreadPoolExecutor(max_workers=3) as pool:
        histories = list(pool.map(hist, holdings))
        nifty = pool.submit(_nifty_weekly).result()
    job.check()
    per = {}
    for h, s in zip(holdings, histories):
        if s.get("available"):
            per[h["label"]] = _returns(s["series"])
        else:
            notes.append(f"{h['label']}: no price history, so it is left out of the performance charts.")
    covered = sum(h["weight"] for h in holdings if h["label"] in per)
    nifty_r = _returns(nifty["series"]) if nifty.get("available") else {}

    job.step("risk", "Measuring volatility, worst fall and risk vs return…")
    dates = sorted(set.intersection(*[set(r) for r in per.values()]) & set(nifty_r)) if per and nifty_r else []
    perf, risk_return, contrib, drawdown = {}, [], [], {}
    if len(dates) >= 30:
        w = {h["label"]: h["weight"] / covered for h in holdings if h["label"] in per}
        port = [(d, sum(w[k] * per[k][d] for k in w)) for d in dates]
        bench = [(d, nifty_r[d]) for d in dates]
        for label, weeks in (("1Y", 52), ("3Y", 156), ("5Y", 260)):
            if len(port) >= weeks * 0.9:
                p, b = _index_path(port[-weeks:]), _index_path(bench[-weeks:])
                perf[label] = {"portfolio": p, "nifty": b, "portfolio_end": p[-1]["value"], "nifty_end": b[-1]["value"]}
        dd_path, worst = _drawdown(_index_path(port[-156:]))
        nd_path, nworst = _drawdown(_index_path(bench[-156:]))
        drawdown = {"portfolio": dd_path, "nifty": nd_path, "worst_pct": worst, "nifty_worst_pct": nworst, "window": "3 years"}
        window = dates[-156:]
        for k in w:
            st = _stats([per[k][d] for d in window])
            risk_return.append({"label": k, "kind": "holding", **st})
        risk_return.append({"label": "Your mix", "kind": "portfolio", **_stats([r for _, r in port[-156:]])})
        risk_return.append({"label": "Nifty 50", "kind": "benchmark", **_stats([r for _, r in bench[-156:]])})
        for k in w:
            one = [per[k][d] for d in dates[-52:]]
            g = 1.0
            for r in one:
                g *= 1 + r
            contrib.append({"label": k, "return_1y_pct": round((g - 1) * 100, 2), "contribution_pts": round(w[k] * (g - 1) * 100, 2)})
        contrib.sort(key=lambda c: -c["contribution_pts"])
    else:
        notes.append("Not enough shared weekly history to chart the mix against the Nifty 50.")
    job.put("performance", {"vs_nifty": perf, "drawdown": drawdown, "risk_return": risk_return, "contributors": contrib,
                            "covered_pct": round(covered, 1), "method": "Constant weights, rebalanced weekly; total-return prices "
                            "for stocks/ETFs (adjusted closes) and NAV for funds. An approximation of your real history.",
                            "source": "Yahoo Finance weekly adjusted closes · AMFI NAV · Nifty 50 daily closes"}, agent="risk")
    job.check()

    # Health score (Portfolio & Allocation).
    job.step("portfolio", "Scoring your portfolio's health…")
    mix_vol = next((r["vol_pct"] for r in risk_return if r["kind"] == "portfolio"), None)
    top_sector = mix["by_sector"][0] if mix["by_sector"] else {"label": "", "pct": 0}
    stocks = [h for h in holdings if h["asset_type"] == "Stock"]
    defensive = sum(h["weight"] for h in holdings if h["asset_type"] in ("Gold", "Cash & liquid", "Debt fund"))
    score, reasons = 100.0, []
    def minus(points, why):
        nonlocal score
        score -= points
        reasons.append({"points": -points, "why": why})
    if breaches:
        minus(min(30, 8 * len(breaches)), f"{len(breaches)} holding{'s' if len(breaches) > 1 else ''} above the {limit:g}% single-issuer limit")
    if top_sector["pct"] > 60:
        minus(20, f"{top_sector['label']} is {top_sector['pct']:.0f}% of the portfolio")
    elif top_sector["pct"] > 40:
        minus(10, f"{top_sector['label']} is {top_sector['pct']:.0f}% of the portfolio")
    if len(holdings) < 5:
        minus(10, f"Only {len(holdings)} holdings")
    if mix_vol is not None and mix_vol > VOL_FIT[risk]:
        minus(10, f"Volatility {mix_vol:.1f}% a year is above what a {risk}-risk investor usually holds (~{VOL_FIT[risk]:.0f}%)")
    if drawdown.get("worst_pct") is not None and drawdown.get("nifty_worst_pct") is not None and \
            drawdown["worst_pct"] < drawdown["nifty_worst_pct"] - 10:
        minus(10, f"Worst fall {drawdown['worst_pct']:.1f}% vs Nifty 50 {drawdown['nifty_worst_pct']:.1f}%")
    if risk == "low" and defensive < 10:
        minus(5, "Little gold, cash or debt for a low-risk investor")
    if notes:
        minus(5, "Some holdings have missing prices or history")
    score = max(0.0, round(score))
    p3 = perf.get("3Y")
    tiles = [
        {"label": "Diversification", "value": f"{len(holdings)} holdings · top sector {top_sector['pct']:.0f}%",
         "status": "green" if len(holdings) >= 8 and top_sector["pct"] <= 40 else "amber" if top_sector["pct"] <= 60 else "red"},
        {"label": "Risk fit", "value": f"{mix_vol:.1f}% volatility" if mix_vol is not None else "Not measured",
         "status": "green" if mix_vol is not None and mix_vol <= VOL_FIT[risk] else "amber" if mix_vol is not None else "info"},
        {"label": "Policy check", "value": f"{len(breaches)} over the {limit:g}% limit" if breaches else f"All within {limit:g}%",
         "status": "red" if breaches else "green"},
        {"label": "vs Nifty 50 (3Y)", "value": f"₹100 → ₹{p3['portfolio_end']:.0f} vs ₹{p3['nifty_end']:.0f}" if p3 else "Not enough history",
         "status": ("green" if p3["portfolio_end"] >= p3["nifty_end"] else "amber") if p3 else "info"},
    ]
    sentence = ("Healthy overall" if score >= 80 else "Reasonable, with a few things to look at" if score >= 60 else
                "Needs attention") + (f": {reasons[0]['why'].lower()}." if reasons else ": well spread and within your policy limit.")

    # Risks and gaps, going well, to consider.
    cards = []
    for c in breaches:
        cards.append({"status": "red", "title": f"{c['holding']} is {c['weight_pct']:.1f}% of the portfolio",
                      "text": f"Above the {limit:g}% single-issuer limit ({policy_label})."})
    if top_sector["pct"] > 40:
        cards.append({"status": "red" if top_sector["pct"] > 60 else "amber", "title": f"Concentrated in {top_sector['label']}",
                      "text": f"{top_sector['pct']:.0f}% in one sector: these holdings tend to move together."})
    if mix_vol is not None and mix_vol > VOL_FIT[risk]:
        cards.append({"status": "amber", "title": "More ups and downs than your risk level",
                      "text": f"{mix_vol:.1f}% annual volatility vs about {VOL_FIT[risk]:.0f}% for a {risk}-risk investor."})
    if risk != "high" and defensive < 5:
        cards.append({"status": "amber", "title": "No cushion", "text": "No gold, liquid or debt holding to soften falls."})
    for n in notes:
        cards.append({"status": "info", "title": "Data gap", "text": n})
    if not cards:
        cards.append({"status": "green", "title": "No red flags", "text": "Within the policy limit, spread across sectors, risk in line."})
    good, consider = [], []
    if not breaches:
        good.append(f"Every company is within the {limit:g}% single-issuer limit.")
    if p3 and p3["portfolio_end"] >= p3["nifty_end"]:
        good.append(f"Over 3 years your mix did better than the Nifty 50 (₹100 → ₹{p3['portfolio_end']:.0f} vs ₹{p3['nifty_end']:.0f}).")
    if contrib:
        good.append(f"{contrib[0]['label']} helped most over the last year (+{contrib[0]['contribution_pts']:.1f} points).")
    if top_sector["pct"] <= 40 and len(holdings) >= 5:
        good.append("No single sector dominates.")
    for c in breaches:
        consider.append(f"Whether {c['holding']} at {c['weight_pct']:.1f}% fits a {limit:g}% limit: trimming it to the limit "
                        f"would spread the risk.")
    if top_sector["pct"] > 40:
        consider.append(f"Adding holdings outside {top_sector['label']} to reduce sector concentration.")
    if contrib and contrib[-1]["contribution_pts"] < 0:
        consider.append(f"Why {contrib[-1]['label']} fell {abs(contrib[-1]['return_1y_pct']):.1f}% in a year: is the reason for owning it unchanged?")
    if risk == "low" and defensive < 10:
        consider.append("A gold or liquid-fund portion, which often falls less when shares fall.")
    if not consider:
        consider.append("Reviewing the mix once a year, or after a big market move.")

    # Critic.
    job.step("critic", "Critic is checking the numbers…")
    total_w = sum(h["weight"] for h in holdings)
    issues = []
    if abs(total_w - 100) > 0.5:
        issues.append(f"Weights add up to {total_w:.1f}%, not 100%.")
    for r in risk_return:
        for k in ("cagr_pct", "vol_pct"):
            if r.get(k) is not None and not math.isfinite(r[k]):
                r[k] = None
                issues.append(f"{r['label']} {k}: not a finite number, removed.")
    checked = len(holdings) * 2 + len(risk_return) * 2 + len(contrib) + len(checks)
    job.put("summary", {"score": score, "sentence": sentence, "tiles": tiles, "deductions": reasons, "risk": risk,
                        "holdings": [{k: h.get(k) for k in ("name", "label", "symbol", "sector", "asset_type", "kind", "weight",
                                                            "amount", "quantity", "price", "price_as_of")} for h in holdings]},
            agent="portfolio")
    job.put("cards", cards)
    job.put("going_well", good)
    job.put("to_consider", consider)
    job.put("critic", {"checked": checked, "issues": issues, "passed": not issues,
                       "note": f"Critic checked {checked} numbers; weights add up to {total_w:.1f}%."}, agent="critic")
    # Weights, not per-holding rupees: the Board's intent step must not read one holding's amount as the sum to invest.
    plan = ", ".join(f"{h['label']} {h['weight']:.1f}%" for h in sorted(holdings, key=lambda h: -h["weight"]))
    worth = f" worth {inr(total)}" if not pct_only and total else ""
    in_all = f", {inr(total + extra_inr)} in all" if extra_inr and not pct_only and total else ""
    job.put("board_request", {"text": f"Rebalance my {risk}-risk portfolio{worth} ({plan})."
                              + (f" I want to add {inr(extra_inr)} more{in_all}." if extra_inr else ""),
                              "total_inr": None if pct_only else round(total, 0),
                              "holdings": [{"label": h["label"], "symbol": h.get("symbol"), "weight": round(h["weight"], 2),
                                            "amount": h.get("amount")} for h in holdings],
                              "extra_inr": extra_inr, "risk": risk})
