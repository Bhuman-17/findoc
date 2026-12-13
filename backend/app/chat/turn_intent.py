"""Deterministic turn rules that keep one question on one lane (B-32, B-34, B-37, B-38). No model call.

- "Should I invest in / buy X?" is an investment decision: always the Investment Board, whichever planner
  lane a model would have picked (live: the same gold question went to three different lanes).
- "So shall I invest in it?" resolves "it" from the subject of the previous exchange in this conversation only.
- "What do I do now?" continues from the last answer, or asks one short question; it never jumps to the Board.
"""
from __future__ import annotations

import re

_INVEST = re.compile(
    r"\b(?:should|shall|can|could|would|do)\s+(?:i|we)\s+(?:still\s+|now\s+|really\s+)?(?:invest|buy|put\s+(?:my\s+)?money)\b"
    r"|\b(?:is\s+(?:it|this|now)\s+(?:a\s+)?(?:good|right|the\s+right|safe)\s+time\s+to\s+(?:invest|buy))\b"
    r"|\b(?:worth\s+(?:investing|buying))\b",
    re.I)
_PRONOUN = re.compile(r"\b(?:its|it|them)\b(?!\s+(?:report|document|file|pdf|page|chat|conversation|question|answer))"
                      r"|\b(?:that|this)(?:\s+(?:stock|share|fund|company|one|asset|commodity))?(?=\s*[?.!]*$)", re.I)
_VAGUE = re.compile(
    r"^(?:so|ok(?:ay)?|and|then|hmm+|well)?[\s,]*(?:what\s+(?:do|should|can|shall)\s+i\s+do(?:\s+(?:now|next|then|about\s+it))?"
    r"|now\s+what|what\s+now|what\s+next|what(?:'s|\s+is)\s+next|so\s+what\s+now|what\s+should\s+be\s+my\s+next\s+step"
    r"|what\s+are\s+my\s+options|any\s+suggestions?)\s*[?.!]*$",
    re.I)


_FORECAST = re.compile(
    r"\bwill\s+(?:the\s+)?[\w\s'&.-]{0,40}?\b(?:go\s+(?:up|down)|rise|fall|crash|increase|decrease|drop|climb|recover)\b"
    r"|\b(?:go|move)\s+up\s+or\s+down\b|\bup\s+or\s+down\b"
    r"|\b(?:predict(?:ion)?|forecast|price\s+target|target\s+price|outlook\s+for\s+next)\b"
    r"|\bwhere\s+will\s+[\w\s'&.-]{0,40}\bbe\b",
    re.I)


def forecast_question(message: str) -> str | None:
    """B-39: 'Will gold go up or down?' -> 'gold'. Only commodities get the deterministic no-prediction view."""
    text = message or ""
    if not _FORECAST.search(text):
        return None
    from app.investment.commodity import commodity_subject
    return commodity_subject(text)


def invest_decision(message: str) -> bool:
    """A personal buy/invest decision. Savings plans, calculations and firm governance stay off the Board."""
    text = message or ""
    if not _INVEST.search(text):
        return False
    from app.chat import board_intent
    return board_intent.classify(text) != "not_board"


def vague_followup(message: str) -> bool:
    return bool(_VAGUE.fullmatch((message or "").strip()))


def _subject_of(text: str) -> str | None:
    from app.investment.commodity import commodity_subject
    metal = commodity_subject(text)
    if metal:
        return metal
    try:
        from app.services.chat_agent import named_companies
        names = named_companies(text)
        if names:
            return names[0]
    except Exception:
        pass
    try:
        from app.chat.memory import subjects_in
        rows = subjects_in(text)
        if rows:
            return rows[0].get("label") or rows[0].get("symbol")
    except Exception:
        pass
    return None


def last_subject(history: list[dict] | None) -> str | None:
    """The subject of the most recent exchange that had one (the user's question, then the answer)."""
    rows = list(history or [])[-8:]
    for row in reversed(rows):
        if row.get("role") not in ("user", "assistant"):
            continue
        text = str(row.get("content") or "")
        if row.get("role") == "assistant":
            text = text[:400]
        subject = _subject_of(text)
        if subject:
            return subject
    return None


_LIVE_CUE = re.compile(r"\b(?:rate|price|quote|share|stock|trading|news|today|now|current|currently|latest|invest|buy|sell)\b", re.I)


def _last_answer_used_reports(history: list[dict] | None) -> bool:
    for row in reversed(list(history or [])[-8:]):
        if row.get("role") == "assistant":
            audit = ((row.get("payload") or {}).get("audit") or {})
            return bool(audit.get("document_scope"))
    return False


def resolve_reference(message: str, history: list[dict] | None) -> str | None:
    """'So shall I invest in it?' -> 'So shall I invest in gold?'. None when nothing needs resolving.

    After an answer from the user's own reports, "What is its revenue growth?" stays a report follow-up (the existing
    document follow-up keeps the report scope); only live-data questions ("What is its current rate?") are rewritten.
    """
    text = (message or "").strip()
    if not text or len(text.split()) > 14 or not _PRONOUN.search(text) or _subject_of(text):
        return None
    if _last_answer_used_reports(history) and not _LIVE_CUE.search(text):
        return None
    subject = last_subject(history)
    if not subject:
        return None
    return _PRONOUN.sub(lambda m: subject + "'s" if m.group(0).lower() == "its" else subject, text, count=1)
