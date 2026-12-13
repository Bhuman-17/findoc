"""Board v2 plan (P4.1): deterministic, no model call. Picks the agents the question needs and groups them in
waves; agents that are not needed are listed as such (the "while working" screen shows them greyed out)."""
from __future__ import annotations

import re

from app.agents.registry import BY_ID

_MONTHLY = re.compile(r"(?:₹|rs\.?\s*|inr\s*)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?)?\s*(?:a|per|every)\s+month|"
                      r"(?:₹|rs\.?\s*|inr\s*)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?)?\s*(?:monthly\s+)?sip\b|"
                      r"\bsip of\s*(?:₹|rs\.?\s*)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?)?", re.I)
_UNITS = {"k": 1e3, "thousand": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5}
_YEARS = re.compile(r"\b(\d{1,2})\s*(?:years?|yrs?)\b", re.I)
RISK_WORDS = (("careful", "careful"), ("conservative", "careful"), ("safe", "careful"), ("bold", "bold"),
              ("aggressive", "bold"), ("high risk", "bold"), ("low risk", "careful"), ("medium risk", "balanced"), ("balanced", "balanced"), ("moderate", "balanced"))


def monthly_amount(text: str) -> float | None:
    m = _MONTHLY.search(text or "")
    if not m:
        return None
    groups = [g for g in m.groups()]
    for i in range(0, len(groups), 2):
        if groups[i]:
            return float(groups[i].replace(",", "")) * _UNITS.get((groups[i + 1] or "").lower(), 1)
    return None


def risk_word(text: str, fallback: str) -> str:
    low = (text or "").lower().replace('-',' ')
    for word, profile in RISK_WORDS:
        if re.search(r"\b" + word + r"\b", low):
            return profile
    return {"conservative": "careful", "aggressive": "bold", "all": "balanced"}.get(fallback, fallback or "balanced")


def build(request: dict) -> dict:
    from app.investment.extended import fund_names
    from app.investment.universe import UNIVERSE
    from app.services.chat_agent import named_companies
    objective = str(request.get("objective") or "")
    prefs = request.get("market_preferences") or {}
    funds = fund_names(objective)
    symbols = list(prefs.get("symbols") or [])
    if funds and not named_companies(objective) and not re.search(r"\b(?:stocks?|shares?|compan(?:y|ies)|sector)\b", objective, re.I):
        symbols = []                       # a fund question: no stock shortlist is invented
    docs = list(dict.fromkeys([*(request.get("document_ids") or []), *((prefs.get("report_documents") or {}).values()),
                               *(request.get("_unbound_reports") or [])]))
    amount = prefs.get("investment_amount")
    if amount is None:
        from app.finance.calculators import money
        amount = money(re.sub(r"\b\d{1,2}\s*(?:years?|yrs?)\b", " ", objective)) if re.search(r"lakh|crore|₹|rs\b|inr", objective, re.I) and not monthly_amount(objective) else None
    years = _YEARS.search(objective)
    # The user's own words win over a form default ("for 10 years" beats horizon_months=60).
    months = int(years.group(1)) * 12 if years else int(prefs.get("horizon_months") or 60)
    risk = risk_word(objective, request.get("risk_preference") or "balanced")
    monthly = monthly_amount(objective)
    stock = bool(symbols)
    need = {
        "market": stock, "fundamental": stock, "research": stock and prefs.get("web_research", True) is not False, "macro": True,
        "mutual_fund": bool(funds), "document_quality": bool(docs),
        "risk": stock, "portfolio": stock, "planning": bool(stock and amount) or bool(monthly and not funds),
        "compliance": stock, "critic": True,
    }
    waves = [
        {"id": "plan", "title": "Manager · plan", "agents": ["manager"]},
        {"id": "gather", "title": "Wave 1 · gather data (side by side)",
         "agents": [a for a in ("market", "fundamental", "research", "macro", "document_quality", "mutual_fund") if need[a]]},
        {"id": "analyse", "title": "Wave 2 · analyse (side by side)", "agents": [a for a in ("risk", "portfolio", "planning") if need[a]]},
        {"id": "check", "title": "Wave 3 · check", "agents": [a for a in ("compliance", "critic") if need[a]]},
        {"id": "memo", "title": "Manager · memo", "agents": ["manager"]},
    ]
    used = ["manager"] + [a for w in waves[1:4] for a in w["agents"]]
    return {
        "waves": waves, "agents": used, "not_needed": [a for a in BY_ID if a not in used],
        "understood": {"amount": amount, "monthly": monthly, "months": months, "risk": risk, "symbols": symbols,
                       "companies": [UNIVERSE[s]["name"] for s in symbols if s in UNIVERSE], "funds": funds, "documents": docs,
                       "sources": "live prices" + (" + web" if need["research"] else "") + (" + your report" if docs else "") + (" + fund NAVs" if funds else "")},
        "picked": f"Portfolio Manager picked {len(used)} of 12 agents for this question",
    }
