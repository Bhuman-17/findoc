"""Board v2 specialist agents (P4). Each returns one finding:

  {agent, status: done|limited|skipped|failed, summary, highlights[], data{}, sources[], limits[],
   elapsed_ms, model_calls}

Numbers come only from tools and governed skills. Deterministic agents (macro, mutual_fund,
document_quality, planning, compliance) make no model call; the analyst agents (market, fundamental,
research, risk, portfolio) write one short note each, whose numbers are checked against their own data.
"""
from __future__ import annotations

import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

import numpy as np

from app.skills import governed

RISK_PROFILE = {"careful": "conservative", "conservative": "conservative", "balanced": "balanced", "all": "balanced",
                "bold": "aggressive", "aggressive": "aggressive"}


@dataclass
class Ctx:
    owner: str
    run_id: str
    request: dict
    symbols: list[str]
    names: dict[str, str]
    sectors: dict[str, str]
    amount: float | None
    months: int
    risk: str
    documents: list[str] = field(default_factory=list)
    funds: list[str] = field(default_factory=list)
    monthly: float | None = None
    emit: Callable[..., None] = lambda *a, **k: None


def finding(agent: str, *, status="done", summary="", highlights=None, data=None, sources=None, limits=None,
            started: float, model_calls: int = 0) -> dict:
    return {"agent": agent, "status": status, "summary": summary, "highlights": list(highlights or [])[:10],
            "data": data or {}, "sources": list(sources or [])[:12], "limits": list(dict.fromkeys(limits or []))[:8],
            "elapsed_ms": round((time.perf_counter() - started) * 1000), "model_calls": model_calls}


# ---------------------------------------------------------------- analyst notes (one small model call) ----

_NOTE_SYSTEM = ("You are one specialist on FinDoc's Investment Board. Write a 2-sentence note for a beginner, in plain words, "
                "from the facts given only. You may use numbers, but copy them exactly from the facts. No advice to buy or sell, "
                "no guarantees, no jargon. Return only the note.")


def _numbers(text: str) -> list[float]:
    out = []
    for m in re.finditer(r"-?\d[\d,]*(?:\.\d+)?", text or ""):
        try:
            out.append(float(m.group(0).replace(",", "")))
        except ValueError:
            pass
    return out


def grounded(text: str, facts: str) -> str:
    """Drop any sentence with a number that is not in the facts (rounding to 1 decimal accepted)."""
    allowed = _numbers(facts)
    keep = []
    for sentence in re.split(r"(?<=[.!?])\s+", (text or "").strip()):
        nums = [n for n in _numbers(sentence) if not (abs(n) <= 3 and float(n).is_integer())]
        if all(any(math.isclose(n, a, rel_tol=0.012, abs_tol=0.051) for a in allowed) for n in nums):
            keep.append(sentence)
    return " ".join(keep).strip()


def analyst_note(agent: str, facts: list[str]) -> tuple[str, int]:
    from app.services.llm_service import llm_service
    text = "\n".join(f"- {f}" for f in facts if f)
    if not text or llm_service.client is None:
        return ("; ".join(facts[:2]) + ".") if facts else "", 0
    try:
        note = llm_service.complete(_NOTE_SYSTEM, f"Specialist: {agent}\nFacts:\n{text}", temperature=0.1, reasoning_effort="minimal")
    except Exception:
        return ("; ".join(facts[:2]) + ".") if facts else "", 0
    return grounded(note, text) or (("; ".join(facts[:2]) + ".") if facts else ""), 1


# ---------------------------------------------------------------- wave 1: gather ---------------------------

def _rebased(series_by_symbol: dict[str, list[dict]], days: int) -> list[dict]:
    """Weekly closes rebased to 100 at the window start, joined on date."""
    if not series_by_symbol:
        return []
    end = max(s[-1]["date"] for s in series_by_symbol.values() if s)
    start = date.fromordinal(date.fromisoformat(end).toordinal() - days).isoformat()
    rows: dict[str, dict] = {}
    for sym, pts in series_by_symbol.items():
        window = [p for p in pts if p["date"] >= start]
        if len(window) < 3:
            continue
        base = float(window[0]["adjusted_close"])
        for p in window:
            rows.setdefault(p["date"], {"date": p["date"]})[sym] = round(float(p["adjusted_close"]) / base * 100, 2)
    return [rows[d] for d in sorted(rows)]


def _max_drawdown(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst * 100


def align_weeks(h: dict) -> dict:
    """Date every weekly close by the Friday of its ISO week. Sources disagree on the label (Yahoo: the last
    session, usually Friday; Twelve Data: the Monday) though they describe the same trading week, so without this
    the companies shared almost no dates and risk/allocation failed ("104 common weekly returns")."""
    if not h.get("available") or not h.get("series"):
        return h
    by_week: dict[str, dict] = {}
    for p in h["series"]:
        d = date.fromisoformat(p["date"][:10])
        friday = date.fromordinal(d.toordinal() - d.weekday() + 4).isoformat()
        by_week[friday] = {**p, "date": friday, "observed_date": p["date"]}
    series = [by_week[k] for k in sorted(by_week)]
    return {**h, "series": series, "as_of": series[-1]["date"], "week_alignment": "ISO week, labelled by its Friday"}


def yahoo_weekly(symbol: str) -> dict:
    """Direct 5-year weekly adjusted closes from Yahoo (NSE, then BSE). Used when the provider chain has no
    mapping for a listing (live 2026-11-13: M&M had none, so risk and the mix were missing)."""
    from app.data.public_history import API_URL, _http_json
    for ticker, venue in ((symbol + ".NS", "NSE"), (symbol + ".BO", "BSE")):
        status, data = _http_json(API_URL + "/" + ticker, {"range": "5y", "interval": "1wk", "includeAdjustedClose": "true"})
        try:
            row = data["chart"]["result"][0]
            if str(row["meta"].get("symbol", "")).upper() != ticker.upper() or row["meta"].get("currency") != "INR":
                continue
            adj = (row["indicators"].get("adjclose") or [{}])[0].get("adjclose") or row["indicators"]["quote"][0]["close"]
            pts = [{"date": date.fromtimestamp(s).isoformat(), "adjusted_close": round(float(c), 4)}
                   for s, c in zip(row["timestamp"], adj) if c is not None and float(c) > 0]
            if len(pts) >= 60:
                return {"available": True, "symbol": symbol, "entity": symbol, "series": pts, "as_of": pts[-1]["date"],
                        "source": f"Yahoo Finance weekly ({venue})", "url": f"https://finance.yahoo.com/quote/{ticker}/history/",
                        "currency": "INR", "exchange": venue, "provider_symbol": ticker, "fetched_at": time.time(),
                        "limitations": ["Weekly adjusted closes from a public chart source."]}
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return {"available": False, "symbol": symbol, "reason": "No weekly price history from NSE or BSE."}


def _weekly(symbol: str, source: str) -> dict:
    from app.data.market_data import weekly_history
    try:
        h = weekly_history(symbol, 5, source)
    except Exception:
        h = {"available": False}
    return h if h.get("available") and len(h.get("series") or []) >= 60 else (yahoo_weekly(symbol) if source != "provider" else h)


def market(ctx: Ctx) -> dict:
    started = time.perf_counter()
    from app.data.public_history import live_quote
    governed.note_reviewed("weekly-technicals", "market")
    with ThreadPoolExecutor(max_workers=min(10, 2 * len(ctx.symbols))) as pool:
        hist_f = {s: pool.submit(_weekly, s, ctx.request.get("market_preferences", {}).get("history_source", "auto")) for s in ctx.symbols}
        quote_f = {s: pool.submit(live_quote, s) for s in ctx.symbols}
        hist = {s: align_weeks(f.result()) for s, f in hist_f.items()}
        quotes = {s: f.result() for s, f in quote_f.items()}
    series = {s: h["series"] for s, h in hist.items() if h.get("available") and h.get("series")}
    kpis, momentum, highlights, limits, sources = [], {}, [], [], []
    for s in ctx.symbols:
        q = quotes.get(s) or {}
        if q.get("available"):
            kpis.append({"label": f"{ctx.names[s]} · last price", "value": f"₹{q['price']:,.2f}", "sub": f"{q['exchange']} · as of {q['as_of'][:16].replace('T', ' ')}",
                         "raw": q["price"], "symbol": s})
            sources.append({"title": f"{ctx.names[s]} price · {q['source']}", "url": q["url"], "as_of": q["as_of"][:10]})
        pts = series.get(s) or []
        if pts:
            closes = [float(p["adjusted_close"]) for p in pts]
            last = closes[-1]
            one_year = [float(p["adjusted_close"]) for p in pts if p["date"] >= date.fromordinal(date.fromisoformat(pts[-1]["date"]).toordinal() - 365).isoformat()]
            r1 = (last / one_year[0] - 1) * 100 if len(one_year) > 2 else None
            r5 = (last / closes[0] - 1) * 100
            momentum[s] = {"return_1y_pct": r1, "return_window_pct": r5, "window_start": pts[0]["date"], "as_of": pts[-1]["date"],
                           "max_drawdown_pct": _max_drawdown(closes)}
            if r1 is not None:
                highlights.append(f"{ctx.names[s]}: {r1:+.1f}% over the last year (weekly closes to {pts[-1]['date']})")
            h = hist[s]
            sources.append({"title": f"{ctx.names[s]} weekly prices · {h.get('source')}", "url": h.get("url"), "as_of": h.get("as_of")})
        else:
            limits.append(f"{ctx.names[s]}: price history was not available ({(hist.get(s) or {}).get('reason') or 'no data'}).")
    snapshot = {"available": all(h.get("available") for h in hist.values()), "histories": [hist[s] for s in ctx.symbols],
                "missing_symbols": [s for s in ctx.symbols if not hist[s].get("available")],
                "limitations": [r for h in hist.values() for r in h.get("limitations", [])]}
    charts = {"price_rebased": {w: _rebased(series, d) for w, d in (("1Y", 366), ("3Y", 1096), ("5Y", 1830))}}
    note, calls = analyst_note("Market & Technical", highlights)
    return finding("market", status="done" if series else "limited", summary=note, highlights=highlights, started=started, model_calls=calls,
                   data={"kpis": kpis, "momentum": momentum, "charts": charts, "_snapshot": snapshot, "quotes": quotes},
                   sources=sources, limits=limits)


def fundamental(ctx: Ctx) -> dict:
    started = time.perf_counter()
    from app.data import fundamentals_fast
    governed.note_reviewed("statement-ratios", "fundamental")
    with ThreadPoolExecutor(max_workers=min(5, len(ctx.symbols))) as pool:
        got = dict(zip(ctx.symbols, pool.map(fundamentals_fast.company, ctx.symbols)))
    highlights, limits, sources, table = [], [], [], {}
    for s, f in got.items():
        if not f.get("available"):
            limits.append(f"{ctx.names[s]}: {f.get('reason')}")
            continue
        m = f["metrics"]
        hist = f.get("revenue_history") or []
        if len(hist) >= 3 and hist[0]["value"] > 0 and hist[-1]["value"] > 0:
            years = len(hist) - 1
            cagr = governed.invoke("cagr", agent="fundamental", amount=hist[0]["value"], end_value=hist[-1]["value"], years=years)
            if cagr.get("available"):
                m["revenue_cagr_pct"] = cagr["value"]
        table[s] = {**m, "as_of": f["as_of"], "source": f["source"], "url": f["url"]}
        bits = []
        if m.get("revenue_cagr_pct") is not None:
            bits.append(f"revenue {m['revenue_cagr_pct']:+.1f}% a year over {m.get('revenue_cagr_years') or len(hist) - 1} years")
        if m.get("net_margin_pct") is not None:
            bits.append(f"net margin {m['net_margin_pct']:.1f}%")
        if m.get("pe") is not None:
            bits.append(f"P/E {m['pe']:.1f}")
        if m.get("debt_to_equity") is not None:
            bits.append(f"debt/equity {m['debt_to_equity']:.2f}")
        if bits:
            highlights.append(f"{ctx.names[s]}: " + ", ".join(bits) + f" (FY to {f['as_of'].get('annual')})")
        sources.append({"title": f"{ctx.names[s]} financials · {f['source']}", "url": f["url"], "as_of": f["as_of"].get("annual")})
    note, calls = analyst_note("Fundamental", highlights)
    return finding("fundamental", status="done" if table else "limited", summary=note, highlights=highlights, started=started,
                   model_calls=calls, data={"companies": table}, sources=sources, limits=limits)


def research(ctx: Ctx) -> dict:
    started = time.perf_counter()
    out = governed.invoke("news-intelligence", agent="research", symbols=ctx.symbols)
    items = []
    for it in out.get("items") or []:
        it["company"] = ctx.names.get(it["symbol"], it["symbol"])
        # Keep news that is about the company (live: "Arisinfra..." and "Wipro Consumer..." came back for Wipro/TCS).
        words = [w for w in re.findall(r"[A-Za-z&]{3,}", it["company"]) if w.lower() not in ("ltd", "limited", "the", "and", "india", "industries", "services")][:2]
        text = (it["headline"] + " " + (it.get("excerpt") or "")[:300])
        named = bool(re.search(r"\b" + re.escape(it["symbol"]) + r"\b", text)
                     or any(re.search(r"\b" + re.escape(w) + r"\b", text, re.I) for w in words[:1]))
        sister = bool(re.search(r"\b" + re.escape(words[0]) + r" consumer\b", it["headline"], re.I)) if words else False
        if named and not sister:
            items.append(it)
    facts = [f"{it['company']}, {it['date'] or 'undated'}: {it['headline']}" for it in items[:6]]
    note, calls = analyst_note("Financial Research", facts)
    return finding("research", status="done" if items else "limited", summary=note, highlights=facts, started=started, model_calls=calls,
                   data={"news": items}, sources=[{"title": it["headline"], "url": it["url"], "as_of": it["date"], "publisher": it["publisher"]} for it in items],
                   limits=out.get("limitations"))


def macro(ctx: Ctx) -> dict:
    started = time.perf_counter()
    out = governed.invoke("macro-backdrop", agent="macro")
    return finding("macro", status="done" if out.get("available") else "limited", summary="; ".join(out.get("highlights", [])[:3]),
                   highlights=out.get("highlights"), data={"indicators": out.get("indicators", [])}, sources=out.get("sources"),
                   limits=out.get("limitations"), started=started)


def mutual_fund(ctx: Ctx) -> dict:
    started = time.perf_counter()
    rows, highlights, limits, sources = [], [], [], []
    for name in ctx.funds[:3]:
        got = governed.invoke("fund-nav-returns", agent="mutual_fund", query=name)
        if not got.get("available"):
            limits.append(f"{name}: {got.get('reason')}")
            continue
        sch, ret = got["scheme"], got.get("returns") or {}
        row = {"query": name, "scheme": sch.get("name"), "nav": sch.get("nav"), "nav_date": sch.get("nav_date"),
               "category": sch.get("category"), "returns": ret}
        if ctx.monthly and ret.get("5y"):
            sip = governed.invoke("sip", agent="mutual_fund", amount=ctx.monthly, rate_pct=ret["5y"]["value_pct"], years=max(1, ctx.months / 12))
            if sip.get("available"):
                row["sip_illustration"] = {"monthly": ctx.monthly, "rate_pct": ret["5y"]["value_pct"], "years": ctx.months / 12,
                                           "value": sip["value"], "invested": sip["invested"], "formula": sip["formula"]}
        rows.append(row)
        rtxt = ", ".join(f"{k} {v['value_pct']:.2f}%" for k, v in ret.items())
        highlights.append(f"{sch.get('name')}: NAV ₹{float(sch.get('nav') or 0):,.2f} on {sch.get('nav_date')}" + (f"; {rtxt}" if rtxt else ""))
        sources.extend(got.get("sources") or [])
        limits.extend(got.get("limitations") or [])
    return finding("mutual_fund", status="done" if rows else "limited", summary="; ".join(highlights[:2]), highlights=highlights,
                   data={"funds": rows}, sources=sources, limits=limits, started=started)


def document_quality(ctx: Ctx) -> dict:
    """Reads the user's uploaded/linked reports: key figures and the company's own risks, each with its page."""
    started = time.perf_counter()
    from sqlalchemy import select
    from app.db.models import DocumentMetric, DocumentRecord, DocumentRisk
    from app.db.scope import PRINCIPAL
    from app.db.session import SessionLocal
    PRINCIPAL.set(ctx.owner)
    facts, limits, sources, records = [], [], [], []
    wanted = re.compile(r"^(?:total revenue|revenue from operations|revenue|net income|net profit|profit after tax|"
                        r"operating cash flow|net cash from operating activities|ebitda|operating income|total debt|earnings per share)", re.I)
    with SessionLocal() as db:
        docs = list(db.scalars(select(DocumentRecord).where(DocumentRecord.document_uid.in_(ctx.documents))))
        from app.services.document_names import friendly_name
        for doc in docs:
            if doc.owner_sub not in (ctx.owner, "demo-public"):
                continue
            name = friendly_name(doc.filename, doc.company_name, doc.fiscal_year, doc.document_uid)
            rows = [r for r in db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == doc.document_uid))
                    if r.source_page and r.raw_value is not None and wanted.search(r.metric_name or "")]
            rows.sort(key=lambda r: (r.fiscal_year or 0), reverse=True)
            seen = set()
            for r in rows:
                key = r.metric_name.lower()
                if key in seen:
                    continue
                seen.add(key)
                period = (r.metadata_json or {}).get("period") or (f"FY{r.fiscal_year}" if r.fiscal_year else "")
                facts.append({"text": f"{r.metric_name} {period}: {r.raw_value:,.2f} {r.unit or ''}".strip(), "document": name,
                              "document_id": doc.document_uid, "page": r.source_page})
                records.append({"metric": r.metric_name, "value": r.raw_value, "unit": r.unit, "page": r.source_page})
                if len(seen) >= 5:
                    break
            for risk in list(db.scalars(select(DocumentRisk).where(DocumentRisk.document_uid == doc.document_uid)))[:3]:
                facts.append({"text": f"Risk the company lists: {risk.risk_title}", "document": name,
                              "document_id": doc.document_uid, "page": risk.source_page})
            # One source per cited page, so the memo's sources show where each report figure came from (proof run 6).
            pages = sorted({f["page"] for f in facts if f.get("document_id") == doc.document_uid and f.get("page")})
            for page in pages or [None]:
                sources.append({"title": f"{name}" + (f" p.{page}" if page else ""), "url": None, "as_of": str(doc.fiscal_year or ""),
                                "document_id": doc.document_uid, **({"page": page} if page else {})})
            if not rows:
                limits.append(f"{doc.filename}: no page-cited financial figures could be read from it.")
    if not docs:
        limits.append("The selected report is not available to this account.")
    return finding("document_quality", status="done" if facts else "limited", summary=f"Read {len(docs)} report(s); {len(facts)} page-cited facts.",
                   highlights=[f"{f['text']} (p. {f['page']})" for f in facts[:6]], data={"report_facts": facts, "records": records,
                   "filename": (facts[0]["document"] if facts else (docs[0].filename if docs else None))}, sources=sources, limits=limits, started=started)


# ---------------------------------------------------------------- wave 2: analyse ---------------------------

def _prefs(ctx: Ctx) -> dict:
    p = dict(ctx.request.get("market_preferences") or {})
    p.update({"symbols": ctx.symbols, "horizon_months": ctx.months, "investment_amount": ctx.amount})
    p.setdefault("lookback_years", 5)
    return p


def _weekly_returns(snapshot: dict, symbols: list[str]):
    from app.finance.market_analysis import return_matrix
    return return_matrix(snapshot)


def risk(ctx: Ctx, findings: dict) -> dict:
    started = time.perf_counter()
    governed.note_reviewed("historical-tail-risk", "risk")
    snap = ((findings.get("market") or {}).get("data") or {}).get("_snapshot")
    if not snap or not snap.get("available"):
        return finding("risk", status="limited", summary="Price history was incomplete, so risk could not be measured.",
                       limits=["Risk needs at least two years of weekly prices for every company."], started=started)
    try:
        symbols, r, dates = _weekly_returns(snap, ctx.symbols)
    except ValueError as exc:
        return finding("risk", status="limited", summary=str(exc), limits=[str(exc)], started=started)
    vol = r.std(axis=0, ddof=1) * math.sqrt(52) * 100
    ann = ((1 + r.mean(axis=0)) ** 52 - 1) * 100
    corr = np.corrcoef(r, rowvar=False) if len(symbols) > 1 else np.ones((1, 1))
    off = corr[~np.eye(len(symbols), dtype=bool)] if len(symbols) > 1 else np.array([1.0])
    var95 = np.percentile(r, 5, axis=0) * 100
    per = {s: {"volatility_pct": float(v), "annual_return_pct": float(a), "weekly_var95_pct": float(q)}
           for s, v, a, q in zip(symbols, vol, ann, var95)}
    highlights = [f"{ctx.names[s]}: yearly swings about {per[s]['volatility_pct']:.1f}%, past yearly return {per[s]['annual_return_pct']:+.1f}%" for s in symbols]
    avg_corr = float(off.mean())
    if len(symbols) > 1:
        highlights.append(f"Average correlation between the companies: {avg_corr:.2f} (1.00 = they move together)")
    note, calls = analyst_note("Risk & Stress", highlights)
    return finding("risk", summary=note, highlights=highlights, started=started, model_calls=calls,
                   data={"per_stock": per, "avg_correlation": avg_corr, "observations": len(r), "from": dates[0], "to": dates[-1]},
                   limits=["Past volatility and correlation can change."])


def _allocation(ctx: Ctx, findings: dict) -> dict:
    from app.finance.market_analysis import allocations
    snap = ((findings.get("market") or {}).get("data") or {}).get("_snapshot")
    if not snap or not snap.get("available"):
        return {"available": False, "reason": "Price history was incomplete."}
    return allocations(_prefs(ctx), RISK_PROFILE.get(ctx.risk, "balanced"), history_snapshot=snap)


def _mix(ctx: Ctx, alloc: dict) -> list[dict]:
    explicit = (ctx.request.get("market_preferences") or {}).get("weights") or {}
    if explicit:
        return [{"symbol": s, "label": ctx.names.get(s, "Cash" if s == "CASH" else s), "pct": float(w)} for s, w in explicit.items()]
    scen = next((s for s in alloc.get("scenarios", []) if s.get("feasible")), None)
    if not scen:
        return []
    return [{"symbol": h["symbol"], "label": h["label"], "pct": round(h["weight"], 2)} for h in scen["holdings"] if h["weight"] > 0.005]


def enforce_caps(ctx: Ctx, mix: list[dict]) -> tuple[list[dict], list[str]]:
    """B-36 hard check: a mix the Board proposes never breaks its own single-holding cap. An over-cap holding the
    user did not ask for (live: 100% Reliance for a gold question) is rejected and re-planned: each holding is cut to
    the cap and the rest goes to cash. The user's own explicit weights, or one stock they named, are left for the
    Compliance check to flag instead of being silently changed."""
    from app.finance.portfolio import POLICIES
    policy = POLICIES.get(RISK_PROFILE.get(ctx.risk, "balanced")) or POLICIES["balanced"]
    cap = float(policy["issuer_cap"])
    if (ctx.request.get("market_preferences") or {}).get("weights"):
        return mix, []
    objective = str(ctx.request.get("objective") or "")
    try:
        from app.investment.request_binding import explicit_inputs
        named = set(explicit_inputs(objective)[0])
    except Exception:
        named = set()
    over = [m for m in mix if m.get("symbol") != "CASH" and m["pct"] > cap + 1e-6]
    if not over or (len(ctx.symbols) == 1 and ctx.symbols[0] in named):
        return mix, []
    replanned, cash = [], 0.0
    for m in mix:
        if m.get("symbol") == "CASH":
            cash += m["pct"]
            continue
        pct = min(m["pct"], cap)
        cash += m["pct"] - pct
        replanned.append({**m, "pct": round(pct, 2)})
    replanned.append({"symbol": "CASH", "label": "Cash", "pct": round(cash, 2)})
    note = ("Re-planned: " + ", ".join(f"{m['label']} {m['pct']:.1f}%" for m in over)
            + f" broke the {cap:g}% single-holding cap, so it was cut to {cap:g}% and the rest held as cash.")
    return replanned, [note]


def portfolio(ctx: Ctx, findings: dict) -> dict:
    started = time.perf_counter()
    governed.note_reviewed("portfolio-tail-risk", "portfolio")
    alloc = _allocation(ctx, findings)
    mix = _mix(ctx, alloc) if alloc.get("available") else []
    if not mix:
        return finding("portfolio", status="limited", summary="A suggested mix could not be calculated.",
                       limits=[alloc.get("reason") or "No feasible mix under the profile's caps."], started=started)
    mix, cap_notes = enforce_caps(ctx, mix)
    for m in mix:
        m["inr"] = round(ctx.amount * m["pct"] / 100) if ctx.amount else None
    profile = RISK_PROFILE.get(ctx.risk, "balanced")
    highlights = [f"{m['label']}: {m['pct']:.1f}%" + (f" (₹{m['inr']:,.0f})" if m["inr"] is not None else "") for m in mix]
    note, calls = analyst_note("Portfolio & Allocation", highlights + [f"Risk profile: {profile}"])
    return finding("portfolio", summary=note, highlights=highlights, started=started, model_calls=calls,
                   data={"mix": mix, "profile": profile, "allocation": {k: alloc.get(k) for k in ("objective", "assumptions", "method", "as_of", "history_start")}},
                   limits=cap_notes + alloc.get("limitations", [])[:3])


def planning(ctx: Ctx, findings: dict) -> dict:
    """Outcome range for the amount over the horizon from the mix's own past weekly returns. Not a forecast."""
    started = time.perf_counter()
    alloc = _allocation(ctx, findings)
    mix = enforce_caps(ctx, _mix(ctx, alloc))[0] if alloc.get("available") else []
    snap = ((findings.get("market") or {}).get("data") or {}).get("_snapshot")
    if not mix or not snap or not ctx.amount:
        return finding("planning", status="skipped" if not ctx.amount else "limited",
                       summary="No amount was given, so no outcome range was calculated." if not ctx.amount else "Not enough data for an outcome range.",
                       started=started)
    symbols, r, dates = _weekly_returns(snap, ctx.symbols)
    w = np.array([next((m["pct"] for m in mix if m["symbol"] == s), 0.0) / 100 for s in symbols])
    mixr = r @ w                                                    # cash earns zero
    logr = np.log1p(mixr)
    mu, sigma = float(logr.mean() * 52), float(logr.std(ddof=1) * math.sqrt(52))
    years = ctx.months / 12
    z = 1.2816                                                      # 10th / 90th percentile
    typical = ctx.amount * math.exp(mu * years)
    bad = ctx.amount * math.exp(mu * years - z * sigma * math.sqrt(years))
    good = ctx.amount * math.exp(mu * years + z * sigma * math.sqrt(years))
    lump = governed.invoke("lumpsum", agent="planning", amount=ctx.amount, rate_pct=(math.exp(mu) - 1) * 100, years=years)
    values = np.cumprod(1 + mixr)
    worst = _max_drawdown(list(values))
    out = {"bad": round(bad), "typical": round(typical), "good": round(good), "amount": ctx.amount, "years": years,
           "past_yearly_return_pct": round((math.exp(mu) - 1) * 100, 2), "yearly_swing_pct": round(sigma * 100, 2),
           "worst_past_fall_pct": round(worst, 2) if worst is not None else None,
           "method": ("Log-normal range from the mix's weekly returns " + f"{dates[0]} to {dates[-1]}"
                      + ": typical = amount x e^(mean x years); bad/good = 10th/90th percentile."),
           "not_forecast": True, "lumpsum_check": lump.get("value")}
    sip = None
    if ctx.monthly:
        s = governed.invoke("sip", agent="planning", amount=ctx.monthly, rate_pct=out["past_yearly_return_pct"], years=years)
        if s.get("available"):
            sip = {"monthly": ctx.monthly, "value": round(s["value"]), "invested": round(s["invested"]), "formula": s["formula"]}
    drawdown = [{"date": dates[i + 1], "value": round((v / max(values[: i + 1]) - 1) * 100, 2)} for i, v in enumerate(values)]
    from app.finance.calculators import inr
    hl = [f"₹{inr(ctx.amount)} over {years:g} years: bad case ₹{inr(bad)}, typical ₹{inr(typical)}, good case ₹{inr(good)}",
          f"Past yearly return of the mix {out['past_yearly_return_pct']:+.2f}%, worst past fall {out['worst_past_fall_pct']:.2f}%"]
    return finding("planning", summary=hl[0] + ".", highlights=hl, started=started,
                   data={"outcome_range": out, "sip": sip, "mix_drawdown": drawdown[-260:]},
                   limits=["A statistical range from past prices, not a forecast; real outcomes can fall outside it. Taxes and costs are not deducted."])


def compliance(ctx: Ctx, findings: dict) -> dict:
    started = time.perf_counter()
    mix = ((findings.get("portfolio") or {}).get("data") or {}).get("mix") or []
    if not mix:
        return finding("compliance", status="skipped", summary="No mix was calculated, so there was nothing to check.",
                       limits=["Policy checks need a calculated mix."], started=started)
    out = governed.invoke("policy-compliance", agent="compliance", mix=mix, risk=RISK_PROFILE.get(ctx.risk, "balanced"),
                          sectors=ctx.sectors, single_stock=len(ctx.symbols) == 1)
    highlights, checks, passed, limits = list(out["highlights"]), list(out["checks"]), out["passed"], list(out["limitations"])
    pack = policy_pack_checks(ctx, mix)
    if pack:
        # v1.1 (B-01, live 21 Nov): "check the allocation against our investment policy" was answered with the personal
        # risk-profile caps only. The policy pack's single-issuer limit is now checked and cited too.
        highlights = pack["highlights"] + highlights
        checks = pack["checks"] + checks
        passed = passed and pack["passed"]
        limits = [pack["limit_note"], *limits]
    return finding("compliance", status="done", summary="Passed" if passed else "Needs attention",
                   highlights=highlights, data={"checks": checks, "passed": passed, "policy": out["policy"]},
                   limits=limits, started=started)


_POLICY_ASK = re.compile(r"\b(?:our|the|company|firm|investment)\s+(?:investment\s+)?polic(?:y|ies)\b|\bpolicy pack\b|\bmandate\b|\bcompliance\b", re.I)


def policy_pack_checks(ctx: Ctx, mix: list[dict]) -> dict | None:
    """Single-issuer limit from the reference policy pack (Investment Strategy & Portfolio Allocation Guide), applied to
    each listed company in the proposed mix, only when the request asks about the investment policy."""
    if not _POLICY_ASK.search(str((ctx.request or {}).get("objective") or "")):
        return None
    from app.services.policy_rules import reference_ref
    ref = reference_ref("single_issuer")
    limit = 10.0                                   # ordinary portfolios (high-risk mandate portfolios use 5%)
    where = f"{ref.get('title') or 'Investment Strategy & Portfolio Allocation Guide'}, p.{ref.get('page') or 1}"
    checks, highlights = [], []
    for m in mix:
        if not m.get("symbol") or str(m.get("symbol")).upper() == "CASH":
            continue
        over = float(m.get("pct") or 0) > limit + 1e-9
        checks.append({"rule": "single_issuer_policy_pack", "holding": m.get("label"), "weight_pct": m.get("pct"), "limit_pct": limit,
                       "passed": not over, "policy_id": ref.get("policy_id"), "source_page": ref.get("page")})
        highlights.append(("✗ " if over else "✓ ") + f"{m.get('label')} {float(m.get('pct') or 0):.1f}% vs the {limit:g}% single-issuer "
                          f"limit in {where}" + (" — human review required" if over else ""))
    if not checks:
        return None
    return {"checks": checks, "highlights": highlights, "passed": all(c["passed"] for c in checks),
            "limit_note": f"Policy-pack limits ({where}) are an institutional reference mandate, not personal suitability advice; "
                          "a breach means a human reviewer must approve, FinDoc never approves trades."}


GATHER = {"market": market, "fundamental": fundamental, "research": research, "macro": macro,
          "mutual_fund": mutual_fund, "document_quality": document_quality}
ANALYSE = {"risk": risk, "portfolio": portfolio, "planning": planning}
CHECK = {"compliance": compliance}
