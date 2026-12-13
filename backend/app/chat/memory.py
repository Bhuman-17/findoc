"""Per-chat memory: what this conversation is about, so follow-ups keep their subject.

State is stored in the database on every assistant message (payload["chat_state"]) and read back
from the newest one, so it survives reloads and reopening an old chat. It only ever comes from the
caller's own conversation (ConversationService.messages checks the owner).

state = {
  "subjects": [{"kind": "index"|"stock"|"commodity"|"fx"|"fund", "symbol": "^BSESN", "label": "Sensex"}],
  "period": {"id": "6M", "days": 183} | None,
  "route": "SERIES" | "HYBRID" | ...,  "tool": "series" | "market_data" | ...,
  "numbers": [{"label": "Sensex close 12 Nov 2026", "value": 81234.5, "unit": "points"}],
  "summary": "Earlier: Sensex chart; Sensex 6M daily closes; ...",   # rolling, deterministic
  "turns": 7,
}
Pure functions except `state_of` (reads a message list it is given).
"""
from __future__ import annotations

import re
from typing import Optional

from app.data import instruments

MAX_SUMMARY = 600

_NUM = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "twelve": 12}
_UNIT_DAYS = {"d": 1, "day": 1, "w": 7, "week": 7, "m": 30.5, "month": 30.5, "y": 365.25, "year": 365.25}
_PERIOD = re.compile(_NUM + r"[\s-]*(days?|weeks?|months?|years?|yrs?|mo|[dwmy])\b", re.I)
_LAST_UNIT = re.compile(r"\b(?:last|past|previous|this|one)\s+(day|week|month|quarter|year)\b", re.I)
_YTD = re.compile(r"\b(?:ytd|year[- ]to[- ]date|since (?:january|jan|the start of (?:the|this) year))\b", re.I)


def parse_period(text: str) -> Optional[dict]:
    """'since past 6 months' -> 6M (183 days); 'last 1 year' / 'last year' -> 1Y; '3y' -> 3Y; YTD."""
    t = text or ""
    if _YTD.search(t):
        from datetime import date
        today = date.today()
        return {"id": "YTD", "days": max(7, (today - date(today.year, 1, 1)).days + 1)}
    m = _PERIOD.search(t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _WORDS[m.group(1).lower()]
        unit = m.group(2).lower().rstrip("s")
        unit = {"yr": "y", "mo": "m"}.get(unit, unit)
        key = unit[0]
        if n <= 0:
            return None
        days = round(n * _UNIT_DAYS[unit if unit in _UNIT_DAYS else key])
        return {"id": f"{n}{key.upper()}", "days": min(max(days, 7), 3660)}
    m = _LAST_UNIT.search(t)
    if m:
        unit = m.group(1).lower()
        return {"day": {"id": "1W", "days": 7}, "week": {"id": "1W", "days": 7}, "month": {"id": "1M", "days": 31},
                "quarter": {"id": "3M", "days": 92}, "year": {"id": "1Y", "days": 366}}[unit]
    return None


def subjects_in(text: str) -> list[dict]:
    """Instruments and listed companies the text names, in order (at most 3)."""
    first = (text or "").split("\n")[0]
    found: list[tuple[int, dict]] = []
    low = first.lower()
    # Reuse the existing deterministic scheme-name parser. It never downloads NAVs.
    from app.investment.extended import fund_names
    funds = fund_names(first)
    for name in funds:
        found.append((max(0, low.find(name.lower())), {'kind':'fund', 'symbol':'fund:'+name.casefold(), 'label':name}))
    for sym in instruments.resolve(first):
        info = instruments.describe(sym)
        pos = min((low.find(a) for a, s in instruments._ALIASES if s == sym and a in low), default=0)
        if any(name.lower() in low and info['label'].lower() in name.lower() for name in funds):continue
        found.append((pos, {"kind": info["kind"], "symbol": sym, "label": info["label"]}))
    try:
        from app.services import chat_agent
        names = chat_agent.named_companies(first)
        chat_agent._company_index()
        for name in names:
            symbol = chat_agent._SYMBOL_OF.get(name)
            if symbol and not any(s["symbol"] == symbol for _, s in found):
                pos = low.find(name.split()[0].lower())
                found.append((pos if pos >= 0 else 99, {"kind": "stock", "symbol": symbol, "label": name}))
        if not names:
            for ticker in chat_agent.listed_tickers(first) or _bare_tickers(first):
                found.append((first.find(ticker), {"kind": "stock", "symbol": ticker, "label": ticker}))
    except Exception:
        pass
    # Instrument aliases that are also inside a company name ("Tata Power" is not crude) are dropped.
    found.sort(key=lambda kv: kv[0])
    out: list[dict] = []
    for _, s in found:
        if s["symbol"] not in {o["symbol"] for o in out}:
            out.append(s)
    return out[:3]


_TICKERISH = re.compile(r"(?<![\w$.^])([A-Z][A-Z0-9&]{2,11})(?!\w)")


def _bare_tickers(first: str) -> list[str]:
    """Uppercase tickers in a data request even without a stock cue ('TMPV closing figures')."""
    if not DATA_CUE.search(first):
        return []
    from app.services.chat_agent import _NOT_TICKERS
    return [t for t in _TICKERISH.findall(first) if t not in _NOT_TICKERS][:2]


# ---- state ---------------------------------------------------------------------------------------

def state_of(messages: Optional[list]) -> dict:
    """Newest saved chat state in this conversation's messages ({} when none)."""
    for row in reversed(messages or []):
        payload = row.get("payload") if isinstance(row, dict) else None
        if isinstance(payload, dict) and isinstance(payload.get("chat_state"), dict):
            return payload["chat_state"]
    return {}


def _numbers(payload: dict) -> list[dict]:
    out = []
    for card in (payload or {}).get("cards") or []:
        if not isinstance(card, dict):
            continue
        if card.get("type") == "series":
            for item in card.get("items") or []:
                pts = item.get("points") or []
                if pts:
                    out.append({"label": f"{item.get('label')} close {pts[-1]['date']}", "value": pts[-1]["close"],
                                "unit": item.get("unit")})
        elif card.get("type") == "quote" and isinstance(card.get("price"), (int, float)):
            out.append({"label": f"{card.get('name')} price {card.get('as_of') or ''}".strip(), "value": card["price"],
                        "unit": card.get("unit")})
    return out[:6]


def next_state(prev: Optional[dict], user_message: str, payload: Optional[dict], route: Optional[str]) -> dict:
    """State after an answer: own subjects/period replace the old ones, otherwise they are inherited."""
    prev = prev or {}
    payload = payload if isinstance(payload, dict) else {}
    resolved = (payload.get("audit") or {}).get("memory") or {}
    from app.services.chat_agent import is_small_talk
    greeting=is_small_talk(user_message)
    subjects = resolved.get("subjects") or subjects_in(user_message) or prev.get("subjects") or []
    period = resolved.get("period") or parse_period(user_message) or prev.get("period")
    tools = ((payload.get("audit") or {}).get("front_door") or {}).get("tools") or []
    tool = resolved.get("tool") or (tools[0] if tools else None) or (route or "").lower() or prev.get("tool")
    if greeting:tool=prev.get('tool') or tool
    changed={s.get('symbol') for s in subjects}!={s.get('symbol') for s in prev.get('subjects') or []}
    line = re.sub(r"\s+", " ", (user_message or "").strip())[:90]
    summary = ((prev.get("summary") + "; ") if prev.get("summary") else "Earlier: ") + line
    if len(summary) > MAX_SUMMARY:
        summary = "Earlier: …" + summary[-(MAX_SUMMARY - 10):]
    return {"subjects": subjects[:3], "period": period, "route": route, "tool": tool,
            "last_question":prev.get('last_question') if greeting and prev.get('last_question') else ((payload.get('audit') or {}).get('conversation_context') or {}).get('subject') or user_message,
            "last_answer_type":prev.get('last_answer_type') if greeting else (payload.get('audit') or {}).get('research_kind') or ((payload.get('audit') or {}).get('agent') or {}).get('answer_kind') or route,
            "last_document_scope":prev.get('last_document_scope',[]) if greeting else (payload.get('audit') or {}).get('document_scope',[]),
            "numbers": _numbers(payload) or ([] if changed else prev.get("numbers") or []), "summary": summary,
            "turns": int(prev.get("turns") or 0) + 1}


# ---- resolving a new message ---------------------------------------------------------------------

DATA_CUE = re.compile(r"\b(?:charts?|graphs?|plot|progress|trend\w*|clos(?:e|es|ing)(?: (?:figures?|prices?|values?|levels?))?|"
                      r"history|historical|performance|perform(?:ed)?|movement|moved|ups and downs|daily (?:figures|values|prices)|"
                      r"price (?:history|movement)|levels?|returns? (?:over|since|in the)|table|tabular|csv|data|figures|"
                      # "how did it do over the last year?" / "how has TCS done" (golden-50 M02, 2026-11-13)
                      r"how (?:did|has|have) (?:it|they|this|that|\w+(?: \w+)?) (?:do|done|fare|fared))\b", re.I)
_OTHER_INTENT = re.compile(r"\b(?:why|news|explain|meaning|what is|what are|should i|buy|sell|invest|tax|emi|sip|"
                           r"results|earnings|profit|revenue|dividend|forecast|predict|target|"
                           # Reporting metrics and fiscal periods mean the company's results, not a price chart.
                           r"margins?|ebitda|ebit|turnover|sales|segments?|guidance|"
                           r"q[1-4]\s*'?(?:fy)?\s*'?\d{2,4}|fy\s*'?\d{2,4}|h[12]\s*fy\s*'?\d{2,4})\b", re.I)
_FOLLOW = re.compile(r"^\s*(?:and|also|what about|how about|same for|now|then|ok(?:ay)?|plus|show|give|make|for)\b|"
                     r"\b(?:it|that|this|them|those|the same|instead|too)\b", re.I)
_COMPARE = re.compile(r"\b(?:compare|vs\.?|versus|against|relative to|with)\b", re.I)
_SERIES_KINDS = {"index", "stock", "commodity", "fx"}


def resolve(message: str, state: Optional[dict]) -> dict:
    """{subjects, period, inherited_subject, inherited_period, series} for a new message.

    `series` is True when this is a clear data request (chart / closes / trend / history) about a
    known index, stock, commodity or FX pair, or a short follow-up to such an answer that only
    changes the subject or the period ("What about Nifty?", "and the last 1 year?")."""
    state = state or {}
    first = (message or "").split("\n")[0]
    own = subjects_in(first)
    period = parse_period(first)
    prev_subjects = [s for s in state.get("subjects") or [] if isinstance(s, dict)]
    short = len(first.split()) <= 12
    inherited_subject = not own and bool(prev_subjects) and (bool(period) or bool(DATA_CUE.search(first)) or bool(_FOLLOW.search(first)))
    subjects = own or (prev_subjects if inherited_subject else [])
    # "compare it with Nifty": the earlier subject plus the new one.
    if own and prev_subjects and _COMPARE.search(first) and re.search(r"\b(?:it|that|this|them)\b", first, re.I):
        subjects = (prev_subjects[:1] + [s for s in own if s["symbol"] != prev_subjects[0]["symbol"]])[:3]
    inherited_period = period is None and bool(state.get("period")) and bool(subjects) and (inherited_subject or short)
    if inherited_period:
        period = state["period"]
    was_series = state.get("tool") == "series"
    chartable = bool(subjects) and all(s.get("kind") in _SERIES_KINDS for s in subjects)
    asks_data = bool(DATA_CUE.search(first)) and not _OTHER_INTENT.search(first)
    follow_up = was_series and short and not _OTHER_INTENT.search(first) and (bool(own) or bool(parse_period(first)) or bool(_FOLLOW.search(first)))
    return {"subjects": subjects, "period": period, "inherited_subject": inherited_subject,
            "inherited_period": inherited_period, "series": chartable and (asks_data or follow_up)}


_PRICE_DATA = re.compile(r"\b(?:clos(?:e|es|ing)|progress|price (?:history|chart|trend)|index|indices|market chart|"
                         r"daily (?:figures|values|prices)|ups and downs)\b", re.I)
_DOC_WORDS = re.compile(r"\b(?:report|revenue|profit|margin|statement|document|file|metric|kpi|ebit\w*|cash flow|"
                        r"portfolio|fund|nav|sip|emi)\b", re.I)


def clarify_choices(message: str, state: Optional[dict]) -> Optional[list[str]]:
    """A price-data request whose subject is truly unknown (none named, none remembered) gets one
    question with chips, never a guess. Returns the chip texts, or None when no question is needed."""
    first = (message or "").split("\n")[0]
    r = resolve(first, state)
    if r["subjects"] or not _PRICE_DATA.search(first) or _DOC_WORDS.search(first) or _OTHER_INTENT.search(first):
        return None
    period = r["period"] or DEFAULT_CLARIFY_PERIOD
    words = {"YTD": "since the start of the year"}.get(period["id"]) or _period_words(period["id"])
    return [f"{name} daily closes {words}" for name in ("Sensex", "Nifty 50", "Bank Nifty", "Gold")]


DEFAULT_CLARIFY_PERIOD = {"id": "1M", "days": 31}


def _period_words(pid: str) -> str:
    n, unit = pid[:-1], {"D": "day", "W": "week", "M": "month", "Y": "year"}.get(pid[-1:], "month")
    return f"for the last {unit}" if n == "1" else f"for the last {n} {unit}s"


def context_line(message: str, state: Optional[dict]) -> str:
    """'(Context: …)' for planners and composers when a follow-up names no subject of its own."""
    state = state or {}
    r = resolve(message, state)
    parts = []
    if r["inherited_subject"] and r["subjects"]:
        parts.append("this chat is about " + ", ".join(f"{s['label']} ({s['symbol']})" for s in r["subjects"]))
    if r["inherited_period"] and r["period"]:
        parts.append(f"period {r['period']['id']}")
    if state.get("summary") and int(state.get("turns") or 0) >= 6:
        parts.append(state["summary"][-300:])
    return f"(Context: {'; '.join(parts)})" if parts else ""
