from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any

from sqlalchemy import select

from app.db.models import DocumentMetric, DocumentRecord, DocumentRisk, DocumentSegment
from app.db.session import SessionLocal
from app.services.dashboard_service import document_dashboard, _metric_period, _metric_scope, _period_rank
from app.services.llm_service import llm_service
from app.services.rag_service import rag_service

# Ordered deliberately: the comparison UI uses this as the executive scorecard.
COMPARISON_METRICS: tuple[tuple[str, str, str], ...] = (
    ("Total Revenue", "Revenue", "performance"),
    ("Revenue Growth", "Revenue Growth", "performance"),
    ("EBIT", "EBIT", "profitability"),
    ("Adjusted EBIT", "Adjusted EBIT", "profitability"),
    ("Operating Income", "Operating Income", "profitability"),
    ("EBIT Margin", "EBIT Margin", "profitability"),
    ("EBITDA", "EBITDA", "profitability"),
    ("EBITDA Margin", "EBITDA Margin", "profitability"),
    ("Operating Margin", "Operating Margin", "profitability"),
    ("Gross Margin", "Gross Margin", "profitability"),
    ("Net Income", "Net Income", "profitability"),
    ("Operating Cash Flow", "Operating Cash Flow", "cash_flow"),
    ("Free Cash Flow", "Free Cash Flow", "cash_flow"),
    ("FCF Conversion", "FCF Conversion", "cash_flow"),
    ("Capital Expenditure", "Capex", "investment"),
    ("Capex Intensity", "Capex Intensity", "investment"),
    ("Research & Development", "R&D", "investment"),
    ("R&D Intensity", "R&D Intensity", "investment"),
    ("Cash and Cash Equivalents", "Cash", "capital_structure"),
    ("Gross Debt", "Gross Debt", "capital_structure"),
    ("Total Debt", "Total Debt", "capital_structure"),
    ("Net Debt", "Net Debt / (Net Cash)", "capital_structure"),
    ("Net Debt to EBITDA", "Net Debt / EBITDA", "capital_structure"),
    ("Current Ratio", "Current Ratio", "efficiency"),
    ("Debt to Equity", "Debt / Equity", "efficiency"),
    ("ROE", "ROE", "efficiency"),
    ("ROA", "ROA", "efficiency"),
    ("Asset Turnover", "Asset Turnover", "efficiency"),
)

_RATE_UNITS = {"%", "RATIO", "COUNT"}


def _is_rate(unit: str | None) -> bool:
    return (unit or "").upper() in _RATE_UNITS or "/SHARE" in (unit or "").upper()


def _metadata(row: DocumentMetric | None) -> dict[str, Any]:
    if not row:
        return {}
    md = row.metadata_json or {}
    return {
        "period": _metric_period(row),
        "scope": _metric_scope(row),
        "segment": md.get("segment"),
        "source_display": md.get("source_display"),
        "source_scale": md.get("source_scale"),
        "confidence": md.get("extraction_confidence"),
    }


def _best(rows: list[DocumentMetric], name: str, year: int | None, primary_period: str | None) -> DocumentMetric | None:
    candidates = [r for r in rows if r.metric_name == name and (year is None or r.fiscal_year == year)]
    if not candidates:
        return None
    # Company-level scorecard must not silently use a segment metric. Keep all
    # company-level scopes until provenance is resolved; Reported always beats Derived.
    company_level = [r for r in candidates if _metric_scope(r) != "segment"]
    if company_level:
        candidates = company_level
    if primary_period:
        exact = [r for r in candidates if _metric_period(r).casefold() == primary_period.casefold()]
        if exact:
            candidates = exact
    return max(
        candidates,
        key=lambda r: (
            1 if not r.is_derived else 0,
            _period_rank(_metric_period(r), year),
            1 if _metric_scope(r) == "consolidated" else 0,
            float((r.metadata_json or {}).get("extraction_confidence") or 0),
            r.id or 0,
        ),
    )


def _with_ebitda_margin(rows: list[DocumentMetric]) -> list[DocumentMetric]:
    """v1.2: derive EBITDA Margin in memory (never persisted) for reports ingested before it was extracted.

    Same fiscal year, period, scope and unit only; a reported EBITDA Margin for that year always wins.
    """
    have = {r.fiscal_year for r in rows if r.metric_name == "EBITDA Margin"}
    revenue = {(r.fiscal_year, _metric_period(r), _metric_scope(r), (r.unit or "").upper()): r
               for r in rows if r.metric_name == "Total Revenue" and r.raw_value and _metric_scope(r) != "segment"}
    extra = []
    for e in rows:
        if e.metric_name != "EBITDA" or e.raw_value is None or e.fiscal_year in have or _metric_scope(e) == "segment":
            continue
        rev = revenue.get((e.fiscal_year, _metric_period(e), _metric_scope(e), (e.unit or "").upper()))
        if rev is None or rev.raw_value <= 0:
            continue
        extra.append(DocumentMetric(
            document_uid=e.document_uid, company_name=e.company_name, fiscal_year=e.fiscal_year, metric_name="EBITDA Margin",
            metric_group="profitability", raw_value=float(e.raw_value) / float(rev.raw_value) * 100, unit="%",
            source_page=e.source_page, formula=f"EBITDA {e.raw_value:g} / Total Revenue {rev.raw_value:g} × 100",
            is_derived=True, metadata_json=dict(e.metadata_json or {})))
        have.add(e.fiscal_year)
    return rows + extra


def _same_period(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return "".join(a.upper().split()) == "".join(b.upper().split())


def _metric_status(row: DocumentMetric | None) -> str:
    # Disclosure provenance and cross-company comparability are separate concepts.
    # A reported number remains Reported even if the peer uses a different period/currency.
    if row is None:
        return "Not disclosed"
    return "Derived" if row.is_derived else "Reported"


def _safe_delta(a: DocumentMetric | None, b: DocumentMetric | None, comparable: bool) -> tuple[float | None, float | None]:
    if not comparable or a is None or b is None or a.raw_value is None or b.raw_value is None:
        return None, None
    av, bv = float(a.raw_value), float(b.raw_value)
    delta = bv - av
    pct = (delta / abs(av) * 100.0) if av else None
    return delta, pct


def _row_payload(label: str, group: str, a: DocumentMetric | None, b: DocumentMetric | None) -> dict[str, Any]:
    am, bm = _metadata(a), _metadata(b)
    unit_a = a.unit if a else None
    unit_b = b.unit if b else None
    period_match = _same_period(am.get("period"), bm.get("period")) if a and b else False
    unit_match = bool(a and b and (unit_a or "").upper() == (unit_b or "").upper())
    scope_a, scope_b = am.get("scope"), bm.get("scope")
    scope_match = bool(a and b and scope_a == scope_b)
    # Percent/ratio metrics can be compared across currencies, but scope must still align.
    comparable = bool(a and b and period_match and scope_match and (unit_match or (_is_rate(unit_a) and _is_rate(unit_b))))
    delta, delta_pct = _safe_delta(a, b, comparable)
    return {
        "metric": label,
        "group": group,
        "left": float(a.raw_value) if a and a.raw_value is not None else None,
        "right": float(b.raw_value) if b and b.raw_value is not None else None,
        "left_unit": unit_a,
        "right_unit": unit_b,
        "left_period": am.get("period"),
        "right_period": bm.get("period"),
        "left_source_display": am.get("source_display"),
        "right_source_display": bm.get("source_display"),
        "left_scope": scope_a,
        "right_scope": scope_b,
        "left_page": a.source_page if a else None,
        "right_page": b.source_page if b else None,
        "left_formula": a.formula if a else None,
        "right_formula": b.formula if b else None,
        "left_status": _metric_status(a),
        "right_status": _metric_status(b),
        "comparable": comparable,
        "difference": delta,
        "difference_pct_vs_left": delta_pct,
        "comparability_note": (
            "Comparable: same metric, period and unit"
            if comparable else
            "Metric not disclosed by one report"
            if not a or not b else
            "Not directly comparable: reporting period differs"
            if not period_match else
            "Not directly comparable: reporting scope differs"
            if not scope_match else
            "Not directly comparable: native currencies/units differ"
        ),
    }


def _segments(document_uid: str, year: int | None, primary_period: str | None) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = list(db.scalars(select(DocumentSegment).where(DocumentSegment.document_uid == document_uid)).all())
    rows = [r for r in rows if year is None or r.fiscal_year in (None, year)]
    exact = [r for r in rows if primary_period and r.period and r.period.casefold() == primary_period.casefold()]
    if exact:
        rows = exact
    best: dict[str, DocumentSegment] = {}
    for r in rows:
        key = r.segment_name.casefold()
        prior = best.get(key)
        if prior is None or float(r.revenue or 0) > float(prior.revenue or 0):
            best[key] = r
    out = []
    for r in sorted(best.values(), key=lambda x: float(x.revenue or 0), reverse=True)[:8]:
        out.append({
            "name": r.segment_name,
            "revenue": float(r.revenue) if r.revenue is not None else None,
            "growth_pct": float(r.growth_pct) if r.growth_pct is not None else None,
            "unit": r.currency,
            "period": r.period,
            "page": r.source_page,
        })
    return out


def _segment_metric_matrix(document_uid: str, year: int | None, primary_period: str | None) -> list[dict[str, Any]]:
    """Return source-traceable segment metrics without pretending unlike segments are peers."""
    wanted = {
        "EBIT", "Adjusted EBIT", "EBIT Margin", "Operating Income", "Operating Margin",
        "Free Cash Flow", "Capital Expenditure", "Capex Intensity", "Research & Development", "R&D Intensity",
    }
    with SessionLocal() as db:
        rows = list(db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == document_uid)).all())
    rows = [
        r for r in rows
        if r.metric_name in wanted and _metric_scope(r) == "segment"
        and (year is None or r.fiscal_year in (None, year))
        and str((r.metadata_json or {}).get("segment") or "").strip()
    ]
    if primary_period:
        exact = [r for r in rows if _metric_period(r).casefold() == primary_period.casefold()]
        if exact:
            rows = exact
    grouped: dict[str, list[DocumentMetric]] = defaultdict(list)
    for r in rows:
        grouped[str((r.metadata_json or {}).get("segment") or "").strip()].append(r)
    output: list[dict[str, Any]] = []
    for segment, items in sorted(grouped.items()):
        best_by_metric: dict[str, DocumentMetric] = {}
        for r in items:
            prior = best_by_metric.get(r.metric_name)
            if prior is None or (not r.is_derived and prior.is_derived) or (r.id or 0) > (prior.id or 0):
                best_by_metric[r.metric_name] = r
        output.append({
            "segment": segment,
            "metrics": [
                {
                    "metric": name,
                    "value": float(row.raw_value) if row.raw_value is not None else None,
                    "unit": row.unit,
                    "period": _metric_period(row),
                    "status": "Derived" if row.is_derived else "Reported",
                    "page": row.source_page,
                    "source_display": (row.metadata_json or {}).get("source_display"),
                    "formula": row.formula,
                }
                for name, row in sorted(best_by_metric.items())
            ],
        })
    return output[:12]


def _risks(document_uid: str) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = list(db.scalars(select(DocumentRisk).where(DocumentRisk.document_uid == document_uid)).all())
    sev_rank = {"high": 3, "medium": 2, "low": 1}
    rows.sort(key=lambda r: (sev_rank.get((r.severity or "").lower(), 0), r.id or 0), reverse=True)
    return [{"title": r.risk_title, "category": r.risk_category, "severity": r.severity, "page": r.source_page, "excerpt": r.excerpt} for r in rows[:6]]


def _deterministic_insights(left: dict[str, Any], right: dict[str, Any], rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    insights: list[dict[str, str]] = []
    for r in rows:
        if not r["comparable"] or r["left"] is None or r["right"] is None:
            continue
        metric = r["metric"]
        if metric in {"Revenue Growth", "EBIT Margin", "EBITDA Margin", "Operating Margin", "Gross Margin", "FCF Conversion", "R&D Intensity", "Capex Intensity", "ROE", "ROA"}:
            a, b = float(r["left"]), float(r["right"])
            if math.isclose(a, b, abs_tol=0.05):
                text = f"{metric} is broadly similar across the two reports ({a:.2f} vs {b:.2f})."
            else:
                leader = left["company"] if a > b else right["company"]
                gap = abs(a - b)
                unit = " percentage points" if (r["left_unit"] or "").upper() == "%" else ""
                text = f"{leader} reports the higher {metric.lower()} by {gap:.2f}{unit}."
            insights.append({"category": r["group"], "title": metric, "text": text})
    # Ensure the automatic dashboard still says something useful when currencies differ.
    non_comp = [r for r in rows if r["left"] is not None and r["right"] is not None and not r["comparable"]]
    if non_comp:
        insights.append({
            "category": "evidence_quality",
            "title": "Comparability control",
            "text": f"{len(non_comp)} populated metric(s) are intentionally not ranked because periods or native units differ. FinDoc keeps them side-by-side instead of forcing a misleading conversion.",
        })
    return insights[:8]


def _narrative_context(document_uid: str, company: str) -> list[dict[str, Any]]:
    query = (
        "management commentary explaining revenue growth profitability margins cash flow capital allocation R&D capex "
        "debt liquidity outlook and the principal financial or operating risks"
    )
    try:
        chunks = rag_service.retrieve(query, company_name=company, document_id=document_uid, top_k=5)
    except Exception:
        return []
    return [
        {
            "page": c.page_number,
            "section": c.section,
            "text": c.text[:1400],
            "source_filename": c.source_filename,
        }
        for c in chunks
    ]


def _ai_insights(payload: dict[str, Any]) -> tuple[list[dict[str, str]], str | None]:
    deterministic = payload.get("insights") or []
    # LLM is optional: comparison remains fully usable offline with deterministic facts.
    if llm_service.client is None:
        return deterministic, None
    compact = {
        "left": payload["left"],
        "right": payload["right"],
        "metrics": [r for r in payload["metrics"] if r.get("left") is not None or r.get("right") is not None],
        "left_risks": payload["risks"]["left"],
        "right_risks": payload["risks"]["right"],
        "left_segments": payload["segments"]["left"][:5],
        "right_segments": payload["segments"]["right"][:5],
        "left_segment_metrics": payload.get("segment_metrics", {}).get("left", [])[:8],
        "right_segment_metrics": payload.get("segment_metrics", {}).get("right", [])[:8],
        "left_narrative": payload.get("narrative_evidence", {}).get("left", []),
        "right_narrative": payload.get("narrative_evidence", {}).get("right", []),
    }
    system = """You are FinDoc's cross-company financial comparison analyst.
Use ONLY the supplied comparison payload and document evidence. Never invent a metric, cause, period, or definition.
Do not force comparisons where comparable=false. Never call a company 'better' overall and never give investment advice.
Explain differences in growth, profitability, cash generation, capital structure, investment, segments, risks and outlook only when supported.
Return JSON only: {"executive_summary":"3-5 sentence source-grounded summary", "insights":[{"category":"performance|profitability|cash_flow|capital_structure|investment|risk|outlook|evidence_quality","title":"short title","text":"1-2 precise sentences"}]}
Keep at most 10 insights. Mention when a metric is not disclosed or not directly comparable."""
    try:
        obj = llm_service.json(system, json.dumps(compact, ensure_ascii=False, default=str))
        items = obj.get("insights") if isinstance(obj, dict) else None
        parsed = [x for x in (items or []) if isinstance(x, dict) and x.get("title") and x.get("text")]
        return (parsed[:10] or deterministic), str(obj.get("executive_summary") or "").strip() or None
    except Exception:
        return deterministic, None


def compare_documents(left_document_id: str, right_document_id: str, include_ai: bool = True) -> dict[str, Any]:
    if left_document_id == right_document_id:
        raise ValueError("Choose two different documents to compare")

    left_dash = document_dashboard(left_document_id)
    right_dash = document_dashboard(right_document_id)
    with SessionLocal() as db:
        left_doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == left_document_id))
        right_doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == right_document_id))
        if not left_doc or not right_doc:
            raise ValueError("One or both comparison documents were not found")
        left_metrics = list(db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == left_document_id)).all())
        right_metrics = list(db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == right_document_id)).all())
    left_metrics, right_metrics = _with_ebitda_margin(left_metrics), _with_ebitda_margin(right_metrics)

    left = {
        "document_id": left_document_id,
        "filename": left_doc.filename,
        "company": left_dash.get("company") or left_doc.company_name,
        "year": left_dash.get("year"),
        "period": left_dash.get("primary_period"),
        "currency": (left_dash.get("kpi_meta") or {}).get("revenue", {}).get("unit"),
    }
    right = {
        "document_id": right_document_id,
        "filename": right_doc.filename,
        "company": right_dash.get("company") or right_doc.company_name,
        "year": right_dash.get("year"),
        "period": right_dash.get("primary_period"),
        "currency": (right_dash.get("kpi_meta") or {}).get("revenue", {}).get("unit"),
    }

    rows: list[dict[str, Any]] = []
    for canonical, label, group in COMPARISON_METRICS:
        a = _best(left_metrics, canonical, left["year"], left["period"])
        b = _best(right_metrics, canonical, right["year"], right["period"])
        if a is None and b is None:
            continue
        rows.append(_row_payload(label, group, a, b))

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["group"]].append(row)

    payload: dict[str, Any] = {
        "left": left,
        "right": right,
        "metrics": rows,
        "groups": dict(grouped),
        "segments": {
            "left": _segments(left_document_id, left["year"], left["period"]),
            "right": _segments(right_document_id, right["year"], right["period"]),
        },
        "segment_metrics": {
            "left": _segment_metric_matrix(left_document_id, left["year"], left["period"]),
            "right": _segment_metric_matrix(right_document_id, right["year"], right["period"]),
        },
        "risks": {"left": _risks(left_document_id), "right": _risks(right_document_id)},
        "quality": {
            "left": left_dash.get("quality") or {},
            "right": right_dash.get("quality") or {},
            "comparable_metrics": sum(1 for r in rows if r["comparable"]),
            "not_directly_comparable": sum(1 for r in rows if r["left"] is not None and r["right"] is not None and not r["comparable"]),
            "missing_left": sum(1 for r in rows if r["left"] is None),
            "missing_right": sum(1 for r in rows if r["right"] is None),
        },
        "insights": [],
        "executive_summary": None,
        "suggested_questions": [
            f"Compare {left['company']} and {right['company']} profitability and explain the drivers.",
            f"Compare free cash flow, capex and R&D intensity for {left['company']} and {right['company']}.",
            f"What are the biggest risk differences between {left['company']} and {right['company']}?",
            f"Compare the major business segments of {left['company']} and {right['company']} without forcing non-equivalent segments.",
            f"Give me a CFO-style comparison of {left['company']} vs {right['company']} with citations.",
        ],
    }
    payload["insights"] = _deterministic_insights(left, right, rows)

    # Narrative evidence is intentionally fetched per document to preserve source isolation.
    if include_ai:
        payload["narrative_evidence"] = {
            "left": _narrative_context(left_document_id, left["company"]),
            "right": _narrative_context(right_document_id, right["company"]),
        }
        insights, summary = _ai_insights(payload)
        payload["insights"] = insights
        payload["executive_summary"] = summary
    else:
        payload["narrative_evidence"] = {"left": [], "right": []}

    return payload
