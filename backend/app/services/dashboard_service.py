from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError, OperationalError

from app.db.models import DocumentMetric, DocumentQuality, DocumentRisk, DocumentSegment, DocumentRecord
from app.db.session import SessionLocal, engine


def _rows(sql, params=None):
    try:
        with engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(text(sql), params or {})]
    except (ProgrammingError,OperationalError) as exc:
        # Optional demo tables are absent on production; transport/permission failures still propagate.
        original=getattr(exc,'orig',None)
        if getattr(original,'sqlstate',None)=='42P01' or 'no such table' in str(original).lower():return []
        raise


def empty_dashboard(company,year,document_uid=None,years=None):
    keys=('revenue','revenue_growth','net_income','gross_margin','operating_margin','free_cash_flow','net_debt')
    return {'mode':'document' if document_uid else 'structured','empty':True,'message':'No data for this year yet',
        'company':company,'year':year,'primary_period':f'FY{year}','available_years':years or [],
        'document_id':document_uid,'kpis':dict.fromkeys(keys),'kpi_meta':{},'revenue_trend':[],
        'segments':[],'risks':[],'ratios':[],'quality':{'warnings':[],'completeness':0}}


def _metric_period(m: DocumentMetric) -> str:
    return str((m.metadata_json or {}).get("period") or (f"FY{m.fiscal_year}" if m.fiscal_year else "Unspecified period"))


def _metric_scope(m: DocumentMetric) -> str:
    return str((m.metadata_json or {}).get("scope") or "consolidated").lower()


def _period_rank(period: str, year: int | None) -> int:
    p = re.sub(r"\s+", "", (period or "").upper())
    if year and re.fullmatch(rf"FY{year}", p):
        return 100
    if "12M" in p:
        return 98
    if "9M" in p:
        return 90
    if "2H" in p:
        return 86
    if "1H" in p or "H1" in p:
        return 84
    for q, rank in (("Q4", 79), ("4Q", 79), ("Q3", 74), ("3Q", 74), ("Q2", 69), ("2Q", 69), ("Q1", 64), ("1Q", 64)):
        if q in p:
            return rank
    if "ASOF" in p or re.search(r"\d{1,2}[A-Z]{3,9}20\d{2}", p):
        return 60
    return 40


def _best_metric(rows: list[DocumentMetric], name: str, year: int, primary_period: str | None = None) -> DocumentMetric | None:
    candidates = [m for m in rows if m.fiscal_year == year and m.metric_name == name]
    if not candidates:
        return None
    consolidated = [m for m in candidates if _metric_scope(m) == "consolidated"]
    if consolidated:
        candidates = consolidated
    if primary_period:
        exact = [m for m in candidates if _metric_period(m).casefold() == primary_period.casefold()]
        if exact:
            candidates = exact
    return max(candidates, key=lambda m: (_period_rank(_metric_period(m), year), 0 if m.is_derived else 1, m.id or 0))


def _chart_value(value: float, unit: str | None) -> tuple[float, str]:
    """Use finance-native chart scales instead of forcing every currency to millions."""
    if (unit or "").upper() == "INR":
        return float(value) / 10_000_000, "crore"
    return float(value) / 1_000_000, "million"


def _metric_meta(m: DocumentMetric | None) -> dict[str, Any]:
    if not m:
        return {"unit": None, "period": None, "source_display": None, "derived": False, "page": None}
    md = m.metadata_json or {}
    return {
        "unit": m.unit,
        "period": _metric_period(m),
        "source_display": md.get("source_display"),
        "derived": bool(m.is_derived),
        "page": m.source_page,
    }


def document_dashboard(document_uid: str, year: int | None = None) -> dict:
    with SessionLocal() as db:
        doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == document_uid))
        if not doc:
            raise ValueError("Document not found")
        from app.services import policy_summary
        if policy_summary.is_policy(doc):
            return policy_summary.summarize(document_uid)
        metrics =list(db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == document_uid)).all())
        segs = list(db.scalars(select(DocumentSegment).where(DocumentSegment.document_uid == document_uid)).all())
        risks = list(db.scalars(select(DocumentRisk).where(DocumentRisk.document_uid == document_uid)).all())
        quality = db.scalar(select(DocumentQuality).where(DocumentQuality.document_uid == document_uid))

    years = sorted({m.fiscal_year for m in metrics if m.fiscal_year})
    if year is not None and year not in years:
        return empty_dashboard(doc.company_name or doc.filename,year,document_uid,years)
    selected = year if year is not None else (max(years) if years else (doc.fiscal_year or 2024))

    # Choose one coherent headline period instead of mixing Q2, 1H and FY values that
    # happen to share the same fiscal year. Full-year wins when available; otherwise
    # the longest/latest disclosed interim period becomes the dashboard period.
    revenue_candidates = [m for m in metrics if m.fiscal_year == selected and m.metric_name == "Total Revenue"]
    consolidated = [m for m in revenue_candidates if _metric_scope(m) == "consolidated"]
    if consolidated:
        revenue_candidates = consolidated
    primary_row = max(revenue_candidates, key=lambda m: _period_rank(_metric_period(m), selected), default=None)
    if primary_row is None:
        same_year = [m for m in metrics if m.fiscal_year == selected]
        primary_row = max(same_year, key=lambda m: _period_rank(_metric_period(m), selected), default=None)
    primary_period = _metric_period(primary_row) if primary_row else f"FY{selected}"

    names = {
        "revenue": "Total Revenue",
        "revenue_growth": "Revenue Growth",
        "net_income": "Net Income",
        "gross_margin": "Gross Margin",
        "operating_margin": "Operating Margin",
        "free_cash_flow": "Free Cash Flow",
        "net_debt": "Net Debt",
    }
    selected_metrics = {key: _best_metric(metrics, metric_name, selected, primary_period) for key, metric_name in names.items()}
    kpis = {key: (float(row.raw_value) if row and row.raw_value is not None else None) for key, row in selected_metrics.items()}
    kpi_meta = {key: _metric_meta(row) for key, row in selected_metrics.items()}

    # Annual revenue trend only. Interim periods are never plotted as annual points.
    trend = []
    annual_by_year: dict[int, DocumentMetric] = {}
    for m in metrics:
        if m.metric_name != "Total Revenue" or not m.fiscal_year or not re.fullmatch(r"FY20\d{2}", _metric_period(m), re.I):
            continue
        prior = annual_by_year.get(m.fiscal_year)
        if prior is None or (_metric_scope(m) == "consolidated" and _metric_scope(prior) != "consolidated"):
            annual_by_year[m.fiscal_year] = m
    for y, row in sorted(annual_by_year.items()):
        value, scale = _chart_value(float(row.raw_value or 0), row.unit)
        trend.append({"year": y, "revenue": value, "unit": row.unit, "scale": scale, "period": _metric_period(row)})

    # Segment tables are period-aware in v3. For old rows without period, fall back to
    # the selected year and dedupe by segment name using the largest disclosed value.
    selected_segs = [s for s in segs if s.fiscal_year in (None, selected)]
    exact_period = [s for s in selected_segs if s.period and s.period.casefold() == primary_period.casefold()]
    if exact_period:
        selected_segs = exact_period
    dedup: dict[str, DocumentSegment] = {}
    for s in selected_segs:
        prior = dedup.get(s.segment_name)
        if prior is None or float(s.revenue or 0) > float(prior.revenue or 0):
            dedup[s.segment_name] = s
    segments = []
    for s in sorted(dedup.values(), key=lambda x: float(x.revenue or 0), reverse=True):
        unit = s.currency or (kpi_meta["revenue"].get("unit") or "other")
        value, scale = _chart_value(float(s.revenue or 0), unit)
        segments.append({
            "name": s.segment_name, "revenue": value, "raw_revenue": float(s.revenue or 0),
            "growth_pct": s.growth_pct, "unit": unit, "scale": scale, "period": s.period or primary_period,
        })

    ratios = [{"name": m.metric_name, "value": m.raw_value, "unit": m.unit, "formula": m.formula, "period": _metric_period(m)}
              for m in metrics if m.fiscal_year == selected and m.metric_name in {'Gross Margin','Operating Margin','Net Margin','Current Ratio','Debt to Equity','ROA','ROE'}
              and (_metric_period(m).casefold() == primary_period.casefold() or not primary_period)]

    return {
        "mode": "document", "document_id": document_uid, "company": doc.company_name, "filename": doc.filename,
        "year": selected, "primary_period": primary_period, "available_years": years, "kpis": kpis, "kpi_meta": kpi_meta,
        "revenue_trend": trend, "revenue_trend_unit": trend[-1]["unit"] if trend else kpi_meta["revenue"].get("unit"),
        "revenue_trend_scale": trend[-1]["scale"] if trend else ("crore" if (kpi_meta["revenue"].get("unit") or "").upper() == "INR" else "million"),
        "segments": segments, "segment_unit": segments[0]["unit"] if segments else kpi_meta["revenue"].get("unit"),
        "segment_scale": segments[0]["scale"] if segments else ("crore" if (kpi_meta["revenue"].get("unit") or "").upper() == "INR" else "million"),
        "risks": [{"title": r.risk_title, "category": r.risk_category, "severity": r.severity, "page": r.source_page} for r in risks],
        "ratios": ratios,
        "quality": {"parser": quality.parser if quality else 'LlamaParse Agentic', "pages": quality.pages if quality else doc.page_count,
                    "chunks": quality.chunks if quality else doc.chunk_count, "metrics": quality.metric_count if quality else len(metrics),
                    "segments": quality.segment_count if quality else len(segs), "risks": quality.risk_count if quality else len(risks),
                    "warnings": quality.warnings_json if quality else [], "completeness": quality.completeness_score if quality else 0},
    }


def dashboard(company='TechVision Corporation', year=2024, document_uid=None):
    if document_uid:
        return document_dashboard(document_uid, year)
    metrics = _rows("""SELECT i.line_item_name,i.amount_usd,i.percentage_of_revenue FROM income_statement_line_items i JOIN financial_statements fs ON fs.statement_id=i.statement_id WHERE fs.company_name=:company AND fs.fiscal_year=:year AND fs.fiscal_quarter IS NULL AND fs.statement_type='Income Statement' AND i.line_item_name IN ('Total Revenue','Gross Profit','Operating Income','Net Income')""", {"company": company, "year": year})
    if not metrics:return empty_dashboard(company,year)
    values = {r['line_item_name']: float(r['amount_usd']) for r in metrics}
    pcts = {r['line_item_name']: float(r['percentage_of_revenue'] or 0) for r in metrics}
    prior = _rows("""SELECT fs.fiscal_year,i.amount_usd FROM income_statement_line_items i JOIN financial_statements fs ON fs.statement_id=i.statement_id WHERE fs.company_name=:company AND i.line_item_name='Total Revenue' AND fs.fiscal_quarter IS NULL ORDER BY fs.fiscal_year""", {"company": company})
    trend = [{"year": int(r['fiscal_year']), "revenue": float(r['amount_usd']) / 1e6, "unit": "USD", "period": f"FY{int(r['fiscal_year'])}"} for r in prior]
    segments = _rows("SELECT segment_name,SUM(revenue_usd) revenue FROM quarterly_revenue_breakdown WHERE company_name=:company AND fiscal_year=:year GROUP BY segment_name ORDER BY revenue DESC", {"company": company, "year": year})
    prev = next((x for x in trend if x['year'] == year - 1), None)
    cur = next((x for x in trend if x['year'] == year), None)
    growth = ((cur['revenue'] - prev['revenue']) / prev['revenue'] * 100) if prev and cur else None
    return {
        "mode": "structured", "company": company, "year": year, "primary_period": f"FY{year}",
        "available_years": sorted({x['year'] for x in trend}),
        "kpis": {"revenue": values.get('Total Revenue', 0), "revenue_growth": growth, "net_income": values.get('Net Income', 0),
                 "gross_margin": pcts.get('Gross Profit', 0), "operating_margin": pcts.get('Operating Income', 0), "free_cash_flow": None, "net_debt": None},
        "kpi_meta": {k: {"unit": ("%" if "margin" in k or k == "revenue_growth" else "USD"), "period": f"FY{year}", "source_display": None, "derived": k == "revenue_growth", "page": None}
                     for k in ("revenue", "revenue_growth", "net_income", "gross_margin", "operating_margin", "free_cash_flow", "net_debt")},
        "revenue_trend": trend, "revenue_trend_unit": "USD", "revenue_trend_scale": "million",
        "segments": [{"name": r['segment_name'], "revenue": float(r['revenue']) / 1e6, "raw_revenue": float(r['revenue']), "unit": "USD", "scale": "million", "period": f"FY{year}"} for r in segments],
        "segment_unit": "USD", "segment_scale": "million", "risks": [], "ratios": [],
        "quality": {"parser": "SQL + supplied PDF", "warnings": [], "completeness": 1.0},
    }
