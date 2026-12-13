"""The six extended Board specialists (agents 6-11 of the 12-role design).

Core Board = Manager, Fundamental, Market, Risk, Portfolio, Critic. These six join a run only
when the request needs them (design doc 6.2 cost rule: never activate all twelve for every
question), so a plain stock evaluation keeps its current speed:

  compliance        Compliance & Policy Analyst      -> policy_compliance   (after portfolio)
  research          Financial Research Analyst       -> issuer_research     (after market / independent)
  mutual_fund       Mutual Fund & ETF Analyst        -> fund_facts
  macro             Macro & Fixed Income Analyst     -> macro_indicators
  planning          Financial Planning Analyst       -> goal_projection     (after portfolio)
  document_quality  Document Intelligence & DQ       -> data_quality_check  (after fundamental)

Every tool is deterministic over governed inputs or official/public sources. Numbers come only
from tool observations; a missing source becomes a stated limitation, never an estimate.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

EXTRA_AGENTS = ('research', 'mutual_fund', 'macro', 'document_quality', 'planning', 'compliance')
EXTRA_TOOLS = {'compliance': 'policy_compliance', 'research': 'issuer_research', 'mutual_fund': 'fund_facts',
               'macro': 'macro_indicators', 'planning': 'goal_projection', 'document_quality': 'data_quality_check'}
TOOL_AGENT = {tool: agent for agent, tool in EXTRA_TOOLS.items()}
STAGES = {'compliance': 'verifying', 'research': 'searching', 'mutual_fund': 'searching', 'macro': 'searching',
          'planning': 'calculating', 'document_quality': 'reading'}
TOOL_STAGES = {EXTRA_TOOLS[a]: s for a, s in STAGES.items()}
LABELS = {'manager': 'Portfolio Manager', 'fundamental': 'Fundamental Analyst', 'market': 'Market & Technical Analyst',
          'risk': 'Risk & Stress Analyst', 'portfolio': 'Portfolio & Allocation Analyst',
          'compliance': 'Compliance & Policy Analyst', 'research': 'Financial Research Analyst',
          'mutual_fund': 'Mutual Fund & ETF Analyst', 'macro': 'Macro & Fixed Income Analyst',
          'planning': 'Financial Planning Analyst', 'document_quality': 'Document Intelligence & Data Quality Analyst',
          'critic': 'Critic / Quality Reviewer'}

_COMPLIANCE = re.compile(r'\b(?:polic(?:y|ies)|complian\w*|mandate|limits?|rules?|regulat\w*|breach\w*|escalat\w*|'
                         r'concentration|single[- ]issuer|sebi|approv\w*)\b', re.I)
_RESEARCH = re.compile(r'\b(?:results?|earnings|filings?|announcements?|corporate actions?|events?|quarter(?:ly|s)?|'
                       r'guidance|order (?:wins?|book)|management commentary|press releases?|news|headlines?|developments?)\b', re.I)
_FUND = re.compile(r'\b(?:mutual funds?|etfs?|index funds?|nav|schemes?|flexi ?cap|large ?cap fund|mid ?cap fund|'
                   r'small ?cap fund|elss|debt funds?|liquid funds?|\w+ fund)\b', re.I)
_MACRO = re.compile(r'\b(?:interest rates?|rate (?:cut|hike)s?|inflation|cpi|repo|rbi|bonds?|yields?|g-?secs?|gilts?|'
                    r'macro\w*|economy|economic|gdp|fixed income|debt|gold|crude|oil|rupee|currency|usd|dollar|volatility|vix)\b', re.I)
_PLANNING = re.compile(r'\b(?:sip|monthly|per month|a month|goal|retire\w*|corpus|target amount|lump ?sum|'
                       r'savings?|plan for|child\'?s? education|house|down ?payment|step[- ]up)\b', re.I)
_DQ = re.compile(r'\b(?:data quality|reconcil\w*|discrepanc\w*|mismatch\w*|inconsisten\w*|verify the (?:numbers|figures)|'
                 r'extraction|unclear (?:numbers|tables))\b', re.I)

_PURPOSE = {
    'compliance': 'Check the proposed allocations against the documented single-issuer limits and flag any required human review.',
    'research': 'Collect dated issuer events, results and original public sources for the selected companies.',
    'mutual_fund': 'Retrieve official NAV and point-to-point returns for the named mutual fund or ETF schemes.',
    'macro': 'Describe the dated rates, currency, commodity and volatility backdrop relevant to the objective.',
    'planning': 'Translate the stated amount, contribution and horizon into clearly labelled historical illustrations.',
    'document_quality': 'Check extracted statement data for missing pages, mixed units or scopes and excluded rows.',
}


def _objective(request: dict) -> str:
    return str(request.get('objective') or '')


def select(request: dict) -> list[str]:
    """Extended agents this request needs, in dispatch order. Deterministic: no model call."""
    text = _objective(request)
    market = request.get('source_mode') == 'indian_market'
    prefs = request.get('market_preferences') or {}
    picked = []
    from app.data.web_research import news_requested
    external_ok = request.get('scope_mode') != 'CURRENT' and (market or request.get('allow_market'))
    if _RESEARCH.search(text) and (external_ok or request.get('document_ids')):
        # Explicit "news" in market mode is already Market's mandatory market_news tool; Research then
        # organizes that same snapshot (no second paid search) and adds issuer events.
        picked.append('research')
    if _FUND.search(text) and re.search(r'\b(?:fund|etf|nav|scheme|elss)\b', text, re.I):
        picked.append('mutual_fund')
    if _MACRO.search(text):
        picked.append('macro')
    if _DQ.search(text) and (request.get('document_ids') or prefs.get('report_documents')):
        picked.append('document_quality')
    if _PLANNING.search(text) or prefs.get('investment_amount'):
        picked.append('planning')
    if _COMPLIANCE.search(text) or request.get('holdings') or prefs.get('weights'):
        picked.append('compliance')
    del news_requested
    return picked


def dependencies(agent: str, request: dict) -> list[str]:
    if agent in ('compliance', 'planning'):
        return ['portfolio']
    if agent == 'document_quality':
        return ['fundamental']
    if agent == 'research' and request.get('source_mode') == 'indian_market':
        return ['market']
    return []


def task(agent: str, request: dict) -> dict:
    return {'agent': agent, 'purpose': _PURPOSE[agent], 'dependencies': dependencies(agent, request),
            'status': 'pending', 'attempts': 0, 'selected_by': 'deterministic request scope'}


def plan_tasks(request: dict) -> dict:
    return {a: task(a, request) for a in select(request)}


def needs_quality_review(request: dict, finding: dict) -> bool:
    """Document Quality joins conditionally when uploaded-report extraction left gaps."""
    if not (request.get('document_ids') or (request.get('market_preferences') or {}).get('report_documents')):
        return False
    for obs in (finding.get('observations') or {}).values():
        if isinstance(obs, dict) and any(re.search(r'excluded|not extracted|unavailable|incomplete', str(l), re.I)
                                         for l in obs.get('limitations') or []):
            return True
    return False


def upstream_fingerprint(state: dict, agent: str, request: dict) -> str:
    deps = dependencies(agent, request)
    payload = {d: (state.get('findings', {}).get(d) or {}).get('observations') for d in deps}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- tools ----------------------------------------

def invoke(name: str, request: dict, state: dict, owner: str) -> dict:
    fn = {'policy_compliance': policy_compliance, 'issuer_research': issuer_research, 'fund_facts': fund_facts,
          'macro_indicators': macro_indicators, 'goal_projection': goal_projection,
          'data_quality_check': data_quality_check}[name]
    out = fn(request, state, owner)
    out.setdefault('records', [])
    out.setdefault('highlights', [])
    out.setdefault('limitations', [])
    out.setdefault('sources', [])
    out['agent'] = TOOL_AGENT[name]
    return out


def _allocations(request: dict, state: dict) -> list[dict]:
    """(scenario, holdings) pairs: the user's own weights first, then each feasible proposed scenario."""
    out = []
    prefs = request.get('market_preferences') or {}
    if request.get('holdings'):
        out.append({'scenario': 'Your holdings', 'holdings': [{'label': h.get('label'), 'weight': float(h.get('weight') or 0)}
                                                              for h in request['holdings']]})
    elif prefs.get('weights'):
        out.append({'scenario': 'Your holdings', 'holdings': [{'label': k, 'weight': float(v)} for k, v in prefs['weights'].items()]})
    obs = (state.get('findings', {}).get('portfolio') or {}).get('observations') or {}
    alloc = obs.get('market_allocations') or obs.get('optimize_allocations') or {}
    for s in alloc.get('scenarios') or []:
        if s.get('feasible') and s.get('holdings'):
            out.append({'scenario': str(s.get('name')).title() + ' scenario',
                        'holdings': [{'label': h.get('label') or h.get('symbol'), 'weight': float(h.get('weight') or 0)}
                                     for h in s['holdings']]})
    return out


def policy_compliance(request: dict, state: dict, owner: str) -> dict:
    from app.finance.policy import RULE_VERSION, needs_human_decision
    high_risk = request.get('risk_preference') == 'aggressive'
    limit = 5.0 if high_risk else 10.0
    records, highlights = [], []
    from app.services.policy_rules import reference_ref
    policy_source = reference_ref('single_issuer')
    for alloc in _allocations(request, state):
        rows = [h for h in alloc['holdings'] if str(h['label']).lower() != 'cash']
        breaches = [h for h in rows if h['weight'] > limit + 1e-9]
        for h in rows:
            records.append({'scenario': alloc['scenario'], 'asset': h['label'], 'weight_pct': round(h['weight'], 2),
                            'issuer_limit_pct': limit, 'breached': h['weight'] > limit + 1e-9,
                            'human_review_required': h['weight'] > limit + 1e-9, 'policy_id': policy_source['policy_id'],
                            'source_page': policy_source['page'], 'formula': 'weight_pct > issuer_limit_pct', 'rule_version': RULE_VERSION})
        if rows:
            highlights.append(f"{alloc['scenario']}: {len(breaches)} of {len(rows)} holdings above the {limit:g}% "
                              f"single-issuer limit" + (" — human review required." if breaches else "."))
    escalation = needs_human_decision(_objective(request))
    if escalation:
        highlights.append('The request asks for an investment decision: policy requires a human reviewer; FinDoc never approves trades.')
    limitations = ['Limits use the reference investment policy pack and are an institutional mandate reference, not personal suitability advice.',
                    'One listed company is treated as one issuer. Differing policy limits require human review before any approval.']
    if high_risk:
        limitations.append('An aggressive preference is treated as a high-risk portfolio, so the stricter 5% limit applies.')
    if not records:
        limitations.append('No allocation was available to check against policy limits.')
    return {'available': bool(records) or escalation, 'records': records, 'highlights': highlights,
            'mandatory_escalation': escalation or any(r['breached'] for r in records), 'automatic_approval': False,
            'limitations': limitations, 'classification': 'Deterministic policy rule check; advisory only, never an approval.'}


def issuer_research(request: dict, state: dict, owner: str) -> dict:
    records, sources, limitations, highlights = [], [], [], []
    if request.get('source_mode') == 'indian_market':
        market_obs = (state.get('findings', {}).get('market') or {}).get('observations') or {}
        news = market_obs.get('market_news')
        if news:   # reuse Market's owned snapshot: no second paid search
            companies = news.get('companies') or []
            raw = news.get('sources') or []
            reused = True
        else:
            from app.data.web_research import search_company
            companies, raw, reused = [], [], False
            for symbol in (request.get('market_preferences') or {}).get('symbols', [])[:5]:
                got = search_company(symbol, 'news')
                companies.append({'symbol': symbol, **got})
                raw.extend({**s, 'symbol': symbol} for s in got.get('sources') or [])
        for c in companies:
            if not c.get('available'):
                limitations.append(f"{c.get('symbol')}: no verified original issuer news was retrieved. "
                                   + str(c.get('reason') or ''))
        for s in raw[:12]:
            item = {'symbol': s.get('symbol'), 'title': str(s.get('title') or '')[:200], 'url': s.get('url'),
                    'publisher': s.get('publisher'), 'publication_date': s.get('publication_date')}
            records.append(item)
            sources.append({'title': item['title'], 'url': item['url'], 'as_of': item['publication_date']})
        by_symbol: dict[str, int] = {}
        for r in records:
            by_symbol[r['symbol']] = by_symbol.get(r['symbol'], 0) + 1
        for sym, n in by_symbol.items():
            dated = sorted((r['publication_date'] for r in records if r['symbol'] == sym and r['publication_date']), reverse=True)
            highlights.append(f"{sym}: {n} original source{'s' if n != 1 else ''}"
                              + (f", latest dated {str(dated[0])[:10]}." if dated else ", publication dates not stated."))
        note = 'Reused the Market specialist news snapshot.' if reused else 'Public issuer news search (cached when recent).'
        limitations.append(note + ' Publisher text is untrusted narrative, not audited statement data.')
    else:
        from app.data.quarterly_results import quarterly_results
        found = quarterly_results(request.get('document_ids') or [], owner)
        for doc in found:
            for q in doc['quarters'][-4:]:
                rec = {'document_id': doc['document_id'], 'company': doc.get('document'), 'unit': doc.get('unit'), **q}
                records.append(rec)
            last = doc['quarters'][-1]
            parts = [f"{k.replace('_cr', '').replace('_', ' ')} ₹{v:,.0f} cr" for k, v in last.items()
                     if k.endswith('_cr') and isinstance(v, (int, float))]
            if parts:
                highlights.append(f"{doc.get('document')} {last.get('period', '')}: " + ', '.join(parts) + '.')
        if not found:
            limitations.append('No quarterly results were extracted from the selected reports; upload the stock-exchange '
                               'results filing to add issuer events.')
    return {'available': bool(records), 'records': records, 'sources': sources, 'highlights': highlights,
            'limitations': limitations, 'classification': 'Dated issuer events and results; not a forecast.'}


_FUND_PHRASE = re.compile(r"((?:[A-Z0-9][\w&'.-]*\s+){1,6}(?:Fund|ETF|FoF|Index Fund))\b")
_STOP = {'a', 'an', 'the', 'my', 'in', 'into', 'with', 'vs', 'versus', 'and', 'or', 'compare', 'invest', 'should', 'i',
         'is', 'buy', 'about', 'like', 'which', 'what', 'how', 'good', 'best', 'any'}


# A scheme named without the word "Fund": "Parag Parikh Flexi Cap", "Mirae Asset Large Cap", "Axis ELSS".
_SCHEME_PHRASE = re.compile(r"((?:[A-Z][\w&'.-]*\s+){1,4}(?:Flexi ?Cap|Large ?Cap|Mid ?Cap|Small ?Cap|Multi ?Cap|Large & Mid ?Cap|"
                            r"ELSS|Tax Saver|Bluechip|Focused|Value|Hybrid|Balanced Advantage|Liquid|Gilt|Index))\b")


def fund_names(text: str) -> list[str]:
    names = []
    for m in [*_FUND_PHRASE.finditer(text or ''), *_SCHEME_PHRASE.finditer(text or '')]:
        words = [w for w in m.group(1).split() if w.lower() not in _STOP]
        if len(words) >= 2 and words[0].lower() not in ('mutual', 'index', 'debt', 'liquid', 'nifty', 'sip'):
            name = ' '.join(words)
            if not any(name in n or n in name for n in names):
                names.append(name)
    if re.search(r'\bnifty\s*50\b.*\b(?:index fund|etf)\b|\b(?:index fund|etf)\b.*\bnifty\s*50\b', text or '', re.I) \
            and not any('nifty' in n.lower() for n in names):
        names.append('Nifty 50 Index Fund')
    return list(dict.fromkeys(names))[:3]


def fund_facts(request: dict, state: dict, owner: str) -> dict:
    from app.data.mutual_funds import fund_data
    names = fund_names(_objective(request))
    if not names:
        return {'available': False, 'reason': 'No scheme name was given.',
                'limitations': ['Name the mutual fund or ETF scheme (for example "Parag Parikh Flexi Cap Fund") to compare '
                                'its official NAV and returns; FinDoc does not pick a scheme for you.']}
    records, sources, highlights, limitations = [], [], [], []
    for name in names:
        got = fund_data(name)
        if not got.get('available'):
            limitations.append(f'{name}: {got.get("reason")}')
            continue
        scheme = got['scheme']
        rec = {'query': name, 'scheme': scheme.get('name'), 'code': scheme.get('code'), 'nav': scheme.get('nav'),
               'nav_date': scheme.get('nav_date'), 'category': scheme.get('category'), 'fund_house': scheme.get('fund_house'),
               'returns': got.get('returns') or {}}
        records.append(rec)
        sources.extend(got.get('sources') or [])
        limitations.extend(got.get('limitations') or [])
        ret = ', '.join(f"{k} {v['value_pct']:.2f}%" + (' a year' if k != '1y' else '') for k, v in rec['returns'].items())
        highlights.append(f"{rec['scheme']}: NAV ₹{float(rec['nav']):,.4f} on {rec['nav_date']}"
                          + (f"; {ret}." if ret else '; return history unavailable.'))
    return {'available': bool(records), 'records': records, 'sources': sources, 'highlights': highlights,
            'limitations': list(dict.fromkeys(limitations)),
            'classification': 'Official AMFI NAV and point-to-point returns; past performance only.'}


MACRO_SET = (('^NSEI', 'Nifty 50'), ('^INDIAVIX', 'India VIX'), ('INR=X', 'USD/INR'), ('GC=F', 'Gold'), ('BZ=F', 'Brent crude'))


def macro_indicators(request: dict, state: dict, owner: str) -> dict:
    from app.data.instruments import history
    records, sources, highlights, limitations = [], [], [], []
    for sym, label in MACRO_SET:
        got = history(sym, 365)
        pts = got.get('series') or []
        if not got.get('available') or len(pts) < 2:
            limitations.append(f'{label}: {got.get("reason") or "history unavailable"}')
            continue
        first, last = pts[0], pts[-1]
        change = (last['close'] - first['close']) / first['close'] * 100 if first['close'] else None
        records.append({'symbol': sym, 'label': label, 'unit': got.get('unit'), 'last': last['close'], 'as_of': last['date'],
                        'start': first['close'], 'start_date': first['date'], 'change_pct': round(change, 2) if change is not None else None,
                        'source': got.get('source'), 'url': got.get('url')})
        sources.append({'title': f'{label} daily closes · {got.get("source")}', 'url': got.get('url'), 'as_of': last['date']})
        if change is not None:
            highlights.append(f"{label}: {last['close']:,.2f} ({got.get('unit')}) on {last['date']}, "
                              f"{'up' if change >= 0 else 'down'} {abs(change):.2f}% from {first['date']}.")
    limitations.append('RBI policy rate, CPI inflation and government bond yields are not in FinDoc\'s verified data feeds; '
                       'check the latest RBI and MOSPI releases before relying on a rate view.')
    return {'available': bool(records), 'records': records, 'sources': sources, 'highlights': highlights,
            'limitations': limitations, 'classification': 'Dated market-implied macro backdrop; not an economic forecast.'}


def goal_projection(request: dict, state: dict, owner: str) -> dict:
    from app.finance import calculators
    prefs = request.get('market_preferences') or {}
    records, highlights, limitations = [], [], []
    stated = calculators.from_text(_objective(request))
    if stated and stated.get('kind') in ('sip', 'lumpsum', 'goal_sip', 'real_value', 'fd', 'rd', 'ppf'):
        result = calculators.run(stated)
        if result.get('available', True) and result.get('value') is not None:
            records.append({'basis': 'your stated rate', 'kind': stated['kind'], 'inputs': result.get('inputs') or stated,
                            'value': result['value'], 'invested': result.get('invested'), 'formula': result.get('formula'),
                            'is_forecast': False})
            highlights.append(f"At your stated {stated.get('rate_pct')}% a year: {calculators.summary(result)}")
    obs = (state.get('findings', {}).get('portfolio') or {}).get('observations') or {}
    alloc = obs.get('market_allocations') or obs.get('optimize_allocations') or {}
    amount = prefs.get('investment_amount')
    monthly = stated.get('amount') if stated and stated.get('kind') == 'sip' else None
    for s in alloc.get('scenarios') or []:
        pct, months = s.get('estimated_horizon_return_pct'), s.get('horizon_months')
        if not s.get('feasible') or pct is None or not months:
            continue
        annual = ((1 + pct / 100) ** (12 / months) - 1) * 100
        rec = {'basis': 'historical illustration', 'scenario': s.get('name'), 'horizon_months': months,
               'historical_horizon_return_pct': round(pct, 2), 'implied_annual_pct': round(annual, 2),
               'formula': '(1 + horizon return) ** (12 / months) - 1', 'is_forecast': False}
        if amount:
            rec['lumpsum_end_value'] = round(amount * (1 + pct / 100), 2)
            rec['lumpsum_amount'] = amount
        if monthly:
            sip = calculators.sip(monthly, annual, months / 12)
            rec.update({'sip_monthly': monthly, 'sip_value': round(sip['value'], 2), 'sip_invested': round(sip['invested'], 2),
                        'sip_formula': sip['formula']})
        records.append(rec)
        line = f"{str(s.get('name')).title()} scenario: past prices imply {annual:.2f}% a year over {months} months"
        if amount:
            line += f"; ₹{amount:,.0f} would have become ₹{rec['lumpsum_end_value']:,.0f}"
        if monthly:
            line += f"; ₹{monthly:,.0f} a month would have become ₹{rec['sip_value']:,.0f}"
        highlights.append(line + ' (historical illustration, not a forecast).')
    if not records:
        limitations.append('No amount, contribution or rate was available to project; state an amount and horizon '
                           '(for example "₹10,000 a month for 10 years").')
    limitations.append('Historical-price illustrations assume past weekly returns repeat; actual returns can be lower, '
                       'including losses. Taxes, costs and inflation are not deducted.')
    return {'available': bool(records), 'records': records, 'highlights': highlights, 'limitations': limitations,
            'classification': 'Goal arithmetic on stated or historical inputs; not a forecast or advice.'}


def data_quality_check(request: dict, state: dict, owner: str) -> dict:
    obs = (state.get('findings', {}).get('fundamental') or {}).get('observations') or {}
    rows, excluded = [], []
    for tool, o in obs.items():
        if not isinstance(o, dict):
            continue
        rows.extend(r for r in o.get('records') or [] if isinstance(r, dict))
        excluded.extend(str(l) for l in o.get('limitations') or [] if re.search(r'excluded|not extracted|unavailable|incomplete', str(l), re.I))
    by_entity: dict[str, dict[str, Any]] = {}
    for r in rows:
        ent = str(r.get('entity') or r.get('symbol') or r.get('documentId') or 'unknown')
        e = by_entity.setdefault(ent, {'records': 0, 'with_page': 0, 'units': {}, 'scopes': set(), 'metrics': set()})
        e['records'] += 1
        ev = r.get('evidence') or []
        if ev and all(x.get('page') for x in ev):
            e['with_page'] += 1
        e['units'].setdefault(str(r.get('metricId')), set()).add(str(r.get('unit')))
        if r.get('scope'):
            e['scopes'].add(str(r['scope']))
        e['metrics'].add(str(r.get('metricId') or '').lower())
    records, highlights = [], []
    for ent, e in by_entity.items():
        mixed_units = sorted(m for m, u in e['units'].items() if len(u) > 1)
        has = lambda pat: any(re.search(pat, m) for m in e['metrics'])
        missing = [n for n, p in (('revenue', r'revenue|total income'), ('net profit', r'net (?:income|profit)|profit after'),
                                  ('operating cash flow', r'operating cash')) if not has(p)]
        rec = {'entity': ent, 'records': e['records'], 'records_with_page': e['with_page'],
               'page_coverage_pct': round(e['with_page'] / e['records'] * 100, 1) if e['records'] else 0.0,
               'mixed_unit_metrics': mixed_units, 'scopes': sorted(e['scopes']), 'core_metrics_missing': missing}
        records.append(rec)
        line = f"{ent}: {e['records']} statement values, {rec['page_coverage_pct']:.0f}% with a source page"
        if missing:
            line += '; not extracted: ' + ', '.join(missing)
        if len(e['scopes']) > 1:
            line += '; both ' + ' and '.join(sorted(e['scopes'])) + ' figures present (kept separate)'
        if mixed_units:
            line += f'; {len(mixed_units)} metric(s) reported in more than one unit'
        highlights.append(line + '.')
    if excluded:
        highlights.append(f'{len(excluded)} value(s) were excluded or not extracted by the Fundamental checks.')
    return {'available': bool(records), 'records': records, 'excluded': excluded[:20], 'highlights': highlights,
            'review_required': bool(excluded) or any(r['mixed_unit_metrics'] for r in records),
            'limitations': ['A value that was not extracted is not proof the filing omits it; a reviewer checks the PDF page.'],
            'classification': 'Deterministic extraction and reconciliation check over the governed ledger.'}


# ---------------------------------------------------------------- verification -------------------------------

_DETERMINISTIC = ('policy_compliance', 'goal_projection', 'data_quality_check')


def verify(agent: str, finding: dict, request: dict, state: dict, owner: str) -> list[str]:
    tool = EXTRA_TOOLS[agent]
    obs = (finding.get('observations') or {}).get(tool)
    if not isinstance(obs, dict) or 'available' not in obs:
        return [f'{agent}: required tool {tool} returned no observation']
    issues = []
    if tool in _DETERMINISTIC and invoke(tool, request, state, owner) != obs:
        issues.append(f'{agent}: observation differs from a fresh deterministic recalculation over validated inputs')
    if tool == 'policy_compliance':
        if obs.get('automatic_approval') is not False:
            issues.append('compliance: automatic approval is never permitted')
        if any(not r.get('policy_id') or not r.get('source_page') for r in obs.get('records', [])):
            issues.append('compliance: a policy check lacks its policy identity or page')
    if tool == 'goal_projection' and any(r.get('is_forecast') is not False or not r.get('formula') for r in obs.get('records', [])):
        issues.append('planning: every projection must carry its formula and be labelled a non-forecast illustration')
    if tool in ('fund_facts', 'macro_indicators') and obs.get('available') and not obs.get('sources'):
        issues.append(f'{agent}: figures without a dated source')
    return issues


def draft_sections(findings: dict) -> list[dict]:
    out = []
    for agent in EXTRA_AGENTS:
        f = findings.get(agent)
        if not f:
            continue
        obs = (f.get('observations') or {}).get(EXTRA_TOOLS[agent]) or {}
        out.append({'agent': agent, 'label': LABELS[agent], 'summary': f.get('summary', ''),
                    'highlights': obs.get('highlights', [])[:8], 'sources': obs.get('sources', [])[:8],
                    'limitations': obs.get('limitations', [])[:4], 'review_required': bool(obs.get('mandatory_escalation') or obs.get('review_required'))})
    return out
