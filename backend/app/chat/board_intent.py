"""Which questions go to the Investment Board (P3.2, golden-50 B01-B04, P02, P03, E01).

Board: a lump-sum investment decision about the user's own money ("₹10 lakh for 5 years in TCS, Infosys,
Wipro", "Should I put ₹10 lakh in pharma or banks?", "I want to invest ₹5 lakh, what should I do?").
Not the Board: monthly savings plans (SIP / surplus / salary splits), rebalancing an existing mix by
percentages, firm governance decisions ("should WE increase allocation...", which need human review under
the policy pack), and policy-rule lookups. Deterministic: no model call.
"""
from __future__ import annotations

import re

_LUMP = re.compile(r"(?:₹|\brs\.?\s*|\binr\s*)\s*\d[\d,]*(?:\.\d+)?\s*(?:k|lakhs?|lacs?|l|crores?|cr)?\b|"
                   r"\b\d[\d,]*(?:\.\d+)?\s*(?:lakhs?|lacs?|crores?|cr)\b", re.I)
_MONTHLY = re.compile(r"\b(?:a|per|every|each)\s+month\b|\bmonthly\b|\bsip\b|\bsurplus\b|\bsalary\b|\bp\.?m\.?\b", re.I)
_DECIDE = re.compile(r"\b(?:invest|put|park|deploy|allocate|split|buy|which (?:is|one is|would be) better|better for|"
                     r"what should i do|suggest|recommend|should i|where should|how should i)\b", re.I)
_REBALANCE = re.compile(r"\b(?:rebalanc\w*|drift\w*|target (?:is|of)? ?\d+\s*%|now at \d+\s*/\s*\d+|\d+\s*/\s*\d+\s+(?:equity|debt))\b", re.I)
_FIRM = re.compile(r"\b(?:we|our|us|the firm|the fund|committee|mandate|clients?)\b", re.I)
_FIRM_ACT = re.compile(r"\b(?:should|can|may|shall) (?:we|the firm|the fund)\b|\b(?:increase|reduce|approve|override|escalate)\b", re.I)
_EMERGENCY = re.compile(r"\bemergency fund\b|\bhow much (?:should|do) i save\b", re.I)


def firm_decision(message: str) -> bool:
    """'Should we increase allocation...': a governance review under the policy pack, not the Board."""
    text = message or ""
    return bool(_FIRM.search(text) and (_DECIDE.search(text) or _FIRM_ACT.search(text))
                and not re.search(r"\b(?:i|my|me)\b", text, re.I))


def personal_decision(message: str) -> bool:
    """A lump-sum decision about the user's OWN money (B-01): Board, even when it also asks for a policy check."""
    text = message or ""
    return classify(text) == "board" and bool(re.search(r"\b(?:i|i'm|i've|my|me)\b", text, re.I))


def classify(message: str) -> str:
    """'board' | 'not_board' | 'unsure' (the planner decides)."""
    text = (message or "").strip()
    if not text:
        return "unsure"
    if firm_decision(text):
        return "not_board"          # a firm decision: governance review, never an automated investment plan
    if _REBALANCE.search(text) or _EMERGENCY.search(text):
        return "not_board"
    if _MONTHLY.search(text):
        return "not_board"          # savings plans are answered in chat (Financial Planning)
    # A calculation with a stated rate, or a scheme with yearly deposits (PPF / FD / RD), is the calculator's job
    # (gold cov-ppf: "PPF maturity if I invest 1.5 lakh a year for 15 years at 7.1%" went to the Board).
    if re.search(r"\bat \d+(?:\.\d+)?\s*%|\b(?:a|per|every) year\b|\bannually\b|\byearly\b|\b(?:ppf|fd|rd|fixed deposit|recurring deposit|"
                 r"emi|loan|maturity|cagr)\b", text, re.I):
        return "not_board"
    if _LUMP.search(text) and _DECIDE.search(text):
        return "board"
    if _LUMP.search(text) and re.search(r"\bfor \d+\s*(?:years?|yrs?)\b", text, re.I) and (
            re.search(r":", text) or re.search(r"\b(?:balanced|careful|conservative|bold|aggressive)\b", text, re.I)):
        return "board"              # "₹15 lakh for 7 years, balanced: Infosys, HCL Tech, Wipro"
    return "unsure"
