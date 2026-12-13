"""Governed read-only financial metric resolution for Fin actions.

A value is only comparable with records having identical semantic dimensions.
No broad confidence-based merging, fabricated years or fallback exchange rates.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import DocumentMetric, DocumentRecord, DocumentChunk

METRIC_NAMES = {
    'revenue': 'Total Revenue', 'total_revenue': 'Total Revenue',
    'ebit': 'EBIT', 'operating_income': 'Operating Income',
    'net_income': 'Net Income', 'gross_margin': 'Gross Margin',
    'operating_margin': 'Operating Margin', 'free_cash_flow': 'Free Cash Flow',
    'revenue_growth': 'Revenue Growth', 'capex': 'Capital Expenditure',
    'operating_cash_flow': 'Operating Cash Flow',
}

# Exact accounting aliases only. Cash generated BEFORE tax/working capital is
# deliberately excluded: it is not net operating cash flow.
STATEMENT_ALIASES = {
    'Operating Cash Flow (Net Cash Flow from Operating Activities)': 'Operating Cash Flow',
    'Net Cash Flow from Operating Activities': 'Operating Cash Flow',
    'Net Cash from Operating Activities': 'Operating Cash Flow',
    'Net Cash Generated from Operating Activities': 'Operating Cash Flow',
}


def resolve_statement_records(db: Session, document_id: str) -> list[dict]:
    """Reuse stored statement cells across annual, quarterly and half-year periods.

    No annualization, scope replacement or ratio arithmetic is performed. Exact
    duplicates reconcile; conflicting same-definition cells are not silently chosen.
    Existing annual series APIs retain their narrower chart/ratio contract.
    """
    doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == document_id))
    if doc is None: raise MetricResolutionError('Document not found')
    names = set(METRIC_NAMES.values()) | {'EBITDA', 'Adjusted EBITDA', 'Total Debt', 'Gross Debt', 'Net Debt',
        'Total Assets', 'Total Liabilities', 'Total Equity', 'EPS', 'Cash and Cash Equivalents',
        'Profit Before Tax', 'Finance Costs', 'Net Margin', 'Gross Profit', 'Cost of Goods Sold',
        'Current Assets', 'Current Liabilities', 'Trade Receivables', 'Accounts Receivable', *STATEMENT_ALIASES}
    rows = list(db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid == document_id,
        DocumentMetric.metric_name.in_(names))))
    grouped = {}
    for row in rows:
        if row.raw_value is None or not row.source_page: continue
        decimal_number(row.raw_value)
        record = metric_record(row, doc.filename)
        record['entity'] = doc.company_name
        record['metricId'] = STATEMENT_ALIASES.get(row.metric_name, row.metric_name)
        record['definition'] = row.metric_name  # Preserve exact source definition.
        key = (record['metricId'], record['period'].casefold(), record['scope'], record['basis'],
               record['definition'].casefold(), record['unit'], record['scale'], record['segment'])
        previous = grouped.get(key)
        if previous and decimal_number(previous['value']) != decimal_number(record['value']):
            raise MetricResolutionError('Conflicting statement cells for '+record['metricId']+' '+record['period'])
        grouped.setdefault(key, record)
    return sorted(grouped.values(), key=lambda r:(r['entity'],r['period'],r['scope'],r['metricId']))

class MetricResolutionError(ValueError):
    pass


def decimal_number(value: Any) -> Decimal:
    result = Decimal(str(value))
    if not result.is_finite():
        raise MetricResolutionError('Financial value is not finite')
    return result


def growth_pct(previous: Any, current: Any) -> Decimal:
    a, b = decimal_number(previous), decimal_number(current)
    if a == 0:
        raise MetricResolutionError('Cannot compute growth from a zero base')
    return (b - a) * Decimal('100') / abs(a)


def identity(row: DocumentMetric) -> tuple:
    meta = row.metadata_json or {}
    return (row.document_uid, row.metric_name, row.fiscal_year,
            str(meta.get('period') or f'FY{row.fiscal_year}').upper(),
            str(meta.get('scope') or 'consolidated').lower(),
            str(meta.get('basis') or ('derived' if row.is_derived else 'reported')).lower(),
            str(meta.get('definition') or row.metric_name).lower(),
            (row.unit or '').upper(),
            str(meta.get('segment') or '').strip().casefold())


def metric_record(row: DocumentMetric, filename: str = '') -> dict:
    md = row.metadata_json or {}
    return {
        'metricId': row.metric_name, 'documentId': row.document_uid,
        'entity': row.company_name, 'year': row.fiscal_year,
        'period': str(md.get('period') or f'FY{row.fiscal_year}'),
        'scope': str(md.get('scope') or 'consolidated').lower(),
        'basis': str(md.get('basis') or ('derived' if row.is_derived else 'reported')).lower(),
        'definition': str(md.get('definition') or row.metric_name),
        'segment': str(md.get('segment') or '').strip().casefold(),
        'currency': (row.unit or '').upper(), 'unit': row.unit,
        'scale': md.get('source_scale') or md.get('scale') or 'base', 'value': row.raw_value,
        'originalDisplay': md.get('source_display'),
        'status': 'derived' if row.is_derived else 'reported',
        'formula': row.formula if row.is_derived else None,
        'evidence': [{'documentId': row.document_uid, 'page': row.source_page,
                      'metricRecordId': row.id, 'filename': filename,
                      'table': md.get('table'), 'chunkId': md.get('chunk_id'), 'recovery':md.get('recovery')}],
    }


def resolve_metric_series(db: Session, document_id: str, metric_id: str, years: list[int] | None = None) -> list[dict]:
    """Find a coherent annual series. Ambiguous definitions/scopes fail rather than mix."""
    name = METRIC_NAMES.get(metric_id)
    if not name:
        raise MetricResolutionError(f'Unsupported governed metric: {metric_id}')
    doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == document_id))
    if doc is None:
        raise MetricResolutionError('Document not found')
    records = list(db.scalars(select(DocumentMetric).where(
        DocumentMetric.document_uid == document_id,
        DocumentMetric.metric_name == name,
    )).all())
    if metric_id in ('revenue', 'total_revenue') and (len({r.fiscal_year for r in records if not r.is_derived and str((r.metadata_json or {}).get('scope') or 'consolidated').lower() == 'consolidated'}) < 2 or
            (years and set(years) - {r.fiscal_year for r in records if not r.is_derived and str((r.metadata_json or {}).get('scope') or 'consolidated').lower() == 'consolidated'})):
        from app.finance.comparative import comparative_revenue
        # Existing installations/tests without a chunk table retain missing-data behavior.
        from sqlalchemy import inspect
        if inspect(db.get_bind()).has_table(DocumentChunk.__tablename__):
            chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_uid == document_id)).all())
            try:
                records.extend(comparative_revenue(chunks, records))
            except ValueError as exc:
                raise MetricResolutionError(str(exc)) from exc
    annual = [r for r in records if r.raw_value is not None and r.fiscal_year is not None
              and re.fullmatch(r'FY20\d{2}', str((r.metadata_json or {}).get('period') or f'FY{r.fiscal_year}'), re.I)]
    if years:
        annual = [r for r in annual if r.fiscal_year in years]
    grouped: dict[int, list[DocumentMetric]] = {}
    for row in annual:
        grouped.setdefault(row.fiscal_year, []).append(row)
    if not grouped:
        return []
    result = []
    baseline_semantics = None
    for year, options in sorted(grouped.items()):
        # Prefer group/consolidated scope, then unadjusted source-reported figures.
        options.sort(key=lambda x: (
            str((x.metadata_json or {}).get('scope') or 'consolidated').lower() != 'consolidated',
            bool(x.is_derived), x.id if x.id is not None else 2**63))
        best = options[0]
        same_identity = [r for r in options if identity(r) == identity(best)]
        amounts = {decimal_number(row.raw_value) for row in same_identity}
        if len(amounts) > 1:
            raise MetricResolutionError(f'Conflicting reported {name} values for FY{year}; reconciliation required')
        semantics = (identity(best)[4], identity(best)[5], identity(best)[6], identity(best)[7], identity(best)[8])
        if baseline_semantics and baseline_semantics != semantics:
            raise MetricResolutionError('Financial periods have incompatible scopes, definitions or currencies')
        baseline_semantics = semantics
        result.append({**metric_record(best, doc.filename), 'entity':doc.company_name})
    return result


def build_chart(records: list[dict], metric_id: str, growth: bool = False, *, allow_single: bool = False) -> dict:
    if growth and metric_id == 'revenue':
        # Revenue growth is a deterministic year-over-year derivative of revenue.
        points = []
        for prev, current in zip(records, records[1:]):
            if current['year'] != prev['year'] + 1:
                continue  # A multi-year gap is not YoY growth.
            value = float(growth_pct(prev['value'], current['value']))
            points.append({'period': str(current['year']), 'value': value,
                           'evidence': prev['evidence'] + current['evidence'], 'status': 'derived',
                           'formula':f"({current['value']} - {prev['value']}) / abs({prev['value']}) * 100",
                           'inputs':[{'period':r['period'],'value':r['value'],'unit':r['unit'],'evidence':r['evidence']} for r in (prev,current)]})
        unit = '%'
    else:
        points = [{'period': str(r['year']), 'value': r['value'], 'evidence': r['evidence'], 'status': r['status']}
                  for r in records]
        unit = records[0]['unit'] if records else None
    if len(points) < (1 if growth or allow_single else 2):
        raise MetricResolutionError('Not enough compatible, evidenced annual periods; no values were invented')
    return {'kind': 'line', 'metricId': metric_id, 'title': f"{records[0]['entity']} · {'Revenue growth' if growth else records[0]['metricId']}",
            'unit': unit, 'data': points, 'sources': [source for p in points for source in p['evidence']],
            'definition': records[0]['definition'], 'scope': records[0]['scope'], 'basis': 'derived' if growth else records[0]['basis'], 'growth': growth}


def build_comparison(series: list[list[dict]], metric_id: str, growth: bool = False) -> dict:
    if len(series) < 2 or any(not records for records in series):
        raise MetricResolutionError('A comparison requires evidenced records for every company')
    signatures = {(records[0]['scope'], records[0]['definition'], records[0]['basis'],
                   '%' if growth else records[0]['unit']) for records in series}
    if len(signatures) != 1:
        raise MetricResolutionError('Company observations have incompatible scopes, definitions, bases or currencies')
    charts = [build_chart(records, metric_id, growth, allow_single=True) for records in series]
    periods = [{point['period'] for point in chart['data']} for chart in charts]
    if any(p != periods[0] for p in periods[1:]):
        raise MetricResolutionError('Companies have different evidenced periods; specify a shared fiscal range')
    points = {period:{'period':period,'evidence':[],'calculations':[]} for period in sorted(periods[0])}
    metadata = []
    for index, (records, chart) in enumerate(zip(series,charts)):
        key = f'series_{index}'
        metadata.append({'key':key,'label':records[0]['entity'],'documentId':records[0]['documentId']})
        for point in chart['data']:
            points[point['period']][key] = point['value']
            points[point['period']]['evidence'].extend(point['evidence'])
            if growth:
                points[point['period']]['calculations'].append({'documentId':records[0]['documentId'],'formula':point['formula'],'inputs':point['inputs']})
    return {**charts[0], 'title': ' vs '.join(r[0]['entity'] for r in series) + ' · ' + ('Revenue growth' if growth else series[0][0]['metricId']),
            'series':metadata, 'data':list(points.values()),
            'sources':[source for point in points.values() for source in point['evidence']]}


def resolve_ratio(db: Session, document_id: str, numerator: str, denominator: str) -> list[dict]:
    """Governed same-period, same-scope, same-unit ratio with complete input provenance."""
    top=resolve_metric_series(db,document_id,numerator)
    bottom={r['year']:r for r in resolve_metric_series(db,document_id,denominator)}
    results=[]
    for a in top:
        b=bottom.get(a['year'])
        if not b: continue
        if any(a[k]!=b[k] for k in ('documentId','period','scope','currency','scale','basis','segment')):
            raise MetricResolutionError('Ratio inputs have incompatible periods, scopes, units, scales or bases')
        if decimal_number(b['value'])==0: raise MetricResolutionError('Ratio denominator is zero')
        value=decimal_number(a['value'])/decimal_number(b['value'])*100
        results.append({'documentId':document_id,'entity':a['entity'],'year':a['year'],'period':a['period'],
            'metricId':f'{numerator}/{denominator}','value':float(value),'unit':'%','scope':a['scope'],
            'status':'derived','formula':f"{a['value']} / {b['value']} * 100",'inputs':[a,b],'evidence':a['evidence']+b['evidence']})
    return results
