"""'Ask about this' under a Compare or Portfolio result (v1.1, bug-log feature B-22).

The context is the user's OWN result, loaded on the server from the page job or the saved history item (never trusted
from the browser). Follow-ups keep that context. Charts and what-ifs are computed in code from the result's numbers
only; open questions are answered by the model from the result alone, then number-grounded against it.

  chart     "show margins as a chart", "pie chart of my sector weights", "chart the holdings"   -> chart card (no model)
  what-if   "what if I sell ITC?"                                                           -> new weights + checks (no model)
  riskiest  "which holding is riskiest?"                                                    -> from volatility / worst fall (no model)
  other     model answer from the result only (numbers checked against it)
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

ISSUER_LIMIT = 10.0      # Investment Strategy & Portfolio Allocation Guide p.1 (ordinary portfolios)
SECTOR_LIMIT = 25.0      # same guide, sector cap


def load(owner: str, *, job_id: Optional[str] = None, history_id: Optional[str] = None) -> Optional[dict]:
    """{'kind': 'compare'|'portfolio', 'sections': {...}} for the owner's result, or None."""
    from app.services import page_jobs, page_history
    if job_id:
        job = page_jobs.get(job_id, owner)
        if job and job.get("sections"):
            return {"kind": "portfolio" if "portfolio" in (job.get("kind") or "") else "compare", "sections": job["sections"],
                    "history_id": job.get("history_id")}
    if history_id:
        item = page_history.get(owner, history_id)
        if item and item.get("result"):
            result = item["result"]
            sections = result.get("sections") if isinstance(result.get("sections"), dict) else result   # saved {"sections": ...}
            kind = "portfolio" if "portfolio" in str(item.get("kind") or "") or "mix" in sections else "compare"
            return {"kind": kind, "sections": sections, "history_id": history_id}
    return None


# ---- portfolio -----------------------------------------------------------------------------------------------

def _holdings(sections: dict) -> list[dict]:
    mix = sections.get("mix") or {}
    sectors = {}
    for c in (sections.get("policy") or {}).get("checks") or []:
        sectors.setdefault(c.get("holding"), c.get("sector"))
    return [{"label": h["label"], "pct": float(h.get("pct") or 0), "amount": h.get("amount"),
             "sector": h.get("sector") or sectors.get(h["label"])} for h in mix.get("by_holding") or []]


def _sector_of(sections: dict) -> dict[str, str]:
    """Holding -> sector from the stored holdings list (the mix keeps sector totals; holdings keep labels)."""
    out = {}
    for h in (sections.get("holdings") or sections.get("resolved") or []):
        if isinstance(h, dict) and h.get("label"):
            out[h["label"]] = h.get("sector")
    return out


def what_if_sell(sections: dict, name: str) -> Optional[dict]:
    hold = _holdings(sections)
    target = next((h for h in hold if name.lower() in h["label"].lower() or (h["label"].split()[0].lower() == name.lower())), None)
    if not target:
        return None
    rest = [h for h in hold if h is not target]
    if not rest:
        return {"answer": f"{target['label']} is your only holding: selling it leaves the portfolio fully in cash.",
                "cards": [], "kind": "what-if"}
    limit = float((sections.get("policy") or {}).get("limit_pct") or ISSUER_LIMIT)   # 5% for high-risk portfolios
    total = sum(h["pct"] for h in rest) or 1.0
    new = [{**h, "pct": round(h["pct"] / total * 100, 2)} for h in rest]
    breaches = [h for h in new if h["pct"] > limit]
    rows = sorted(new, key=lambda h: -h["pct"])
    answer = (f"If you sell {target['label']} ({target['pct']:.1f}% today) and keep the rest in the same proportions, "
              f"{len(rows)} holdings remain. The largest becomes {rows[0]['label']} at {rows[0]['pct']:.1f}%."
              + (f" {len(breaches)} holding(s) would still be above the {limit:g}% single-issuer limit." if breaches
                 else f" No holding would be above the {limit:g}% single-issuer limit."))
    chart = {"type": "chart", "chart_type": "bar", "title": f"Weights after selling {target['label']} (%)",
             "x": {"key": "label", "label": "Holding"}, "series": [{"key": "pct", "name": "Weight after sale (%)", "unit": "%"}],
             "rows": [{"label": h["label"], "pct": h["pct"]} for h in rows],
             "method": "Remaining weights rescaled to 100% (sale proceeds not reinvested); computed in code from your check-up."}
    return {"answer": answer, "cards": [chart], "kind": "what-if"}


def riskiest(sections: dict) -> Optional[dict]:
    rr = [r for r in ((sections.get("performance") or {}).get("risk_return") or []) if r.get("kind") == "holding" and r.get("vol_pct") is not None]
    if not rr:
        return None
    top = max(rr, key=lambda r: r["vol_pct"])
    rows = sorted(rr, key=lambda r: -r["vol_pct"])
    answer = (f"{top['label']} is the riskiest holding by price swings: volatility {top['vol_pct']:.1f}% a year"
              + (f", worst fall {top['max_dd_pct']:.1f}%" if top.get("max_dd_pct") is not None else "")
              + ". Volatility is from weekly adjusted prices over the check-up window (historical, not a forecast).")
    chart = {"type": "chart", "chart_type": "bar", "title": "Volatility by holding (% a year)", "x": {"key": "label", "label": "Holding"},
             "series": [{"key": "vol_pct", "name": "Volatility (%)", "unit": "%"}],
             "rows": [{"label": r["label"], "vol_pct": round(r["vol_pct"], 1)} for r in rows], "method": "From your check-up's risk section."}
    return {"answer": answer, "cards": [chart], "kind": "riskiest"}


def portfolio_chart(sections: dict, question: str) -> Optional[dict]:
    mix = sections.get("mix") or {}
    sector = bool(re.search(r"\bsectors?\b", question, re.I))
    asset = bool(re.search(r"\basset", question, re.I))
    data = mix.get("by_sector") if sector else mix.get("by_asset") if asset else mix.get("by_holding")
    if not data:
        return None
    pie = bool(re.search(r"\bpie|donut|share|split\b", question, re.I)) or sector
    what = "sector" if sector else "asset type" if asset else "holding"
    rows = [{"label": d["label"], "pct": round(float(d["pct"]), 2)} for d in data]
    chart = {"type": "chart", "chart_type": "pie" if pie else "bar", "title": f"Portfolio weight by {what} (%)",
             "x": {"key": "label", "label": what.title()}, "series": [{"key": "pct", "name": "Weight (%)", "unit": "%"}],
             "rows": rows, "method": "Weights from your check-up (computed in code)."}
    big = max(rows, key=lambda r: r["pct"])
    limit = SECTOR_LIMIT if sector else float((sections.get("policy") or {}).get("limit_pct") or ISSUER_LIMIT)
    over = [r["label"] for r in rows if r["pct"] > limit]
    answer = (f"Largest {what}: {big['label']} at {big['pct']:.1f}%."
              + (f" Above the {limit:.0f}% {'sector' if sector else 'single-issuer'} limit: {', '.join(over)}." if over and what != "asset type" else ""))
    return {"answer": answer, "cards": [chart], "kind": "chart"}


# ---- compare -------------------------------------------------------------------------------------------------

def compare_chart(sections: dict, question: str) -> Optional[dict]:
    card = sections.get("scorecard") or {}
    rows, names = card.get("face_off") or [], card.get("names") or {}
    stem = lambda text: {w.rstrip("s") for w in re.findall(r"[a-z]+", str(text).lower())}
    words = stem(question) - {"show", "a", "chart", "the", "graph", "plot", "bar", "and", "of", "in", "me", "everything", "all"}
    picked = [r for r in rows if words & stem(r.get("label", ""))] or rows
    picked = [r for r in picked if r.get("a") is not None or r.get("b") is not None]
    if not picked:
        return None
    units = {r.get("unit") for r in picked}
    if len(units) > 1:                                   # never one axis for % and ₹ (B-04 rule)
        main = max(units, key=lambda u: sum(1 for r in picked if r.get("unit") == u))
        picked = [r for r in picked if r.get("unit") == main]
    a, b = names.get("a", "A"), names.get("b", "B")
    chart = {"type": "chart", "chart_type": "bar", "title": ", ".join(r["label"] for r in picked[:4]) + f" — {a} vs {b}",
             "x": {"key": "label", "label": "Measure"},
             "series": [{"key": "a", "name": a, "unit": picked[0].get("unit") or ""}, {"key": "b", "name": b, "unit": picked[0].get("unit") or ""}],
             "rows": [{"label": r["label"], "a": r.get("a"), "b": r.get("b")} for r in picked],
             "sources": [s for r in picked for s in (r.get("a_source"), r.get("b_source")) if s][:6],
             "method": "Values copied from the comparison's face-off table (with their report pages)."}
    lines = [f"{r['label']}: {a} {_v(r.get('a'), r.get('unit'))} vs {b} {_v(r.get('b'), r.get('unit'))}" for r in picked[:6]]
    return {"answer": "; ".join(lines) + ".", "cards": [chart], "kind": "chart"}


def _v(x, unit):
    if x is None:
        return "n/a"
    return f"{x:,.1f}%" if unit in ("%", "pct") else f"{x:,.2f}{(' ' + unit) if unit else ''}"


# ---- entry point ---------------------------------------------------------------------------------------------

_CHART = re.compile(r"\b(?:charts?|graph|plot|pie|donut|bar|visuali[sz]e)\b", re.I)
_SELL = re.compile(r"\bwhat if (?:i |we )?(?:sell|exit|remove|drop|dump)\s+(?:all (?:of )?(?:my )?)?([A-Za-z][A-Za-z&.\- ]{1,40}?)[?.!]*$", re.I)
_RISKIEST = re.compile(r"\b(?:riskiest|most risky|most volatile|highest risk)\b", re.I)


def answer(owner: str, question: str, *, job_id: Optional[str] = None, history_id: Optional[str] = None,
           history: Optional[list] = None) -> dict:
    ctx = load(owner, job_id=job_id, history_id=history_id)
    if not ctx:
        return {"ok": False, "answer": "This result is no longer available. Open it again from History and ask once more.", "cards": []}
    s, q = ctx["sections"], (question or "").strip()
    out = None
    if ctx["kind"] == "portfolio":
        m = _SELL.search(q)
        if m:
            out = what_if_sell(s, m.group(1).strip())
        elif _RISKIEST.search(q):
            out = riskiest(s)
        elif _CHART.search(q):
            out = portfolio_chart(s, q)
    elif _CHART.search(q):
        out = compare_chart(s, q)
    if out:
        return {"ok": True, "context": ctx["kind"], **out, "model_used": False}
    return {"ok": True, "context": ctx["kind"], **_model_answer(ctx, q, history or []), "model_used": True}


def _compact(ctx: dict) -> dict:
    s = ctx["sections"]
    if ctx["kind"] == "portfolio":
        keep = ("mix", "policy", "summary", "to_consider", "going_well")
        perf = s.get("performance") or {}
        return {**{k: s.get(k) for k in keep if s.get(k)}, "risk_return": perf.get("risk_return"),
                "drawdown_worst_pct": (perf.get("drawdown") or {}).get("worst_pct")}
    return {k: s.get(k) for k in ("inputs", "scorecard", "strengths_risks") if s.get(k)}


RULES = """You answer follow-up questions about ONE result the user is looking at in FinDoc (a company comparison or a
portfolio check-up). Use ONLY the JSON result given. Every number you write must appear in it (you may round).
If the result does not contain what is asked, say so plainly and suggest what to ask instead. Two to five short
sentences, plain language, Indian rupees (₹) for money. Not personalised investment advice; say so only if the user asks
what to buy or sell."""


def _model_answer(ctx: dict, question: str, history: list) -> dict:
    from app.services.llm_service import llm_service
    from app.services.guardrails import financial_guardrails as g
    data = json.dumps(_compact(ctx), default=str)[:12000]
    prior = "\n".join(f"Q: {h.get('q', '')[:200]}\nA: {h.get('a', '')[:300]}" for h in (history or [])[-4:])
    text = llm_service.complete(RULES, f"Result ({ctx['kind']}):\n{data}\n\nEarlier in this thread:\n{prior or '-'}\n\nQuestion: {question}", 0.2)
    check = g.verify_numbers(text, [], [data])
    if not check.get("verified"):
        bad = set(check.get("unsupported_numbers") or [])
        kept = [s for s in re.split(r"(?<=[.!?])\s+", text) if not any(n in bad for n in g._numbers(s))]
        text = " ".join(kept) or "I could not answer that from this result without guessing a number."
        text += " (A statement with a number not in this result was left out.)"
    return {"answer": text, "cards": [], "kind": "answer", "numeric_verification": check}
