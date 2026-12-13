"""Price-history answers: "Sensex progress chart", "daily closing figures since past 6 months".

A clear data request about a known index, stock, commodity or FX pair is answered straight away
with validated daily closes: a short summary, a chart + table card (date, close, % change) the UI
can download as CSV, and one citation per source. No clarifying questions, no made-up numbers:
a failed source says so and shows nothing.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

DEFAULT_PERIOD = {"id": "1M", "days": 31}
MAX_STOCK_DAYS = 740


def fetch(subject: dict, days: int) -> dict:
    if subject.get("kind") == "stock":
        from app.data.public_history import daily_closes
        got = daily_closes(subject["symbol"], min(int(days), MAX_STOCK_DAYS))
        if got.get("available"):
            got = {**got, "unit": "INR", "kind": "stock"}
        return got
    from app.data import instruments
    return instruments.history(subject["symbol"], days)


def _fmt(value: float, unit: str) -> str:
    if unit == "INR":
        return f"₹{value:,.2f}"
    if unit == "points":
        return f"{value:,.2f} points"
    if unit == "INR per USD":
        return f"₹{value:,.2f} per USD"
    if unit.startswith("USD per "):
        return f"${value:,.2f} {unit[4:]}"
    return f"{value:,.2f} {unit}".strip()


def _day(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day} {d.strftime('%b %Y')}"


def _pct(a: float, b: float) -> float:
    return (b - a) / a * 100 if a else 0.0


def _span_words(period: dict) -> str:
    pid = period.get("id", "")
    if pid == "YTD":
        return "since the start of the year"
    n, unit = pid[:-1], pid[-1:]
    word = {"D": "day", "W": "week", "M": "month", "Y": "year"}.get(unit, "")
    if not n.isdigit() or not word:
        return f"over the last {period.get('days')} days"
    return f"over the last {word}" if n == "1" else f"over the last {n} {word}s"


def build(subjects: list[dict], period: Optional[dict], *, inherited: bool = False) -> dict:
    """-> {ok, answer, cards, citations, followups, failed: [labels]}. Fetches each subject once."""
    period = period or DEFAULT_PERIOD
    days = int(period.get("days") or 31)
    items, citations, failed = [], [], []
    for subject in subjects[:3]:
        got = fetch(subject, days)
        if not got.get("available") or len(got.get("series") or []) < 2:
            failed.append({"label": subject.get("label") or subject.get("symbol"), "reason": got.get("reason")})
            continue
        cid = f"M{len(citations) + 1}"
        unit = got.get("unit") or "INR"
        label = subject.get("label") if subject.get("kind") != "stock" or subject.get("label") != subject.get("symbol") \
            else (got.get("entity") or subject["symbol"])
        if subject.get("kind") == "stock" and subject["symbol"] not in str(label):
            label = f"{label} ({subject['symbol']})"      # "Tata Consultancy Services (TCS)": the name people type
        items.append({"symbol": subject["symbol"], "label": label, "kind": got.get("kind") or subject.get("kind"),
                      "unit": unit, "points": got["series"], "source": got.get("source"), "url": got.get("url"),
                      "interval": got.get("interval", "daily"), "as_of": got.get("as_of"), "citation_id": cid})
        citations.append({"citation_id": cid, "source_type": "MCP",
                          "title": f"{label} daily closes · {got.get('source')}",
                          "excerpt": f"{len(got['series'])} {got.get('interval', 'daily')} closes, "
                                     f"{_day(got['series'][0]['date'])} to {_day(got['series'][-1]['date'])}",
                          "source_ref": got.get("url") or None})
    if not items:
        names = " and ".join(f["label"] for f in failed)
        reason = next((f["reason"] for f in failed if f.get("reason")), "")
        return {"ok": False, "answer": f"I couldn't get price history for {names} right now, so I'm not showing a chart. "
                                       f"{reason}".strip(), "cards": [], "citations": [], "followups": [], "failed": failed}
    span = _span_words(period)
    lines = []
    if len(items) == 1:
        it = items[0]
        pts = it["points"]
        first, last = pts[0], pts[-1]
        change = _pct(first["close"], last["close"])
        hi = max(pts, key=lambda p: p["close"])
        lo = min(pts, key=lambda p: p["close"])
        direction = "up" if change >= 0 else "down"
        lines.append(f"**{it['label']} closed at {_fmt(last['close'], it['unit'])} on {_day(last['date'])}**, "
                     f"{direction} {abs(change):.2f}% {span} (from {_fmt(first['close'], it['unit'])} on "
                     f"{_day(first['date'])}) [{it['citation_id']}].")
        lines.append("")
        lines.append(f"- **High:** {_fmt(hi['close'], it['unit'])} on {_day(hi['date'])}")
        lines.append(f"- **Low:** {_fmt(lo['close'], it['unit'])} on {_day(lo['date'])}")
        lines.append(f"- **Closes shown:** {len(pts)} {it['interval']} values")
    else:
        lines.append(f"**Change {span}:**")
        lines.append("")
        for it in items:
            pts = it["points"]
            change = _pct(pts[0]["close"], pts[-1]["close"])
            lines.append(f"- **{it['label']}:** {'+' if change >= 0 else '−'}{abs(change):.2f}% — "
                         f"{_fmt(pts[0]['close'], it['unit'])} on {_day(pts[0]['date'])} to "
                         f"{_fmt(pts[-1]['close'], it['unit'])} on {_day(pts[-1]['date'])} [{it['citation_id']}]")
    if any(it["kind"] == "commodity" for it in items):
        lines.append("")
        lines.append("Commodity prices are international futures in US dollars; Indian retail prices also include "
                     "import duty, GST and the rupee exchange rate.")
    if failed:
        lines.append("")
        lines.append("No history was available for " + " and ".join(f["label"] for f in failed) + " right now.")
    lines.append("")
    lines.append("The chart and full table are below; **Download CSV** saves the figures.")
    labels = [it["label"] for it in items]
    followups = []
    if period.get("id") != "1Y":
        followups.append("And the last 1 year?")
    if len(items) == 1 and items[0]["symbol"] != "^NSEI" and items[0]["kind"] == "index":
        followups.append("Compare it with Nifty 50")
    elif len(items) == 1 and items[0]["symbol"] != "^NSEI" and items[0]["kind"] == "stock":
        followups.append("Compare it with Nifty 50")
    followups.append(f"Why did {labels[0]} move like this?")
    card = {"type": "series", "title": " vs ".join(labels) + " · daily closes", "period": period,
            "compare": len(items) > 1, "items": items}
    return {"ok": True, "answer": "\n".join(lines), "cards": [card], "citations": citations,
            "followups": followups[:3], "failed": failed}
