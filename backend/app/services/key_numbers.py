"""Dynamic key numbers, suggested questions and policy limits (MASTER RUN 4, 3.2). Deterministic, no model call.

- key_numbers: the standard metrics found in a report (value, period, page, change vs the prior period when the same
  metric is reported for an earlier year), the standard metrics "not in this document", and the user's own chosen
  metrics, each found in the extracted metrics or the stored table rows, else listed as not in this document.
- suggested_questions: built from the report's stored tables (rank / total / growth / chart), so every suggestion can
  be answered exactly from the document.
- sorted_limits: a policy's numeric limits, strictest first, each with a plain "What it means for you" line.
  Reading of "strictest": for a cap (maximum), a lower % is stricter; for a floor (minimum), a higher % is stricter.
  Caps are listed before floors; limits without a % keep the policy's order at the end.
"""
from __future__ import annotations

import re
from typing import Any, Optional

STANDARD = ["Revenue", "EBITDA", "EBITDA margin", "Net profit", "EPS", "Operating cash flow", "Total debt", "Return on equity"]
_ALIASES = {
    "revenue": "Revenue", "revenue from operations": "Revenue", "total revenue": "Revenue", "total income": "Revenue", "sales": "Revenue",
    "ebitda": "EBITDA", "ebitda margin": "EBITDA margin", "operating margin": "EBITDA margin",
    "net profit": "Net profit", "net income": "Net profit", "pat": "Net profit", "profit after tax": "Net profit",
    "eps": "EPS", "earnings per share": "EPS", "basic eps": "EPS", "diluted eps": "EPS",
    "operating cash flow": "Operating cash flow", "cash from operations": "Operating cash flow",
    "total debt": "Total debt", "borrowings": "Total debt", "return on equity": "Return on equity", "roe": "Return on equity",
}
MAX_CHOICES = 8


def canon(name: str) -> str:
    n = " ".join(str(name or "").lower().split())
    return _ALIASES.get(n, str(name or "").strip())


def _metric_rows(db, document_uid: str) -> list[dict[str, Any]]:
    from sqlalchemy import select
    from app.db.models import DocumentMetric
    out = []
    for m in db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == document_uid)):
        if m.raw_value is None:
            continue
        period = str((m.metadata_json or {}).get("period") or "")
        q = re.search(r"\bQ([1-4])\b", period)
        out.append({"name": canon(m.metric_name), "raw": m.metric_name, "value": float(m.raw_value), "unit": m.unit or "",
                    "year": m.fiscal_year, "quarter": int(q.group(1)) if q else None, "period": period,
                    "page": m.source_page, "derived": bool(m.is_derived), "source": "metrics"})
    return out


def _table_metric(rows: list[dict[str, Any]], wanted: str) -> Optional[dict[str, Any]]:
    """A metric found as a row label in the stored tables (first numeric column = latest period as printed)."""
    w = canon(wanted).lower()
    for r in rows:
        if canon(r.get("label") or "").lower() == w or (r.get("label") or "").strip().lower() == wanted.strip().lower():
            nums = r.get("numbers_json") or {}
            headers = [h for h in (r.get("headers_json") or [])[1:] if h in nums]
            if headers:
                cur = headers[0]
                prev = headers[1] if len(headers) > 1 else None
                item = {"name": canon(wanted), "value": nums[cur], "unit": r.get("unit") or "", "period": cur, "page": r.get("page"),
                        "source": "table"}
                if prev and isinstance(nums.get(prev), (int, float)):
                    item["prior"], item["prior_period"] = nums[prev], prev
                return item
    return None


def _pick(items: list[dict[str, Any]], name: str) -> Optional[dict[str, Any]]:
    """Latest by (fiscal year, quarter). Quarterly figures compare with the same quarter a year earlier; annual figures
    with the previous year (Phase 3 gate: four quarters of one chart gave an arbitrary 'latest' and a mixed comparison)."""
    same = sorted((m for m in items if m["name"] == name), key=lambda m: (-(m["year"] or 0), -(m.get("quarter") or 0), m["derived"]))
    if not same:
        return None
    cur = same[0]
    if cur.get("quarter"):
        prior = next((m for m in same if m.get("quarter") == cur["quarter"] and (m["year"] or 0) == (cur["year"] or 0) - 1), None)
    else:
        prior = next((m for m in same if not m.get("quarter") and (m["year"] or 0) < (cur["year"] or 0)), None)
    label = lambda m: m.get("period") or (f"FY{m['year']}" if m["year"] else "")
    out = {"name": name, "value": cur["value"], "unit": cur["unit"], "period": label(cur), "page": cur["page"], "source": "metrics"}
    if prior:
        out["prior"], out["prior_period"] = prior["value"], label(prior)
    return out


def _with_change(item: dict[str, Any]) -> dict[str, Any]:
    if item.get("prior") not in (None, 0) and isinstance(item.get("value"), (int, float)):
        pct = item["unit"] == "%" or re.search(r"margin|return on", item["name"], re.I)
        item["change"] = ({"value": round(item["value"] - item["prior"], 2), "unit": "pts"} if pct
                          else {"value": round((item["value"] / item["prior"] - 1) * 100, 1), "unit": "%"})
    return item


def key_numbers(db, owner_sub: str, document_uid: str, choices: list[str]) -> dict[str, Any]:
    from app.db.init_db import table_available
    from app.services import table_rows
    metrics = _metric_rows(db, document_uid)
    rows = table_rows.load_rows(db, owner_sub, document_uid) if table_available("findoc_document_table_rows") else []
    found, missing = [], []
    for name in STANDARD:
        item = _pick(metrics, name) or _table_metric(rows, name)
        (found.append(_with_change(item)) if item else missing.append(name))
    chosen = []
    for name in choices[:MAX_CHOICES]:
        item = _pick(metrics, canon(name)) or _table_metric(rows, name)
        chosen.append(_with_change(item) if item else {"name": name, "value": None, "not_in_document": True})
    return {"document_id": document_uid, "found": found, "not_in_document": missing, "chosen": chosen,
            "available_metrics": sorted({m["raw"] for m in metrics} | {r["label"] for r in rows if r.get("numbers_json")})[:60]}


def suggested_questions(rows: list[dict[str, Any]], limit: int = 6) -> list[str]:
    from app.services import table_rows
    out = []
    for t in table_rows.tables_summary(rows):
        trows = [r for r in rows if r["table_id"] == t["table_id"]]
        if len(trows) < 2 or not any(r["numbers_json"] for r in trows):
            continue
        title = re.sub(r"\s*\([^)]*\)\s*$", "", t["title"] or "").strip() or f"the table on page {t['page']}"
        col = next((c for c in t["columns"] if any(c in (r["numbers_json"] or {}) for r in trows)), None)
        noun = (trows[0]["headers_json"] or ["rows"])[0] or "rows"
        out.append(f"Rank the {noun.lower()}s in {title} by {col}" if col else f"Rank the rows in {title}")
        if len([c for c in t["columns"] if any(c in (r["numbers_json"] or {}) for r in trows)]) >= 2:
            out.append(f"Which {noun.lower()} grew fastest in {title}?")
        out.append(f"Show a chart of {title}")
        if len(out) >= limit:
            break
    return list(dict.fromkeys(out))[:limit]


_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_CAP = re.compile(r"\b(?:not exceed|must not|cap(?:ped)?|maximum|max\.?|no single|below|limit(?:ed)?|up to|at most|hard cap)\b", re.I)
_FLOOR = re.compile(r"\b(?:at least|minimum|min\.?|remain above|above|no less than)\b", re.I)


def sorted_limits(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    caps, floors, other = [], [], []
    for i, it in enumerate(items):
        text = it.get("text") or ""
        m = _PCT.search(text)
        if not m:
            other.append({**it, "kind": "rule", "meaning": "Follow this rule as written; it has no percentage limit.", "_i": i})
            continue
        values = [float(x) for x in _PCT.findall(text)]           # a line can hold a stricter variant: "10% (5% for High Risk)"
        if _FLOOR.search(text) and not _CAP.search(text):
            v = max(values)
            floors.append({**it, "kind": "minimum", "value": v, "meaning": f"Keep at least {v:g}% for this; less than that breaks the policy.", "_i": i})
        else:
            v = min(values)
            extra = f" ({', '.join(f'{x:g}%' for x in values if x != v)} in the general case)" if len(set(values)) > 1 else ""
            caps.append({**it, "kind": "maximum", "value": v, "meaning": f"Do not go above {v:g}% here{extra}; more than that breaks the policy.", "_i": i})
    caps.sort(key=lambda x: (x["value"], x["_i"]))
    floors.sort(key=lambda x: (-x["value"], x["_i"]))
    out = caps + floors + sorted(other, key=lambda x: x["_i"])
    for k, x in enumerate(out, 1):
        x.pop("_i", None)
        x["rank"] = k
    return out


_LIMITS_Q = re.compile(r"\blimits?\b.*\b(?:strict\w*|loos\w*|tight\w*|order|sort\w*|rank\w*|lowest|highest)\b|\b(?:strict\w*|tight\w*)\b.*\blimits?\b", re.I)


def asks_sorted_limits(question: str) -> bool:
    return bool(_LIMITS_Q.search(question or ""))
