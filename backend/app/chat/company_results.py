"""Company results answered from the user's OWN uploaded result filing, with page numbers.

"Show Reliance's quarterly results" -> revenue, net profit and EBITDA margin by quarter from the
filing (app.data.quarterly_results, owner-scoped), a quarter table, change vs the previous quarter
and the same quarter a year earlier. No owned filing for that company -> None (the normal research
route answers from dated public sources instead). Numbers are the filing's reported values.
"""
from __future__ import annotations

import re
from typing import Optional

_ASK = re.compile(r"\b(?:quarterly|quarter|q[1-4])\b.{0,30}\b(?:results?|numbers|revenue|profit|earnings|performance)\b|"
                  r"\b(?:results?|earnings)\b.{0,25}\b(?:quarter|quarterly|q[1-4]|filing)\b|"
                  r"\bperform(?:ed|ance)?\b.{0,20}\b(?:q[1-4]|quarter|fy\s*'?\d{2,4})\b|"
                  r"\bresults? (?:from|in) my (?:filing|upload|report)\b", re.I)


def asks(message: str) -> bool:
    return bool(_ASK.search((message or "").split("\n")[0]))


def _match(label: str, message: str) -> bool:
    from app.services import chat_agent
    first = (message or "").split("\n")[0]
    names = chat_agent.named_companies(first)
    low = (label or "").lower()
    if any(n.split()[0].lower() in low for n in names):
        return True
    return bool(re.search(r"\bmy (?:filing|upload|uploaded|results? filing|report)\b", first, re.I)) and not names


def _pct(a: Optional[float], b: Optional[float]) -> Optional[float]:
    return round((b - a) / abs(a) * 100, 1) if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a else None


def _cr(v: Optional[float]) -> str:
    if not isinstance(v, (int, float)):
        return "—"
    from app.finance.calculators import inr
    return f"₹{inr(v)} cr"


def build(message: str, owned: list[tuple[str, str]], owner_sub: str) -> Optional[dict]:
    """owned = [(document_uid, label)] for the signed-in user. None when no owned filing matches."""
    candidates = [uid for uid, label in owned if _match(label, message)][:5]
    if not candidates:
        return None
    from app.data.quarterly_results import quarterly_results
    found = quarterly_results(candidates, owner_sub)
    if not found:
        return None
    res = found[0]
    quarters = res["quarters"]
    company = res.get("document") or "the company"
    citations, page_ids = [], {}

    def cite(page) -> str:
        if page is None:
            return ""
        if page not in page_ids:
            page_ids[page] = f"D{len(page_ids) + 1}"
            citations.append({"citation_id": page_ids[page], "source_type": "DOCUMENT", "title": f"{company} results filing",
                              "page_number": int(page), "document_id": res["document_id"],
                              "excerpt": f"Reported quarterly figures, page {page}"})
        return f"[{page_ids[page]}]"

    last = quarters[-1]
    prev = quarters[-2] if len(quarters) > 1 else None
    year_ago = next((q for q in quarters if q["period"].split()[0] == last["period"].split()[0]
                     and q["period"] != last["period"]), None)
    lines = [f"**{company}: {last['period']} results from your filing** {cite(last['pages'].get('revenue'))}", ""]
    if "revenue_cr" in last:
        bits = [f"Revenue {_cr(last['revenue_cr'])}"]
        if year_ago and _pct(year_ago.get("revenue_cr"), last["revenue_cr"]) is not None:
            bits.append(f"{_pct(year_ago.get('revenue_cr'), last['revenue_cr']):+.1f}% vs {year_ago['period']}")
        if prev and prev is not year_ago and _pct(prev.get("revenue_cr"), last["revenue_cr"]) is not None:
            bits.append(f"{_pct(prev.get('revenue_cr'), last['revenue_cr']):+.1f}% vs {prev['period']}")
        lines.append("- " + ", ".join(bits))
    if "net_profit_cr" in last:
        bits = [f"Net profit {_cr(last['net_profit_cr'])} {cite(last['pages'].get('net_profit'))}".strip()]
        if year_ago and _pct(year_ago.get("net_profit_cr"), last["net_profit_cr"]) is not None:
            bits.append(f"{_pct(year_ago.get('net_profit_cr'), last['net_profit_cr']):+.1f}% vs {year_ago['period']}")
        lines.append("- " + ", ".join(bits))
    if "ebitda_margin" in last:
        lines.append(f"- EBITDA margin {last['ebitda_margin']:.1f}% {cite(last['pages'].get('ebitda_margin'))}".rstrip())
    lines += ["", "| Quarter | Revenue | Net profit | EBITDA margin |", "|---|---|---|---|"]
    for q in quarters:
        margin = f"{q['ebitda_margin']:.1f}%" if "ebitda_margin" in q else "—"
        lines.append(f"| {q['period']} | {_cr(q.get('revenue_cr'))} | {_cr(q.get('net_profit_cr'))} | {margin} |")
    for q in quarters:
        for page in q["pages"].values():
            cite(page)
    lines += ["", "Figures are consolidated, as reported in the filing (₹ crore). A quarter or value the filing does not "
                  "report is shown as —."]
    card = {"type": "results", "company": company, "unit": "₹ crore", "document_id": res["document_id"],
            "quarters": quarters, "citation_ids": [c["citation_id"] for c in citations]}
    return {"ok": True, "answer": "\n".join(lines), "cards": [card], "citations": citations,
            "followups": [f"Latest news on {company}", f"What drove {company}'s profit in {last['period']}?"]}
