"""Fixed-code answer to "Review my portfolio: 40% Reliance, 25% HDFC Bank, 20% Infosys, 15% cash. Is it too
concentrated?" (golden P01: the model answered generally, without the 10% single-issuer limit or a review note).

Weights typed in the question -> each holding checked against FinDoc's reference policy (Investment Strategy &
Portfolio Allocation Guide p.1: 10% per issuer, 5% for a high-risk portfolio), sector mix from the NSE catalog,
the policy page cited, and a human-review note when a limit is exceeded (the policy requires it). A research view:
no buy/sell instruction. The Portfolio check-up page and the Investment Board are offered for the full picture.
"""
from __future__ import annotations

import re
from typing import Optional

_CUE = re.compile(r"\b(?:review|concentrat\w*|diversif\w*|too much|risky|balanced|healthy|overweight|spread)\b", re.I)
_PAIR_A = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:in\s+|of\s+)?([A-Za-z][A-Za-z&.'\- ]{1,40}?)(?=\s*(?:,|;|\.|\band\b|$))", re.I)
_PAIR_B = re.compile(r"([A-Za-z][A-Za-z&.'\- ]{1,40}?)\s*(?:[:=-]|\bat\b)?\s*(\d{1,3}(?:\.\d+)?)\s*%", re.I)
_CASH = re.compile(r"^(?:cash|liquid\w*|fd|fixed deposits?|savings?|money market)$", re.I)


def _holdings(message: str) -> list[tuple[str, float]]:
    text = re.sub(r"^.*?(?:portfolio|holdings?)\s*[:\-]\s*", "", message, flags=re.I)
    pairs = [(n.strip(), float(w)) for w, n in _PAIR_A.findall(text)]
    if len(pairs) < 2:
        pairs = [(n.strip(), float(w)) for n, w in _PAIR_B.findall(text)]
    cleaned = []
    for name, w in pairs:
        name = re.sub(r"^(?:and|in|of)\s+", "", name, flags=re.I).strip(" .")
        if name and 0 < w <= 100:
            cleaned.append((name, w))
    return cleaned


def asks(message: str) -> bool:
    return bool(_CUE.search(message or "")) and len(_holdings(message or "")) >= 2


def _policy_citation() -> Optional[dict]:
    try:
        from app.services.policy_rules import reference
        source = reference('single_issuer')
        if not source:
            return None
        text = source.text
        i = max(0, text.find(source.statement))
        return {"citation_id": "S1", "source_type": "DOCUMENT", "title": source.title, "page_number": source.page_number,
                "document_id": source.document_id, "source_ref": source.chunk_uid, "excerpt": text[i:i + 400] or text[:400]}
    except Exception:
        return None


def build(message: str) -> Optional[dict]:
    if not asks(message):
        return None
    from app.data import nse_catalog
    rows = []
    for name, w in _holdings(message):
        if _CASH.match(name):
            rows.append({"label": "Cash", "weight": w, "sector": "Cash", "stock": False})
            continue
        entry = nse_catalog.resolve(name)
        rows.append({"label": entry["name"] if entry else name, "weight": w, "sector": entry["sector"] if entry else "Other",
                     "stock": bool(entry and entry["asset_type"] == "Stock")})
    total = sum(r["weight"] for r in rows)
    if not rows or not (95 <= total <= 105):
        return None                                        # weights that do not add up: the agent asks
    high = bool(re.search(r"\bhigh[- ]risk\b", message, re.I))
    limit = 5.0 if high else 10.0
    over = sorted((r for r in rows if r["stock"] and r["weight"] > limit), key=lambda r: -r["weight"])
    by_sector: dict[str, float] = {}
    for r in rows:
        by_sector[r["sector"]] = by_sector.get(r["sector"], 0.0) + r["weight"]
    mix = ", ".join(f"{s} {w:g}%" for s, w in sorted(by_sector.items(), key=lambda kv: -kv[1]))
    cite = _policy_citation()
    ref = " [S1]" if cite else ""
    label = cite["title"] if cite else "the reference investment policy"
    if cite and cite.get("page_number") is not None:
        label += f" (p.{cite['page_number']})"
    if over:
        names = ", ".join(f"{r['label']} {r['weight']:g}%" for r in over)
        answer = (f"Yes, it is concentrated: {names} — each is above the {limit:g}% single-issuer limit in "
                  f"{label}{ref}, so this needs a human review "
                  f"before any change. Your mix by sector: {mix}. "
                  f"Spreading the money over more companies and sectors would bring each holding nearer the limit; "
                  "this is a research view, not a buy or sell instruction. Run a full Portfolio check-up for the charts "
                  "and history, or ask the Investment Board for a rebalance plan.")
    else:
        answer = (f"No single company is above the {limit:g}% single-issuer limit in "
                  f"{label}{ref}. Your mix by sector: {mix}. "
                  "Run a full Portfolio check-up for risk, history and the policy table.")
    handoff = ({"required": True, "status": "human_review_required",
                "reason": f"{len(over)} holding(s) above the {limit:g}% single-issuer limit ({label})."}
               if over else None)
    return {"ok": True, "answer": answer, "cards": [], "citations": [cite] if cite else [], "handoff": handoff,
            "followups": ["Open a full Portfolio check-up", "Ask the Investment Board for a rebalance plan",
                          "What does a 10% single-issuer limit mean?"]}
