"""Quarterly revenue / profit for company-results answers (design v2 p6), ONLY from the user's own
uploaded result filings, each value cited with its page. No filing means no chart: the caller
says which filing to upload. Values are reported figures, never estimated or filled in."""
from __future__ import annotations

import json
import re
from typing import Iterable

QUARTER = re.compile(r"^Q([1-4])\s*FY\s*(\d{2}|\d{4})$", re.I)
REVENUE = re.compile(r"^(?:total revenue|revenue from operations|revenue|total income|gross revenue)$", re.I)
PROFIT = re.compile(r"^(?:net (?:income|profit)|profit after tax|pat)\b", re.I)
MARGIN = re.compile(r"^ebitda margin$", re.I)
CRORE = 1e7
UPLOAD_HINT = ("Upload the company's quarterly results filing (the results PDF it files with the stock exchange) "
               "to see revenue and profit by quarter.")


def _period_key(period: str) -> tuple[int, int] | None:
    m = QUARTER.match(str(period or "").strip())
    if not m:
        return None
    year = int(m.group(2))
    return (year + 2000 if year < 100 else year, int(m.group(1)))


def _meta(row) -> dict:
    md = getattr(row, "metadata_json", None)
    if isinstance(md, str):
        try:
            md = json.loads(md)
        except ValueError:
            md = {}
    return md if isinstance(md, dict) else {}


def build_quarters(rows: Iterable, document_title: str = "") -> dict:
    """Metric rows of ONE filing -> {available, quarters: [{period, revenue_cr, net_profit_cr,
    ebitda_margin, pages}], unit}. Consolidated, company-level rows only; INR converted to crore."""
    quarters: dict[tuple[int, int], dict] = {}
    for r in rows:
        md = _meta(r)
        if md.get("scope") not in (None, "consolidated") or md.get("segment") not in (None, "company-level"):
            continue
        period = str(md.get("period") or "")
        key = _period_key(period)
        name = str(getattr(r, "metric_name", "") or "")
        value = getattr(r, "raw_value", None)
        if key is None or not isinstance(value, (int, float)) or value != value:
            continue
        q = quarters.setdefault(key, {"period": f"Q{key[1]} FY{key[0]}", "pages": {}})
        unit = str(getattr(r, "unit", "") or "")
        page = getattr(r, "source_page", None)
        if REVENUE.match(name) and "revenue_cr" not in q and unit.upper() == "INR":
            q["revenue_cr"] = round(value / CRORE, 1); q["pages"]["revenue"] = page
        elif PROFIT.match(name) and "net_profit_cr" not in q and unit.upper() == "INR":
            q["net_profit_cr"] = round(value / CRORE, 1); q["pages"]["net_profit"] = page
        elif MARGIN.match(name) and "ebitda_margin" not in q and unit == "%":
            q["ebitda_margin"] = round(float(value), 1); q["pages"]["ebitda_margin"] = page
    rows_out = [quarters[k] for k in sorted(quarters) if "revenue_cr" in quarters[k] or "net_profit_cr" in quarters[k]]
    if not rows_out:
        return {"available": False, "reason": UPLOAD_HINT}
    return {"available": True, "unit": "₹ crore", "document": document_title, "quarters": rows_out}


def quarterly_results(document_ids: list[str], owner_sub: str | None) -> list[dict]:
    """Quarters per filing, only for documents the signed-in user owns (and only those with quarters)."""
    if not owner_sub or not document_ids:
        return []
    from app.db.models import DocumentMetric, DocumentRecord
    from app.db.scope import PRINCIPAL
    from app.db.session import SessionLocal
    PRINCIPAL.set(owner_sub)   # row-level security: the owner's rows only
    out = []
    with SessionLocal() as db:
        owned = db.query(DocumentRecord).filter(DocumentRecord.document_uid.in_(list(document_ids)[:10]),
                                                DocumentRecord.owner_sub == owner_sub).all()
        for doc in owned:
            rows = db.query(DocumentMetric).filter(DocumentMetric.document_uid == doc.document_uid).all()
            built = build_quarters(rows, doc.company_name or doc.filename)
            if built["available"]:
                out.append({"document_id": doc.document_uid, **built})
    return out
