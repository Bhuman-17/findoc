"""Structured financial intent continuity. Context supplies references, never values or permissions."""
from __future__ import annotations

import re
from typing import Any

METRIC_PATTERNS = (
    ('gross_margin', r'\bgross\s+margin\b'),
    ('operating_margin', r'\b(?:operating|ebit)\s+margin\b'),
    ('net_margin', r'\bnet\s+(?:profit\s+|income\s+)?margin\b'),
    ('revenue_growth', r'\b(?:revenue|sales)\s+growth\b|\bgrowth\s+of\s+(?:revenue|sales)\b'),
    ('free_cash_flow', r'\bfree\s+cash\s+flow\b|\bfcf\b'),
    ('net_income', r'\bnet\s+(?:income|profit)\b(?!\s+margin)'),
    ('ebit', r'\bebit\b(?!\s+margin)|\boperating\s+(?:income|profit)\b'),
    ('revenue', r'\b(?:revenues?|sales|turnover)\b'),
)
# Financial topics outside METRIC_PATTERNS: a follow-up that names one asks a NEW question, so the previous
# metric is not re-applied (B-14: "Which has the stronger balance sheet?" was rewritten to revenue growth).
OTHER_TOPICS = re.compile(r'\b(?:balance\s+sheets?|debt|leverage|net\s+cash|cash|liquidity|borrowings?|equity|margins?|ebitda|'
                          r'profit\w*|earnings|eps|dividends?|segments?|risks?|riskier|valuation|outlook|guidance|capex|'
                          r'plants?|outlets?|products?|ceo|management|customers?|volumes?|costs?|expenses?)\b', re.I)


TABLE_OPERATION = re.compile(r'\b(?:rank|sort|order|total|sum|add up|chart|plot|graph|tabulate)\b.{0,30}\b(?:these|those|them|rows?|table|this|it)\b|'
                             r'\b(?:show|make|draw)\b.{0,12}\b(?:this|it|that|these)\b.{0,12}\b(?:as a |in a )?(?:chart|graph|table)\b', re.I)


def other_topics(query: str) -> bool:
    """True when the question asks about something besides revenue growth (margins, balance sheet, risk...)."""
    text = re.sub(r'\b(?:revenue|sales)\s+growth\b|\bgrowth\s+of\s+(?:revenue|sales)\b', ' ', query or '', flags=re.I)
    return bool(OTHER_TOPICS.search(text))


FOLLOWUP = re.compile(r'\b(?:it|its|that|those|these|them|their|previous|which|both)\b|\b(?:what|how) about\b', re.I)


def fiscal_years(query: str) -> list[int]:
    return sorted({int(y) for y in re.findall(r'\b(?:FY\s*)?(20\d{2})\b', query, re.I)})


def metric_ids(query: str) -> list[str]:
    found = [key for key, pattern in METRIC_PATTERNS if re.search(pattern, query, re.I)]
    if 'revenue_growth' in found:
        found = [key for key in found if key != 'revenue']
    return found


def named_documents(query: str, documents: list[dict]) -> list[str]:
    words = set(re.findall(r'[a-z0-9]+', query.casefold()))
    generic = {'the','group','ag','plc','inc','ltd','limited','corporation','company','holdings','annual','synthetic','report'}
    result = []
    for doc in documents:
        tokens = [t for t in re.findall(r'[a-z0-9]+', str(doc.get('company') or '').casefold()) if len(t) >= 3 and t not in generic]
        if tokens and tokens[0] in words:
            result.append(doc['id'])
    return result


def financial_context(query: str, document_ids: list[str], documents: list[dict], *, years: list[int] | None = None) -> dict:
    allowed = {d['id']: d for d in documents}
    ids = list(dict.fromkeys(uid for uid in document_ids if uid in allowed))
    metrics = metric_ids(query)
    return {'version': 1, 'document_ids': ids, 'metric_ids': metrics,
            'years': fiscal_years(query) or list(years or []),
            'operation': 'growth' if 'revenue_growth' in metrics else 'reported',
            'comparison': len(ids) > 1}


def _history_contexts(history: list[dict], documents: list[dict]) -> list[dict]:
    allowed = {d['id'] for d in documents}
    contexts = []
    for turn in history:
        if turn.get('role') != 'assistant':
            continue
        payload = turn.get('payload') or {}
        audit = payload.get('audit') or {}
        ctx = audit.get('financial_context')
        if not isinstance(ctx, dict):
            ids = audit.get('document_scope') or []
            ids = [ids] if isinstance(ids, str) else ids
            ctx = financial_context(audit.get('resolved_query') or audit.get('original_query') or '', ids, documents)
        ctx = {**ctx, 'document_ids':[uid for uid in ctx.get('document_ids', []) if uid in allowed]}
        if ctx['document_ids'] and ctx.get('metric_ids'):
            contexts.append(ctx)
    return contexts


def resolve_followup(message: str, history: list[dict], documents: list[dict], *, scope_mode: str = 'AUTO', selected_ids: list[str] | None = None) -> dict | None:
    """Resolve only supported references from persisted structured intent; ambiguous cases clarify."""
    if not FOLLOWUP.search(message):
        return None
    contexts = _history_contexts(history, documents)
    if not contexts:
        return None
    previous = contexts[-1]
    if TABLE_OPERATION.search(message):
        return None          # B-05: "Rank these rows" / "show this as a chart" works on the previous table (exact lane)
    if not metric_ids(message) and other_topics(message):
        return None          # a new financial topic: answered fresh from the same reports, never the old metric
    current_names = named_documents(message, documents)
    metrics = metric_ids(message) or previous['metric_ids']
    years = fiscal_years(message) or previous.get('years') or []
    operation = 'growth' if 'revenue_growth' in metrics else 'reported'
    if re.search(r'\b(?:what|how) about\b', message, re.I) and not current_names and not metric_ids(message) and not fiscal_years(message):
        return {'clarification':'Which company or financial metric do you mean? Choose an authorized report; I will not reuse another company silently.'}
    if re.search(r'\bgrowth\b', message, re.I) and metrics == ['revenue']:
        metrics, operation = ['revenue_growth'], 'growth'
    comparison = bool(re.search(r'\b(?:compare|comparison|which|both|better)\b', message, re.I))
    if re.search(r'\b(?:change|changed|growth)\b', message, re.I) and re.search(r'\b(?:previous|prior|year.over.year|yoy)\b', message, re.I):
        if metrics not in (['revenue'], ['revenue_growth']):
            return {'clarification':'Which metric and change measure should I use? Specify a percentage change or a margin change in percentage points.'}
        metrics, operation = ['revenue_growth'], 'growth'
        if years:
            years = [max(years)-1, max(years)]
    ids = current_names or list(previous['document_ids'])
    if comparison and not current_names:
        ids = []
        for ctx in reversed(contexts):
            if ctx['metric_ids'] != metrics:
                continue
            for uid in ctx['document_ids']:
                if uid not in ids: ids.append(uid)
            if len(ids) >= 2: break
        if len(ids) < 2:
            return {'clarification':'Choose the two company reports to compare; I will not substitute a demo company.'}
    if scope_mode.upper() == 'CURRENT' and set(ids) - set(selected_ids or []):
        return {'clarification':'Selected Only excludes part of this follow-up. Select the relevant report or switch to Smart Context.'}
    if len(metrics) != 1 or not years:
        return {'clarification':'Please confirm the financial metric and fiscal periods for this follow-up.'}
    labels = {d['id']:d.get('company') or d['id'] for d in documents}
    metric = metrics[0]
    phrase = metric.replace('_', ' ')
    company = ' and '.join(labels[uid] for uid in ids)
    period = ' to '.join(f'FY{y}' for y in years)
    narrative = bool(re.search(r'\b(?:why|explain|drivers?|reasons?|caused?)\b', message, re.I))
    prefix = 'Explain the source-backed drivers of changes in' if narrative else 'Compare' if comparison or len(ids)>1 else 'Calculate' if operation=='growth' else 'Show'
    query = f'{prefix} {phrase} for {company} for {period}.'
    ctx = financial_context(query, ids, documents, years=years)
    return {'query':query, 'context':ctx}
