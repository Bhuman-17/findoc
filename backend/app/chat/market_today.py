"""'How is the market today?' answered from the market overview (indices, sectors, catalog movers).

Says plainly when the market is closed (NSE/BSE trade 9:15–15:30 IST on weekdays) and then reports
the last session. Every number comes from app.data.market_overview, which validates each symbol and
drops (never estimates) one that fails. Pure formatting over that data, plus one call to fetch it.
"""
from __future__ import annotations

import re
from typing import Optional

_ASK = re.compile(
    r"\b(?:how(?:'s|\s+is|\s+are|\s+was|\s+did)?\s+(?:the\s+)?(?:indian\s+|stock\s+|share\s+|equity\s+)*markets?\b"
    r"(?:\s+(?:doing|performing|looking|faring|moving|going))?(?:\s+(?:today|now|right now|this morning|this afternoon))?"
    r"|(?:stock\s+|share\s+)?market\s+(?:today|update|summary|overview|wrap|status|now)"
    r"|how\s+did\s+(?:the\s+)?(?:markets?|sensex|nifty)\s+(?:do|close|end|finish)"
    r"|is\s+the\s+(?:stock\s+|share\s+)?market\s+(?:open|closed|up|down)"
    r"|what(?:'s|\s+is)\s+(?:happening\s+in\s+)?the\s+market\s+(?:today|now))\b", re.I)
_NOT = re.compile(r"\b(?:should i|buy|sell|invest|news|why|crash|predict|forecast|tomorrow|next week|explain|what is a)\b", re.I)


def asks(message: str) -> bool:
    first = (message or "").split("\n")[0]
    return bool(_ASK.search(first)) and not _NOT.search(first) and len(first.split()) <= 14


def _sign(pct: float) -> str:
    return f"{'up' if pct >= 0 else 'down'} {abs(pct):.2f}%"


def build(data: Optional[dict] = None) -> dict:
    if data is None:
        from app.data.market_overview import overview
        data = overview()
    indices = data.get("indices") or []
    if not indices:
        return {"ok": False, "answer": "I couldn't get index data from the public source right now, so I can't say how the "
                                       "market is doing. Please try again in a few minutes.",
                "cards": [], "citations": [], "followups": []}
    is_open = bool(data.get("market_open"))
    stamp = str(data.get("as_of") or "")
    time_ist = stamp[11:16] if len(stamp) >= 16 else ""
    lines = []
    if is_open:
        lines.append(f"**The market is open**{f' (as of {time_ist} IST, prices delayed)' if time_ist else ''}. [M1]")
    else:
        lines.append("**The market is closed right now.** NSE and BSE trade 9:15 am to 3:30 pm IST on weekdays, so these "
                     "are the latest session's figures. [M1]")
    lines.append("")
    for i in indices:
        unit = "" if i["label"] == "India VIX" else " points"
        lines.append(f"- **{i['label']}:** {i['price']:,.2f}{unit}, {_sign(i['change_pct'])}")
    sectors = sorted(data.get("sectors") or [], key=lambda s: s["change_pct"], reverse=True)
    if len(sectors) >= 2:
        lines.append("")
        lines.append(f"**Sectors:** strongest {sectors[0]['label']} ({_sign(sectors[0]['change_pct'])}), "
                     f"weakest {sectors[-1]['label']} ({_sign(sectors[-1]['change_pct'])}).")
    gainers, losers = data.get("gainers") or [], data.get("losers") or []
    if gainers or losers:
        lines.append("")
        parts = []
        if gainers:
            parts.append("top gainers " + ", ".join(f"{g['name']} ({_sign(g['change_pct'])})" for g in gainers))
        if losers:
            parts.append("top losers " + ", ".join(f"{g['name']} ({_sign(g['change_pct'])})" for g in losers))
        lines.append("Among the large companies FinDoc tracks: " + "; ".join(parts) + ".")
    lines.append("")
    lines.append("This is a market summary, not investment advice.")
    card = {"type": "market", "market_open": is_open, "as_of": data.get("as_of"), "source": data.get("source"),
            "indices": [{k: i.get(k) for k in ("label", "symbol", "price", "change_pct", "intraday")} for i in indices],
            "sectors": [{k: s.get(k) for k in ("label", "symbol", "price", "change_pct")} for s in sectors],
            "gainers": [{k: g.get(k) for k in ("name", "symbol", "price", "change_pct")} for g in gainers],
            "losers": [{k: g.get(k) for k in ("name", "symbol", "price", "change_pct")} for g in losers],
            "citation_id": "M1"}
    citation = {"citation_id": "M1", "source_type": "MCP", "title": "Market overview · Yahoo Finance public chart data",
                "excerpt": f"{len(indices)} indices, {len(sectors)} sectors, {len(gainers) + len(losers)} movers; as of {stamp}",
                "source_ref": "https://finance.yahoo.com/quote/%5ENSEI/"}
    return {"ok": True, "answer": "\n".join(lines), "cards": [card], "citations": [citation],
            "followups": ["Nifty 50 chart for the last month", "Why is the market moving today?", "Compare Nifty IT with Nifty Bank"]}
