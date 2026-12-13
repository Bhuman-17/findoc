"""Fast, fixed-code answer to "Compare Infosys and Wipro on revenue growth and operating margin for the latest
fiscal year" (golden C02: the research agent took 35 s, mixed quarterly guidance into an annual question and
showed no comparison card).

Two named listed companies + fundamentals wording -> latest fiscal-year figures from public filings data (the same
source as the Compare companies page), one sentence per requested measure, which is stronger, a comparison card
and one source per company. Every number is copied from the data; nothing is estimated. Share-price questions
are not handled here (the quote lane and the price-history card cover them).
"""
from __future__ import annotations

import re
from typing import Optional

_CUE = re.compile(r"\b(?:compare|comparison|vs\.?|versus|better|stronger|weaker|against)\b", re.I)
_FUND = re.compile(r"\b(?:revenue|sales|top ?line|growth|margins?|profit\w*|earnings|roe|return on equity|p/?e|valuation|"
                   r"debt|leverage|fundamentals?|fiscal|fy\s?\d{0,4}|annual|financials?)\b", re.I)
_PRICE = re.compile(r"\b(?:share price|stock price|price chart|trading at|returns? over|chart)\b", re.I)

MEASURES = [  # key, label, unit, higher_is_better, words that ask for it
    ("revenue_growth_pct", "revenue growth", "%", True, r"revenue|sales|top ?line|growth"),
    ("operating_margin_pct", "operating margin", "%", True, r"operating margin|ebit|margin"),
    ("net_margin_pct", "net margin", "%", True, r"net margin|profit margin|net profit"),
    ("roe_pct", "return on equity", "%", True, r"roe|return on equity"),
    ("pe", "P/E", "x", False, r"p/?e|valuation|price to earnings"),
    ("debt_to_equity", "debt to equity", "x", False, r"debt|leverage"),
]


def asks(message: str) -> bool:
    text = message or ""
    return bool(_CUE.search(text) and _FUND.search(text) and not _PRICE.search(text))


def _fy(as_of: Optional[str]) -> Optional[str]:
    m = re.match(r"(\d{4})-(\d{2})", str(as_of or ""))
    if not m:
        return None
    year, month = int(m.group(1)), int(m.group(2))
    return f"FY{year if month <= 3 else year + 1}"


def _fmt(v: float, unit: str) -> str:
    return f"{v:.1f}%" if unit == "%" else f"{v:.2f}x"


def build(message: str) -> Optional[dict]:
    if not asks(message):
        return None
    from app.data import nse_catalog
    from app.services.compare_companies import profile_from_name
    symbols = [s for s in nse_catalog.find_in_text(message) if (nse_catalog.info(s) or {}).get("asset_type") == "Stock"]
    if len(symbols) != 2:
        return None
    a, b = (profile_from_name(s) for s in symbols)
    if not (a.get("available") and b.get("available") and a.get("fundamentals_ok") and b.get("fundamentals_ok")):
        return None                                     # the research agent explains what is missing
    wanted = [m for m in MEASURES if re.search(r"\b(?:" + m[4] + r")\b", message, re.I)] or MEASURES[:4]
    rows, sentences, wins = [], [], {a["name"]: 0, b["name"]: 0}
    for key, label, unit, higher, _ in wanted:
        va, vb = a["metrics"].get(key), b["metrics"].get(key)
        if va is None or vb is None:
            continue
        better = None if va == vb else (a["name"] if (va > vb) == higher else b["name"])
        if better:
            wins[better] += 1
        rows.append({"label": label[:1].upper() + label[1:], "a": round(va, 2), "b": round(vb, 2), "unit": unit,
                     "better": "a" if better == a["name"] else "b" if better == b["name"] else None,
                     "higher_is_better": higher})
        sentences.append(f"{label}: {a['name']} {_fmt(va, unit)} vs {b['name']} {_fmt(vb, unit)}"
                         + (f" ({better} {'higher' if higher else 'lower'})" if better else ""))
    if not rows:
        return None
    fy_a, fy_b = _fy(a.get("as_of")), _fy(b.get("as_of"))
    period = fy_a if fy_a == fy_b else f"{a['name']} {fy_a or 'latest year'}, {b['name']} {fy_b or 'latest year'}"
    lead = max(wins, key=wins.get)
    tie = wins[a["name"]] == wins[b["name"]]
    answer = (f"For the latest fiscal year ({period}), " + "; ".join(sentences) + " [F1][F2]. "
              + ("Neither is clearly stronger on these measures." if tie else
                 f"{lead} is stronger on {wins[lead]} of {len(rows)} of these measures.")
              + " Figures are annual consolidated numbers from company filings, not quarterly guidance.")
    card = {"type": "comparison", "variant": "fundamentals", "title": f"{a['name']} vs {b['name']} · {period}",
            "names": [a["name"], b["name"]], "metrics": rows, "period": period,
            "note": "Annual consolidated figures as filed; P/E and debt use the latest provider values."}
    citations = [{"citation_id": f"F{i}", "source_type": "MCP", "title": f"{p['name']} annual figures · {p.get('source') or 'public filings data'}",
                  "excerpt": "; ".join(f"{r['label']} {_fmt(r['a' if i == 1 else 'b'], r['unit'])}" for r in rows) + f" ({_fy(p.get('as_of')) or 'latest year'})",
                  "source_ref": p.get("source_url")} for i, p in enumerate((a, b), 1)]
    return {"ok": True, "answer": answer, "cards": [card], "citations": citations,
            "followups": [f"Compare {a['name']} and {b['name']} share prices", f"What are the biggest risks for {lead}?",
                          f"Open a full comparison of {a['name']} and {b['name']}"]}
