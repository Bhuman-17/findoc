"""Chart builder skill (MASTER RUN 4, 3.1): a chart spec from table rows stored for the user's report.

Contract (frontend/src/features/v1/chartSpec.mjs):
  {type:'chart', chart_type, title, takeaway, x:{key,label}, series:[{key,name,unit,kind,axis}],
   rows:[{x: label, <series>: number|null, _src:{<series>: {page, image, table}}}], sources:[{page,image,table,label}], missing:[str]}

Rules: every value is copied from a stored row (findoc_document_table_rows); nothing is estimated. A cell that is not
a number stays null and is listed in `missing`. The only computed series is growth between two period columns of the
same table, labelled "calculated" with its formula. No model call.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from app.services import table_rows as tr

_CHART_Q = re.compile(r"\b(?:chart|graph|plot|visual(?:ise|ize|isation|ization)?|diagram|show (?:me )?(?:a|the) (?:trend|split|breakdown))\b", re.I)
_GROWTH_Q = re.compile(r"\b(?:grow\w*|change|increase|trend|vs\.?|versus|compare|year on year|yoy)\b", re.I)
_SHARE_Q = re.compile(r"\b(?:share|split|mix|breakdown|composition|proportion)\b", re.I)
MAX_ROWS = 12


def asks_chart(question: str) -> bool:
    return bool(_CHART_Q.search(question or ""))


_PCT_Q = re.compile(r"%|\bpercent\w*\b|\byoy\b|\bgrowth rates?\b|\bmargins?\b|\bchange\b", re.I)
_DERIVED_COL = re.compile(r"%|\byoy\b|\bgrowth\b|\bchange\b|\bbps\b|\bvar(?:iance)?\b|\bq-?o-?q\b|\by-?o-?y\b", re.I)


def clean_label(text: Any) -> str:
    """'FY2025<br/>Revenue' -> 'FY2025 Revenue'; '2023.00' -> '2023' (B-04: raw HTML and float years on axes)."""
    s = re.sub(r"<[^>]{1,20}>", " ", str(text or ""))
    s = re.sub(r"&nbsp;|&amp;", " ", s)
    s = re.sub(r"\b((?:19|20)\d{2})\.0+\b", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _key(name: str, i: int) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")[:24] or f"s{i}"


def build(question: str, rows: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """A chart spec for the table that best fits the question, or None when no stored table fits."""
    picked = tr._pick(question, rows) or _largest(rows)
    if not picked:
        return None
    table_id, trows = picked
    data = [r for r in trows if not tr._TOTAL_ROW.match(r["label"] or "")][:MAX_ROWS]
    headers = [h for h in (trows[0]["headers_json"] or [])[1:] if h]
    numeric = [h for h in headers if any(isinstance((r["numbers_json"] or {}).get(h), (int, float)) for r in data)]
    if not numeric:
        numeric = list(dict.fromkeys(k for r in data for k in (r["numbers_json"] or {})))
    # B-04 (v1.1): chart the reported amounts (period columns), not the report's own YoY % / change columns,
    # unless the question asks for percentages; and never mix rows with different kinds of unit.
    derived = [h for h in numeric if _DERIVED_COL.search(clean_label(h))]
    amounts = [h for h in numeric if h not in derived]
    # One kind of column per chart (Codex review #10): % / change columns only when asked, otherwise amounts.
    numeric = (derived or numeric) if _PCT_Q.search(question) else (amounts or numeric)
    kinds = [tr._unit_kind(r, numeric[0] if numeric else "") for r in data]
    if kinds and len(set(kinds)) > 1:
        main = max(set(kinds), key=kinds.count)
        data = [r for r, k in zip(data, kinds) if k == main]
    if not numeric or len(data) < 2:
        return None
    t0 = trows[0]
    unit, page, image = t0.get("unit"), t0.get("page"), t0.get("source") in ('chart_image','image')
    from app.services.source_locations import row_fields
    location=row_fields(t0)
    if location.get('sheet_name'):location.update(row_start=min(r['row_index'] for r in data),row_end=max(r['row_index'] for r in data))
    title = clean_label(t0.get("table_title")) or f"Table on page {page}"
    growth = None
    if _GROWTH_Q.search(question) and len(numeric) >= 2:
        a, b = numeric[0], numeric[1]
        old, new = (b, a) if tr._later(a, b) else (a, b)
        growth = (old, new)
    series_cols = [growth[1], growth[0]] if growth else numeric[:3]
    series = [{"key": _key(c, i), "name": clean_label(c), "unit": unit or "", "kind": "bar", "axis": "left"} for i, c in enumerate(series_cols)]
    out_rows, missing = [], []
    for r in data:
        row = {"label": clean_label(r["label"]), "_src": {}}
        for s, c in zip(series, series_cols):
            v = (r["numbers_json"] or {}).get(c)
            row[s["key"]] = v if isinstance(v, (int, float)) else None
            if row[s["key"]] is None:
                missing.append(f"{clean_label(r['label'])} · {clean_label(c)}")
            row["_src"][s["key"]] = {"page": page, "image": image, "table": not image,**location}
        out_rows.append(row)
    if growth:
        old, new = growth
        series.append({"key": "growth_pct", "name": f"Growth {clean_label(old)} → {clean_label(new)} (calculated)", "unit": "%", "kind": "line", "axis": "right"})
        for row, r in zip(out_rows, data):
            a, b = (r["numbers_json"] or {}).get(old), (r["numbers_json"] or {}).get(new)
            row["growth_pct"] = round((b - a) / abs(a) * 100, 1) if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a else None
            row["_src"]["growth_pct"] = {"page": page, "image": image, "table": not image}
    chart_type = "combo" if growth else ("pie" if _SHARE_Q.search(question) and len(series) == 1 else "bar")
    first = series[0]["key"]
    ranked = sorted((x for x in out_rows if x[first] is not None), key=lambda x: -x[first])
    if growth:
        best = max((x for x in out_rows if x.get("growth_pct") is not None), key=lambda x: x["growth_pct"], default=None)
        takeaway = (f"{best['label']} grew fastest ({best['growth_pct']:+.1f}%, {clean_label(growth[0])} → {clean_label(growth[1])})." if best
                    else "Growth could not be calculated from these rows.")
    else:
        takeaway = f"{ranked[0]['label']} is the largest ({tr._fmt(ranked[0][first])}{' ' + unit if unit else ''})." if ranked else ""
    return {"type": "chart", "chart_type": chart_type, "title": title, "takeaway": takeaway,
            "x": {"key": "label", "label": clean_label((trows[0]["headers_json"] or ["Item"])[0]) or "Item"},
            "series": series, "rows": out_rows, "missing": missing[:10],
            "sources": [{"page": page, "image": image, "table": not image, "label": title,**location}],
            "table_id": table_id, "method": "Values copied from the report's table rows" + ("; growth % = (new − old) ÷ old × 100" if growth else "")}


def _largest(rows):
    best = None
    for t in tr.tables_summary(rows):
        trows = [r for r in rows if r["table_id"] == t["table_id"]]
        if len(trows) >= 2 and any(r["numbers_json"] for r in trows) and (best is None or len(trows) > len(best[1])):
            best = (t["table_id"], trows)
    return best


def skill(**inputs) -> dict:
    """Governed-skill entry point: inputs {question, rows}."""
    spec = build(inputs.get("question") or "", inputs.get("rows") or [])
    return {"ok": bool(spec), "chart": spec, "formula": (spec or {}).get("method")}
