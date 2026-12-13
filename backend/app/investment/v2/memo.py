"""Board v2 memo (P5.1 contract) and the Manager / Critic writing step (P4.7-P4.8).

Everything numeric is assembled deterministically from the agents' findings. The Manager (one model call)
writes the plain-language parts for a beginner: answer first, then why, risks, what would change the view.
Numbers are allowed in prose but every number must match the evidence ledger; unmatched sentences are
removed. The Critic (one model call) reviews once and may ask for at most one targeted rewrite.
"""
from __future__ import annotations

import json
import math
import re
from typing import Any

from app.agents.registry import label
from app.investment.v2.agents import grounded

RATING_RULES = {
    "growth": "Revenue growth a year: Strong ≥ 10%, Fair ≥ 4%, else Weak",
    "profitability": "Net margin: Strong ≥ 15%, Fair ≥ 7%, else Weak",
    "valuation": "P/E: Strong ≤ 18, Fair ≤ 35, else Weak (higher = more expensive)",
    "momentum": "1-year price change: Strong ≥ 10%, Fair ≥ −5%, else Weak",
    "risk": "Yearly swings: Low ≤ 22%, Medium ≤ 32%, else High",
}


def rupees(value: float | None) -> str:
    """₹10 lakh / ₹1.5 crore / ₹50,000 (Indian grouping), as people say it."""
    if value is None:
        return ""
    from app.finance.calculators import inr
    if value >= 1e7:
        return f"₹{round(value / 1e7, 2):g} crore"
    if value >= 1e5:
        return f"₹{round(value / 1e5, 2):g} lakh"
    return f"₹{inr(value)}"


def _rate(value, strong, fair, *, higher_is_better=True):
    if value is None:
        return "Unknown"
    if higher_is_better:
        return "Strong" if value >= strong else "Fair" if value >= fair else "Weak"
    return "Strong" if value <= strong else "Fair" if value <= fair else "Weak"


def scorecard(names: dict, symbols: list[str], findings: dict) -> list[dict]:
    comp = ((findings.get("fundamental") or {}).get("data") or {}).get("companies") or {}
    mom = ((findings.get("market") or {}).get("data") or {}).get("momentum") or {}
    risk = ((findings.get("risk") or {}).get("data") or {}).get("per_stock") or {}
    rows = []
    for s in symbols:
        c, m, r = comp.get(s) or {}, mom.get(s) or {}, risk.get(s) or {}
        src = f"{c.get('source')}, FY to {(c.get('as_of') or {}).get('annual')}" if c else "not available"
        g, nm, pe = c.get("revenue_cagr_pct"), c.get("net_margin_pct"), c.get("pe")
        r1, vol = m.get("return_1y_pct"), r.get("volatility_pct")
        vrating = _rate(vol, 22, 32, higher_is_better=False)
        rows.append({"symbol": s, "company": names.get(s, s), "cells": {
            "growth": {"rating": _rate(g, 10, 4), "number": f"Revenue {g:+.1f}% a year" if g is not None else "not available", "source": src},
            "profitability": {"rating": _rate(nm, 15, 7), "number": f"Net margin {nm:.1f}%" if nm is not None else "not available", "source": src},
            "valuation": {"rating": _rate(pe, 18, 35, higher_is_better=False), "number": f"P/E {pe:.1f}×" if pe is not None else "not available",
                          "source": f"{c.get('source')}, {(c.get('as_of') or {}).get('pe')}" if pe is not None else src},
            "momentum": {"rating": _rate(r1, 10, -5), "number": f"1Y {r1:+.1f}%" if r1 is not None else "not available", "source": "Weekly closes"},
            "risk": {"rating": {"Strong": "Low", "Fair": "Medium", "Weak": "High"}.get(vrating, "Unknown"),
                     "number": f"Swings {vol:.1f}% a year" if vol is not None else "not available", "source": "Weekly closes, 2+ years"},
        }})
    return rows


def _risk_level(swing: float | None) -> str:
    return "Unknown" if swing is None else "Low" if swing < 15 else "Medium" if swing < 25 else "High"


def assemble(plan: dict, ctx, findings: dict, skills_used: list[dict]) -> dict:
    """The memo contract without the narrative fields."""
    names, symbols = ctx.names, ctx.symbols
    f = lambda a: (findings.get(a) or {}).get("data") or {}
    mix = f("portfolio").get("mix") or []
    outcome = f("planning").get("outcome_range")
    comp = f("compliance")
    risk = f("risk")
    kpis = []
    if outcome:
        kpis += [{"label": "Mix: past yearly return", "value": f"{outcome['past_yearly_return_pct']:+.2f}%", "sub": "from weekly prices"},
                 {"label": "Worst past fall", "value": f"{outcome['worst_past_fall_pct']:.2f}%" if outcome.get("worst_past_fall_pct") is not None else "n/a", "sub": "peak to bottom"},
                 {"label": "Risk level", "value": _risk_level(outcome.get("yearly_swing_pct")), "sub": f"swings {outcome['yearly_swing_pct']:.1f}% a year"}]
    if comp:
        kpis.append({"label": "Policy check", "value": "Passed" if comp.get("passed") else "Needs attention",
                     "sub": "no company over its limit" if comp.get("passed") else "see the checks below"})
    kpis += f("market").get("kpis") or []
    stocks_vol = (risk.get("per_stock") or {})
    risk_return = [{"label": names.get(s, s), "symbol": s, "volatility_pct": round(v["volatility_pct"], 2),
                    "annual_return_pct": round(v["annual_return_pct"], 2)} for s, v in stocks_vol.items()]
    if outcome:
        risk_return.append({"label": "Your mix", "symbol": "MIX", "volatility_pct": outcome["yearly_swing_pct"],
                            "annual_return_pct": outcome["past_yearly_return_pct"], "mix": True})
    growth = [{"company": names.get(s, s), "revenue_cagr_pct": round(c["revenue_cagr_pct"], 2), "years": c.get("revenue_cagr_years")}
              for s, c in (f("fundamental").get("companies") or {}).items() if c.get("revenue_cagr_pct") is not None]
    news = [{"date": n["date"], "headline": n["headline"], "url": n["url"], "publisher": n["publisher"], "company": n.get("company"),
             "why_it_matters": ""} for n in (f("research").get("news") or [])[:6]]
    sources, seen = [], set()
    for a, fd in findings.items():
        for s in fd.get("sources") or []:
            key = s.get("url") or s.get("title")
            if key and key not in seen:
                seen.add(key)
                sources.append({**s, "agent": label(a)})
    limits = list(dict.fromkeys(l for fd in findings.values() for l in fd.get("limits") or []))
    used = [a for a in plan["agents"] if a == "manager" or a in findings]
    rebased = (f("market").get("charts") or {}).get("price_rebased") or {}
    chart_notes = {}
    for window in ("5Y", "3Y", "1Y"):
        rows = rebased.get(window) or []
        if rows:
            last = {k: v for k, v in rows[-1].items() if k != "date"}
            if last:
                lead, lag = max(last, key=last.get), min(last, key=last.get)
                chart_notes["price_rebased"] = {"title": "Price performance (start = 100)", "unit": "index, start of period = 100",
                                                "source": "Weekly closing prices (NSE/BSE)",
                                                "takeaway": f"Over {window}, {names.get(lead, lead)} ended at {last[lead]:.0f} and "
                                                            f"{names.get(lag, lag)} at {last[lag]:.0f} (from 100)."}
                break
    if risk_return:
        calm = min((p for p in risk_return if not p.get("mix")), key=lambda p: p["volatility_pct"], default=None)
        mixp = next((p for p in risk_return if p.get("mix")), None)
        chart_notes["risk_return"] = {"title": "Risk vs return", "unit": "% a year (x: yearly swings, y: past yearly return)",
                                      "source": "Weekly closing prices, 2+ years",
                                      "takeaway": (f"Your mix swings {mixp['volatility_pct']:.1f}% a year, " if mixp else "")
                                                  + (f"the calmest stock is {calm['label']} at {calm['volatility_pct']:.1f}%." if calm else "")}
    dd = f("planning").get("mix_drawdown") or []
    if dd:
        worst = min(dd, key=lambda p: p["value"])
        chart_notes["drawdown"] = {"title": "Falls from the previous high (your mix)", "unit": "% below the previous high",
                                   "source": "Weekly closing prices", "takeaway": f"The deepest fall was {worst['value']:.1f}% (week of {worst['date']})."}
    if growth:
        top = max(growth, key=lambda g: g["revenue_cagr_pct"])
        chart_notes["growth_bars"] = {"title": "Revenue growth a year", "unit": "% a year (compound)", "source": "Company filings via Yahoo Finance",
                                      "takeaway": f"{top['company']} grew revenue fastest at {top['revenue_cagr_pct']:.1f}% a year."}
    return {
        "version": 2, "view_label": "", "answer": "",
        "title": " · ".join(x for x in [rupees(ctx.amount) if ctx.amount else (f"{rupees(ctx.monthly)} a month" if ctx.monthly else ""),
                                         f"{ctx.months / 12:g} years", ctx.risk.title()] if x),
        "subtitle": ", ".join(names.get(s, s) for s in symbols) or ", ".join(ctx.funds),
        "mix": [{"label": m["label"], "symbol": m["symbol"], "pct": m["pct"], "inr": m.get("inr")} for m in mix],
        "kpis": kpis, "outcome_range": outcome, "sip": f("planning").get("sip"),
        "scorecard": scorecard(names, symbols, findings), "rating_rules": RATING_RULES,
        "charts": {"price_rebased": (f("market").get("charts") or {}).get("price_rebased") or {},
                   "risk_return": risk_return, "drawdown": f("planning").get("mix_drawdown") or [], "growth_bars": growth},
        "chart_notes": chart_notes,
        "funds": f("mutual_fund").get("funds") or [], "macro": f("macro").get("indicators") or [],
        "checks": comp.get("checks") or [],
        "why": [], "risks": [], "would_change": [], "news": news,
        "report_facts": f("document_quality").get("report_facts") or [],
        "agents_used": [{"id": a, "name": label(a)} for a in used],
        "skills_used": sorted({s["skill"] for s in skills_used}),
        "sources": sources[:24], "limits": limits[:12], "ask_next": [],
        "disclaimer": "FinDoc is AI and can make mistakes. This is research, not personal investment advice. Check important figures before acting.",
    }


def ledger_text(memo: dict, findings: dict) -> str:
    """Every fact the writer may use, with its numbers, as plain lines."""
    from app.finance.calculators import inr
    lines = []
    for m in memo["mix"]:
        lines.append(f"Suggested mix: {m['label']} {m['pct']:.2f}%" + (f" = ₹{inr(m['inr'])} ({rupees(m['inr'])})" if m.get("inr") is not None else ""))
    o = memo.get("outcome_range")
    if o:
        lines.append(f"Outcome range for ₹{inr(o['amount'])} ({rupees(o['amount'])}) over {o['years']:g} years: bad ₹{inr(o['bad'])}, "
                     f"typical ₹{inr(o['typical'])}, good ₹{inr(o['good'])} (not a forecast)")
        lines.append(f"Mix past yearly return {o['past_yearly_return_pct']:.2f}%, yearly swings {o['yearly_swing_pct']:.2f}%, worst past fall {o['worst_past_fall_pct']}%")
    for row in memo["scorecard"]:
        lines.append(f"{row['company']}: " + "; ".join(f"{k} {v['rating']} ({v['number']})" for k, v in row["cells"].items()))
    for c in memo.get("checks") or []:
        lines.append(f"Check: {c['rule']} -> {'passed' if c['passed'] else 'flag'} ({c['value']}) {c.get('detail') or ''}")
    for n in memo["news"]:
        lines.append(f"News {n['date'] or 'undated'} ({n['publisher']}): {n['headline']}")
    for f in memo["report_facts"]:
        lines.append(f"From the user's report p.{f['page']}: {f['text']}")
    for fd in findings.values():
        lines.extend(fd.get("highlights") or [])
    for fund in memo.get("funds") or []:
        lines.append(f"Fund {fund['scheme']}: NAV {fund['nav']} on {fund['nav_date']}; returns " +
                     ", ".join(f"{k} {v['value_pct']}%" for k, v in (fund.get('returns') or {}).items()))
        if fund.get("sip_illustration"):
            s = fund["sip_illustration"]
            lines.append(f"SIP illustration for {fund['scheme']}: ₹{inr(s['monthly'])} a month for {s['years']:g} years at its past "
                         f"5-year rate of {s['rate_pct']}% = ₹{inr(s['value'])} ({rupees(s['value'])}); invested ₹{inr(s['invested'])} "
                         f"({rupees(s['invested'])})")
    lines.extend(f"Limit: {l}" for l in memo["limits"])
    return "\n".join(lines)


WRITER = """You are the Portfolio Manager of FinDoc's Investment Board, writing for a beginner investor in India.
Use ONLY the evidence ledger. Plain, short sentences; explain any term you must use. This is a research view:
never tell the user to buy or sell, never promise or guarantee a return, never call anything safe or sure.
You may use numbers, copied exactly from the ledger (₹ amounts in Indian format as shown). Do not invent facts.
Return JSON only:
{"view_label": "<3-6 words, e.g. 'Balanced mix, IT-heavy'>",
 "answer": "<2-3 sentences: the direct answer first, with the suggested split if there is one, and the main caveat>",
 "why": ["<reason 1>", "<reason 2>", "<reason 3>"],
 "risks": ["<risk 1>", "<risk 2>", "<risk 3>"],
 "would_change": ["<what would change this view 1>", "<2>", "<3>"],
 "news_why": {"<headline>": "<one line: why it matters>"},
 "ask_next": ["<a short follow-up the USER can send, e.g. 'Make it more careful'>", "<2>", "<3>", "<4>"]}
ask_next items are requests written as the user would type them, never questions to the user."""

CRITIC = """You are the Critic on FinDoc's Investment Board. Check the memo against the evidence ledger.
A suggested research split in percentages (the mix in the ledger) is the expected output, not a buy instruction.
Reject only for a concrete problem: a number not in the ledger, a claim the ledger does not support, an explicit
"buy/sell now" instruction or a guarantee, or a missing major risk shown in the ledger (e.g. all picks in one sector,
a failed check).
Return JSON only: {"approved": true|false, "issues": ["<short issue>"], "fix": "<one instruction for the writer, or empty>"}"""


def _json_call(system: str, user: str) -> tuple[dict, int]:
    from app.services.llm_service import llm_service
    if llm_service.client is None:
        return {}, 0
    try:
        text = llm_service.complete(system, user, temperature=0.1, reasoning_effort="low")
        return llm_service._json_from_model_text(text), 1
    except Exception:
        return {}, 1


def _clean_list(items, facts: str, n: int = 3) -> list[str]:
    out = []
    for it in items or []:
        g = grounded(str(it)[:300], facts)
        if g and not re.search(r"\b(?:buy|sell) (?:now|it|this)\b|\bguarantee", g, re.I):
            out.append(g)
    return out[:n]


def fallback_answer(memo: dict) -> str:
    if memo["mix"]:
        split = ", ".join(f"{m['label']} {m['pct']:.0f}%" for m in memo["mix"])
        o = memo.get("outcome_range")
        tail = (f" Based on past prices, ₹{o['amount']:,.0f} has a typical outcome of about ₹{o['typical']:,.0f} after "
                f"{o['years']:g} years, with a bad case near ₹{o['bad']:,.0f}; this is not a forecast.") if o else ""
        return f"A {memo['view_label'] or 'research'} split of {split} fits the request.{tail}"
    if memo.get("funds"):
        parts = []
        for f in memo["funds"]:
            r5 = (f.get("returns") or {}).get("5y")
            sip = f.get("sip_illustration")
            if r5:
                parts.append(f"{f['scheme']} returned {r5['value_pct']:.2f}% a year over 5 years"
                             + (f" (₹{sip['monthly']:,.0f} a month at that rate for {sip['years']:g} years ≈ {rupees(sip['value'])})" if sip else ""))
        return ("; ".join(parts) + ". These are past returns from official NAV data, not a forecast.") if parts else \
            "Here is how the named funds have done, from official NAV data. Past returns do not predict future returns."
    return "The team could not gather enough data for a full view; the limits below say what is missing."


def write(memo: dict, findings: dict, user_profile='') -> tuple[dict, dict]:
    """Manager writes, Critic reviews once, at most one targeted rewrite, then every number is verified."""
    facts = ledger_text(memo, findings)
    calls = 0
    draft, c = _json_call(WRITER, f"Request: {memo['title']} · {memo['subtitle']}\n\n{user_profile}\n\nEvidence ledger:\n{facts}")
    calls += c
    review, c = _json_call(CRITIC, f"Evidence ledger:\n{facts}\n\nMemo:\n{json.dumps(draft, ensure_ascii=False)[:6000]}") if draft else ({}, 0)
    calls += c
    corrected = False
    if draft and review and review.get("approved") is False and review.get("fix"):
        redo, c = _json_call(WRITER, f"Request: {memo['title']} · {memo['subtitle']}\n\nEvidence ledger:\n{facts}\n\n"
                                     f"The Critic asked for this fix: {str(review['fix'])[:500]}")
        calls += c
        if redo:
            draft, corrected = redo, True
    removed = 0
    answer = grounded(str(draft.get("answer") or ""), facts)
    removed += int(answer != str(draft.get("answer") or "").strip())
    memo["view_label"] = re.sub(r"\d", "", str(draft.get("view_label") or ""))[:60].strip() or ("Research view" if memo["mix"] else "Fund view")
    # The direct answer must survive: when number checks removed the opening sentence (the answer now starts with a
    # caveat or names no figure), lead with the fixed-code summary built from the ledger (live fund run, 13 Nov).
    if not answer or (re.match(r"\s*(?:main caveat|caveat|note|however)\b", answer, re.I)) or not re.search(r"\d", answer):
        answer = (fallback_answer(memo) + " " + answer).strip()
    memo["answer"] = answer
    memo["why"] = _clean_list(draft.get("why"), facts)
    memo["risks"] = _clean_list(draft.get("risks"), facts)
    memo["would_change"] = _clean_list(draft.get("would_change"), facts)
    why_map = draft.get("news_why") or {}
    for n in memo["news"]:
        line = why_map.get(n["headline"]) or next((v for k, v in why_map.items() if k and k[:40] in n["headline"]), "")
        n["why_it_matters"] = grounded(str(line)[:200], facts)
    memo["ask_next"] = [re.sub(r"\s+", " ", str(q))[:90] for q in (draft.get("ask_next") or [])][:4] or \
        ["Make it more careful", "What if I invest for 10 years?", "Show this as a monthly SIP", "Add a stock from another sector"]
    from app.investment.v2.checks import advice_language
    advice = advice_language(" ".join([memo["answer"], *memo["why"], *memo["risks"], *memo["would_change"]]))
    review_out = {"approved": bool(review.get("approved", True)) if review else None, "issues": (review or {}).get("issues", [])[:5],
                  "corrected_once": corrected, "model_calls": calls, "advice_language": advice}
    memo["verification"] = {"numbers_checked": True, "method": "Every number in the text must appear in the evidence ledger (1.2% tolerance); "
                            "sentences with unmatched numbers were removed.", "advice_language_found": advice}
    return memo, review_out
