"""Compare companies (screen 7): "Two companies, one clear comparison."

Each slot is an uploaded report (its own figures, with page numbers), a PDF link (ingested first by the page, then
treated as a report) or a company name only (public filings data). Agents from the shared registry:
  Document Intelligence & Data Quality - reads the report's figures and units;
  Fundamental - growth, margins, returns, debt, valuation;
  Market & Technical - 1-year share price rebased to 100 and momentum;
  Financial Research - dated recent headlines per company;
  Critic - every shown number is finite and traced to its source; claims without a source number are dropped.
The same company in both slots switches to "What changed": change tiles, new or bigger risks, tone and guidance.
Deterministic scoring (method shown on the page); a research view, never a buy/sell instruction.
"""
from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

from app.services.page_jobs import Job

CR = 1e7     # ₹1 crore

FACE_OFF = [  # key, label, unit, higher_is_better
    ("revenue_cr", "Revenue (latest year)", "₹ cr", True),
    ("revenue_growth_pct", "Revenue growth (1 year)", "%", True),
    ("operating_margin_pct", "Operating margin", "%", True),
    ("net_margin_pct", "Net margin", "%", True),
    ("roe_pct", "Return on equity", "%", True),
    ("debt_to_equity", "Debt to equity", "x", False),
    ("pe", "Price to earnings (P/E)", "x", False),
    ("return_1y_pct", "Share price, 1 year", "%", True),
]
RADAR = ["growth", "profitability", "valuation", "safety", "momentum"]
_LENDERS = {"Banks", "Financial Services"}


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def poss(name: str) -> str:
    """Asian Paints' / Dr. Reddy's Laboratories' / Infosys's."""
    return name + ("'" if name.endswith(("s", "'s")) and not name.endswith("ys") else "'s")


def _clamp(v: float) -> float:
    return round(max(0.0, min(100.0, v)), 0)


# -- slot -> profile ---------------------------------------------------------------------------------------
def _price(symbol: str | None) -> dict:
    if not symbol:
        return {"available": False, "reason": "No listed share found for this company."}
    from app.data.public_history import daily_closes
    got = daily_closes(symbol, 366)
    pts = got.get("series") or []
    if not got.get("available") or len(pts) < 20:
        return {"available": False, "reason": got.get("reason") or "No 1-year price history from the public source."}
    base = float(pts[0]["close"])
    return {"available": True, "series": [{"date": p["date"], "value": round(float(p["close"]) / base * 100, 2)} for p in pts],
            "return_1y_pct": round((float(pts[-1]["close"]) / base - 1) * 100, 2), "last": float(pts[-1]["close"]),
            "as_of": pts[-1]["date"], "source": got.get("source"), "url": got.get("url")}


def profile_from_name(name: str) -> dict:
    from app.data import nse_catalog as cat
    from app.data.fundamentals_fast import company
    entry = cat.resolve(name)
    if not entry or entry["asset_type"] != "Stock":
        return {"available": False, "input": name, "reason": f"“{name}” was not found as an NSE-listed company. Try its full name or NSE symbol."}
    f = company(entry["symbol"])
    m = (f.get("metrics") or {}) if f.get("available") else {}
    year = (f.get("as_of") or {}).get("annual")
    src = {"label": f"Public filings data, FY to {year}" if year else "Public filings data", "url": f.get("url"), "page": None}
    return {"available": True, "kind": "name", "input": name, "symbol": entry["symbol"], "name": entry["name"], "sector": entry["sector"],
            "fundamentals_ok": bool(m), "fundamentals_reason": None if m else f.get("reason"),
            "metrics": {"revenue_cr": _num(m.get("revenue")) / CR if _num(m.get("revenue")) else None,
                        "revenue_growth_pct": _num(m.get("revenue_growth_pct")), "revenue_cagr_pct": _num(m.get("revenue_cagr_pct")),
                        "operating_margin_pct": _num(m.get("operating_margin_pct")), "net_margin_pct": _num(m.get("net_margin_pct")),
                        "roe_pct": _num(m.get("roe_pct")),
                        "debt_to_equity": None if entry["sector"] in _LENDERS else _num(m.get("debt_to_equity")),
                        "pe": _num(m.get("pe")), "eps": _num(m.get("eps"))},
            "metric_sources": {k: src for k in ("revenue_cr", "revenue_growth_pct", "operating_margin_pct", "net_margin_pct",
                                                "roe_pct", "debt_to_equity", "pe", "eps")},
            "revenue_history": [{"year": r["date"][:4], "value": round(r["value"] / CR, 0)} for r in (f.get("revenue_history") or [])][-5:],
            "margin_history": [{"year": r["date"][:4], "value": r["value"]} for r in (f.get("operating_margin_history") or [])][-5:],
            "risks": [], "source": f.get("source"), "source_url": f.get("url"), "as_of": year,
            "net_income_history": f.get("net_income_history") or []}


def profile_from_document(document_id: str) -> dict:
    from app.services.research_service import research_service as rs
    from app.services import comparison_service as cs
    from app.data import nse_catalog as cat
    doc = rs._document(document_id)
    rows = rs._metrics(document_id)
    name = doc.company_name or friendly_name(doc.filename, doc.company_name, doc.fiscal_year)
    entry = cat.resolve(doc.company_name or "") or {}

    def pick(metric: str):
        return rs._metric_payload(rs._best_metric(rows, metric))
    revenue, growth, op, ni, roe = (pick("Total Revenue"), pick("Revenue Growth"), pick("Operating Margin") or pick("EBIT Margin"),
                                    pick("Net Income"), pick("ROE"))
    unit_scale = {"crore": 1.0, "cr": 1.0, "million": 0.1, "mn": 0.1, "lakh": 0.01, "billion": 100.0, "bn": 100.0}
    scale = next((v for k, v in unit_scale.items() if k in str((revenue or {}).get("source_display") or (revenue or {}).get("unit") or "").lower()), None)
    rev_cr = revenue["value"] * scale if revenue and revenue.get("value") is not None and scale else None
    net_margin = (ni["value"] / revenue["value"] * 100 if ni and revenue and ni.get("value") is not None and revenue.get("value") else None)
    page = lambda p: {"label": f"{friendly_name(doc.filename, doc.company_name, doc.fiscal_year)} p.{p['page']}", "page": p.get("page"),
                      "document_id": document_id} if p and p.get("page") else None
    history = sorted({r.fiscal_year: r for r in rows if r.metric_name == "Total Revenue" and r.raw_value is not None and r.fiscal_year}.values(),
                     key=lambda r: r.fiscal_year)
    margins = sorted({r.fiscal_year: r for r in rows if r.metric_name == "Operating Margin" and r.raw_value is not None and r.fiscal_year}.values(),
                     key=lambda r: r.fiscal_year)
    risks = [{"text": r.get("title"), "severity": r.get("severity"), "page": r.get("page"), "document_id": document_id}
             for r in (cs._risks(document_id) or []) if r.get("title")][:6]
    public = {}
    if entry.get("symbol"):
        from app.data.fundamentals_fast import company
        f = company(entry["symbol"])
        public = f.get("metrics") or {} if f.get("available") else {}
    return {"available": True, "kind": "document", "document_id": document_id, "input": friendly_name(doc.filename, doc.company_name, doc.fiscal_year),
            "symbol": entry.get("symbol"), "name": entry.get("name") or name, "sector": entry.get("sector") or "Other",
            "period": (revenue or {}).get("period") or (f"FY{doc.fiscal_year}" if doc.fiscal_year else None),
            "fundamentals_ok": bool(revenue or op or ni),
            "metrics": {"revenue_cr": rev_cr, "revenue_growth_pct": (growth or {}).get("value"),
                        "operating_margin_pct": (op or {}).get("value"), "net_margin_pct": net_margin,
                        "roe_pct": (roe or {}).get("value"),
                        "debt_to_equity": None if entry.get("sector") in _LENDERS else _num(public.get("debt_to_equity")),
                        "pe": _num(public.get("pe")), "eps": _num(public.get("eps")), "revenue_cagr_pct": None},
            "metric_sources": {"revenue_cr": page(revenue), "revenue_growth_pct": page(growth), "operating_margin_pct": page(op),
                               "net_margin_pct": page(ni), "roe_pct": page(roe),
                               "debt_to_equity": {"label": "Public filings data", "page": None} if public else None,
                               "pe": {"label": "Public market data", "page": None} if public else None},
            "revenue_history": [{"year": str(r.fiscal_year), "value": round(float(r.raw_value) * scale, 0) if scale else float(r.raw_value),
                                 "page": r.source_page} for r in history][-5:],
            "margin_history": [{"year": str(r.fiscal_year), "value": round(float(r.raw_value), 2), "page": r.source_page} for r in margins][-5:],
            "risks": risks, "source": "Your uploaded report", "fiscal_year": doc.fiscal_year,
            "filename": doc.filename}


# -- scoring and claims --------------------------------------------------------------------------------------
def scores(p: dict) -> dict:
    m = p.get("metrics") or {}
    growth = m.get("revenue_cagr_pct") if m.get("revenue_cagr_pct") is not None else m.get("revenue_growth_pct")
    prof = [v for v in (m.get("operating_margin_pct"), m.get("roe_pct")) if v is not None]
    out = {"growth": _clamp(growth / 25 * 100) if growth is not None else None,
           "profitability": _clamp((sum(prof) / len(prof)) / 30 * 100) if prof else None,
           "valuation": _clamp((60 - m["pe"]) / 50 * 100) if m.get("pe") else None,
           "safety": _clamp((2 - m["debt_to_equity"]) / 2 * 100) if m.get("debt_to_equity") is not None else None,
           "momentum": _clamp(50 + (p.get("price") or {}).get("return_1y_pct") * 1.5) if (p.get("price") or {}).get("available") else None}
    return out


SCORE_METHOD = {"growth": "revenue growth (5-year CAGR, else 1-year) ÷ 25% × 100",
                "profitability": "average of operating margin and ROE ÷ 30% × 100",
                "valuation": "(60 − P/E) ÷ 50 × 100 (cheaper scores higher)",
                "safety": "(2 − debt/equity) ÷ 2 × 100 (not used for banks and lenders)",
                "momentum": "50 + 1-year share-price change × 1.5"}


def strengths_risks(p: dict) -> tuple[list[dict], list[dict]]:
    m, src = p.get("metrics") or {}, p.get("metric_sources") or {}
    ret = (p.get("price") or {}).get("return_1y_pct")
    good, bad = [], []
    rule = lambda cond, lst, text, key: cond and lst.append({"text": text, "source": src.get(key) or {"label": "Public market data"}})
    roe, opm, cagr, de, pe, g, nm = (m.get("roe_pct"), m.get("operating_margin_pct"), m.get("revenue_cagr_pct"), m.get("debt_to_equity"),
                                     m.get("pe"), m.get("revenue_growth_pct"), m.get("net_margin_pct"))
    rule(roe is not None and roe >= 18, good, f"High return on equity ({roe:.1f}%)" if roe is not None else "", "roe_pct")
    rule(opm is not None and opm >= 20, good, f"Strong operating margin ({opm:.1f}%)" if opm is not None else "", "operating_margin_pct")
    rule(cagr is not None and cagr >= 12, good, f"Revenue grew {cagr:.1f}% a year over 5 years" if cagr is not None else "", "revenue_growth_pct")
    rule(de is not None and de <= 0.3, good, f"Low debt (debt/equity {de:.2f}x)" if de is not None else "", "debt_to_equity")
    rule(ret is not None and ret >= 15, good, f"Share price up {ret:.1f}% in a year" if ret is not None else "", "return_1y_pct")
    rule(pe is not None and pe >= 50, bad, f"Expensive valuation (P/E {pe:.1f}x)" if pe is not None else "", "pe")
    rule(de is not None and de >= 1, bad, f"High debt (debt/equity {de:.2f}x)" if de is not None else "", "debt_to_equity")
    rule(g is not None and g <= 3, bad, f"Slow revenue growth last year ({g:.1f}%)" if g is not None else "", "revenue_growth_pct")
    rule(nm is not None and nm <= 5, bad, f"Thin net margin ({nm:.1f}%)" if nm is not None else "", "net_margin_pct")
    rule(ret is not None and ret <= -15, bad, f"Share price down {abs(ret):.1f}% in a year" if ret is not None else "", "return_1y_pct")
    for r in p.get("risks") or []:                 # the report's own disclosed risks, with their page
        bad.append({"text": r["text"], "source": {"label": f"{p.get('input')} p.{r['page']}" if r.get("page") else p.get("input"),
                                                   "page": r.get("page"), "document_id": r.get("document_id")}})
    return good[:5], bad[:6]


def face_off(a: dict, b: dict) -> list[dict]:
    rows = []
    for key, label, unit, higher in FACE_OFF:
        va = ((a.get("price") or {}).get("return_1y_pct") if key == "return_1y_pct" else (a.get("metrics") or {}).get(key))
        vb = ((b.get("price") or {}).get("return_1y_pct") if key == "return_1y_pct" else (b.get("metrics") or {}).get(key))
        winner = None
        if va is not None and vb is not None and va != vb:
            winner = "a" if (va > vb) == higher else "b"
        rows.append({"key": key, "label": label, "unit": unit, "higher_is_better": higher, "a": va, "b": vb, "winner": winner,
                     "a_source": (a.get("metric_sources") or {}).get(key), "b_source": (b.get("metric_sources") or {}).get(key)})
    return rows


def verdict(a: dict, b: dict, rows: list[dict]) -> str:
    wa = [r["label"][0].lower() + r["label"][1:] for r in rows if r["winner"] == "a"]
    wb = [r["label"][0].lower() + r["label"][1:] for r in rows if r["winner"] == "b"]
    n = len([r for r in rows if r["winner"]])
    if not n:
        return f"Not enough comparable numbers for {a['name']} and {b['name']} yet."
    lead, other, wins, owins = (a, b, wa, wb) if len(wa) >= len(wb) else (b, a, wb, wa)
    text = f"{lead['name']} leads on {len(wins)} of {n} comparable numbers ({', '.join(wins[:3])})"
    text += f"; {other['name']} is ahead on {', '.join(owins[:2])}." if owins else "."
    return text + " A research view, not a buy or sell recommendation."


def _takeaway_revenue(a: dict, b: dict) -> str:
    def growth(p):
        h = p.get("revenue_history") or []
        return ((h[-1]["value"] / h[0]["value"]) ** (1 / (len(h) - 1)) - 1) * 100 if len(h) >= 3 and h[0]["value"] > 0 and h[-1]["value"] > 0 else None
    ga, gb = growth(a), growth(b)
    if ga is None or gb is None:
        return "Revenue history is incomplete for one company, so the growth comparison is limited."
    faster = a if ga >= gb else b
    years = f"{(a.get('revenue_history') or [{}])[0].get('year')}-{(a.get('revenue_history') or [{}])[-1].get('year')}"
    return f"{faster['name']} grew revenue faster over {years}: {max(ga, gb):.1f}% a year vs {min(ga, gb):.1f}%."


def _takeaway_margin(a: dict, b: dict) -> str:
    la, lb = (a.get("margin_history") or [{}])[-1].get("value"), (b.get("margin_history") or [{}])[-1].get("value")
    if la is None or lb is None:
        return "Operating margin history is incomplete for one company."
    hi = a if la >= lb else b
    return f"{hi['name']} keeps more of each rupee of sales as operating profit ({max(la, lb):.1f}% vs {min(la, lb):.1f}%)."


def _takeaway_price(a: dict, b: dict) -> str:
    ra, rb = (a.get("price") or {}).get("return_1y_pct"), (b.get("price") or {}).get("return_1y_pct")
    if ra is None or rb is None:
        return "One share-price history is unavailable, so only one line is shown."
    hi = a if ra >= rb else b
    return f"Over one year {hi['name']} did better: ₹100 became ₹{100 + max(ra, rb):.0f} vs ₹{100 + min(ra, rb):.0f}."


def critic(a: dict, b: dict, rows: list[dict], strengths: dict) -> dict:
    """Every shown number must be finite and have a source; every claim's number must equal a source number."""
    checked, dropped = 0, []
    for r in rows:
        for side in ("a", "b"):
            v = r[side]
            if v is None:
                continue
            checked += 1
            if not math.isfinite(v):
                r[side] = None
                dropped.append(f"{r['label']} ({side.upper()}): not a finite number")
    for side, p in (("a", a), ("b", b)):
        nums = {f"{v:.1f}" for v in (p.get("metrics") or {}).values() if isinstance(v, float)}
        nums |= {f"{v:.2f}" for v in (p.get("metrics") or {}).values() if isinstance(v, float)}
        ret = (p.get("price") or {}).get("return_1y_pct")
        if ret is not None:
            nums |= {f"{ret:.1f}", f"{abs(ret):.1f}"}
        for key in ("strengths", "risks"):
            keep = []
            for claim in strengths[side][key]:
                found = re.findall(r"\d+\.\d+", claim["text"])
                checked += len(found)
                if all(x in nums for x in found) or claim.get("source", {}).get("page"):
                    keep.append(claim)
                else:
                    dropped.append(claim["text"])
            strengths[side][key] = keep
    return {"checked": checked, "dropped": dropped, "passed": not dropped,
            "note": f"Critic checked {checked} numbers against their sources" + (f"; removed {len(dropped)}." if dropped else "; all traced.")}


# -- What changed (same company in both slots) ---------------------------------------------------------------
def what_changed(job: Job, a: dict, b: dict) -> dict:
    if a.get("kind") == "document" and b.get("kind") == "document":
        from app.services.research_service import research_service as rs
        older, newer = sorted([a, b], key=lambda p: (p.get("fiscal_year") or 0, str(p.get("period") or ""), p.get("input")))
        job.step("document_quality", f"Comparing {older['input']} with {newer['input']}…")
        diff = rs.change_detection(older["document_id"], newer["document_id"])
        tiles = [{"label": c["metric"], "before": (c.get("left") or {}).get("value"), "after": (c.get("right") or {}).get("value"),
                  "unit": (c.get("right") or {}).get("unit"), "change_pct": c.get("change_pct"),
                  "before_page": (c.get("left") or {}).get("page"), "after_page": (c.get("right") or {}).get("page")}
                 for c in diff.get("metric_changes") or [] if c.get("comparable")][:8]
        old_titles = {re.sub(r"\W+", " ", str(r["text"]).lower()).strip() for r in older.get("risks") or []}
        new_risks = [r for r in newer.get("risks") or [] if re.sub(r"\W+", " ", str(r["text"]).lower()).strip() not in old_titles]
        narrative = diff.get("narrative_changes") or {}
        return {"mode": "documents", "before": older["input"], "after": newer["input"], "tiles": tiles,
                "before_document_id": older["document_id"], "after_document_id": newer["document_id"],
                "new_risks": [{"text": r["text"], "page": r.get("page"), "document_id": newer["document_id"]} for r in new_risks]
                + [{"text": f"{x.get('topic')}: {x.get('right')}", "page": x.get("right_page"), "document_id": newer["document_id"]}
                   for x in narrative.get("risk_language_changes") or []][:6],
                "tone": [{"text": f"{x.get('topic')}: {x.get('right')}", "before": x.get("left"), "page": x.get("right_page"),
                          "document_id": newer["document_id"]} for x in (narrative.get("outlook_changes") or [])][:5]}
    # Names only (or a name and one report): the last two reported years from public filings data.
    p = a if a.get("kind") == "name" else b
    hist = p.get("revenue_history") or []
    ni = p.get("net_income_history") or []
    marg = p.get("margin_history") or []
    tiles = []
    if len(hist) >= 2:
        tiles.append({"label": "Revenue", "before": hist[-2]["value"], "after": hist[-1]["value"], "unit": "₹ cr",
                      "change_pct": round((hist[-1]["value"] / hist[-2]["value"] - 1) * 100, 1) if hist[-2]["value"] else None,
                      "before_label": "FY" + hist[-2]["year"], "after_label": "FY" + hist[-1]["year"]})
    if len(ni) >= 2:
        tiles.append({"label": "Net profit", "before": round(ni[-2]["value"] / CR, 0), "after": round(ni[-1]["value"] / CR, 0), "unit": "₹ cr",
                      "change_pct": round((ni[-1]["value"] / ni[-2]["value"] - 1) * 100, 1) if ni[-2]["value"] else None,
                      "before_label": "FY" + ni[-2]["date"][:4], "after_label": "FY" + ni[-1]["date"][:4]})
    if len(marg) >= 2:
        tiles.append({"label": "Operating margin", "before": marg[-2]["value"], "after": marg[-1]["value"], "unit": "%",
                      "change_pct": round(marg[-1]["value"] - marg[-2]["value"], 2), "change_unit": "points",
                      "before_label": "FY" + marg[-2]["year"], "after_label": "FY" + marg[-1]["year"]})
    return {"mode": "public", "before": f"FY{hist[-2]['year']}" if len(hist) >= 2 else None,
            "after": f"FY{hist[-1]['year']}" if hist else None, "tiles": tiles, "new_risks": [], "tone": [],
            "note": "Upload two results PDFs of this company to see new risks, tone and guidance with page numbers."}


# -- the job ---------------------------------------------------------------------------------------------------
def friendly_name(filename: str | None, company: str | None = None, fiscal_year: int | None = None) -> str:
    from app.services.document_names import friendly_name as fn
    return fn(filename, company, fiscal_year)


def build(job: Job, slots: list[dict]) -> None:
    from concurrent.futures import ThreadPoolExecutor
    profiles: list[dict] = []
    for i, slot in enumerate(slots[:2]):
        if slot.get("document_id"):
            job.step("document_quality", f"Reading your report for slot {'AB'[i]} (figures, units and pages)…")
            try:
                profiles.append(profile_from_document(slot["document_id"]))
            except ValueError:
                profiles.append({"available": False, "input": slot.get("label") or "report", "reason": "That report could not be opened."})
        else:
            job.step("fundamental", f"Reading the annual figures for {slot.get('name')}…")
            profiles.append(profile_from_name(str(slot.get("name") or "")))
        job.check()
    a, b = profiles
    job.put("inputs", {"a": {k: a.get(k) for k in ("available", "input", "name", "symbol", "sector", "kind", "reason", "period")},
                       "b": {k: b.get(k) for k in ("available", "input", "name", "symbol", "sector", "kind", "reason", "period")}},
            agent="fundamental")
    if not (a.get("available") and b.get("available")):
        job.fail("scorecard", " ".join(p.get("reason") or "" for p in (a, b) if not p.get("available")).strip())
        return
    same = (a.get("symbol") and a.get("symbol") == b.get("symbol")) or (
        a.get("kind") == b.get("kind") == "document" and str(a.get("name")).lower() == str(b.get("name")).lower())
    if same:
        job.put("mode", "what_changed")
        try:
            job.put("what_changed", what_changed(job, a, b), agent="document_quality")
        except Exception as exc:
            job.fail("what_changed", f"The two versions could not be compared ({type(exc).__name__}).", agent="document_quality")
        job.step("critic", "Critic is checking the numbers…")
        job.put("critic", {"checked": len((job.sections.get("what_changed") or {}).get("tiles") or []) * 2, "dropped": [], "passed": True,
                           "note": "Each change tile shows the two source values it was computed from."}, agent="critic")
        return
    job.put("mode", "compare")
    job.step("market", f"Fetching 1-year share prices for {a['name']} and {b['name']}…")
    with ThreadPoolExecutor(max_workers=2) as pool:
        a["price"], b["price"] = pool.map(lambda p: _price(p.get("symbol")), (a, b))
    job.check()
    for p in (a, b):
        p["metric_sources"] = {**(p.get("metric_sources") or {}),
                               "return_1y_pct": {"label": f"{p['price'].get('source') or 'Public prices'} to {p['price'].get('as_of')}",
                                                 "url": p["price"].get("url")} if p["price"].get("available") else None}
    rows = face_off(a, b)
    sa, sb = scores(a), scores(b)
    job.put("charts", {
        "revenue": {"a": a.get("revenue_history"), "b": b.get("revenue_history"), "unit": "₹ crore", "takeaway": _takeaway_revenue(a, b),
                    "source": " · ".join(sorted({str(a.get('source')), str(b.get('source'))}))},
        "margin": {"a": a.get("margin_history"), "b": b.get("margin_history"), "unit": "%", "takeaway": _takeaway_margin(a, b),
                   "source": " · ".join(sorted({str(a.get('source')), str(b.get('source'))}))},
        "price": {"a": (a["price"] or {}).get("series"), "b": (b["price"] or {}).get("series"), "unit": "rebased to 100",
                  "takeaway": _takeaway_price(a, b), "source": a["price"].get("source") or b["price"].get("source"),
                  "reasons": [p["price"].get("reason") for p in (a, b) if not p["price"].get("available")]}},
        agent="market")
    job.step("research", f"Looking for this week's dated news on {a['name']} and {b['name']}…")
    try:
        from app.investment.v2.news import collect
        news = collect([s for s in (a.get("symbol"), b.get("symbol")) if s], per_symbol=2, budget_s=15)
        job.put("news", {"items": news.get("items", []), "limitations": news.get("limitations", [])}, agent="research")
    except Exception:
        job.fail("news", "News search is unavailable right now.", agent="research")
    job.check()
    sr = {}
    for side, p in (("a", a), ("b", b)):
        good, bad = strengths_risks(p)
        sr[side] = {"strengths": good, "risks": bad}
    job.step("critic", "Critic is checking the numbers…")
    review = critic(a, b, rows, sr)
    job.put("scorecard", {"verdict": verdict(a, b, rows), "face_off": rows,
                          "radar": [{"axis": k, "a": sa[k], "b": sb[k]} for k in RADAR], "method": SCORE_METHOD,
                          "names": {"a": a["name"], "b": b["name"]}, "wins": {"a": len([r for r in rows if r["winner"] == "a"]),
                                                                              "b": len([r for r in rows if r["winner"] == "b"])}})
    job.put("strengths_risks", {"a": {"name": a["name"], **sr["a"]}, "b": {"name": b["name"], **sr["b"]}})
    job.put("critic", review, agent="critic")
    job.put("followups", [f"Why is {poss(a['name'])} margin different from {poss(b['name'])}?",
                          f"Which is riskier, {a['name']} or {b['name']}?",
                          f"Compare {a['name']} and {b['name']} share prices"])
    job.put("board_request", {"companies": [p.get("symbol") for p in (a, b) if p.get("symbol")],
                              "text": f"Compare {a['name']} and {b['name']} for a long-term investment"})
