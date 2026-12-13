"""Validated research delivery from the owned tool ledger, without extra model calls.

Execution, evidence, unavailable calculations and normal disclosures are distinct.
This is an additive read model: stored state and legacy statuses are never rewritten.
"""
from collections import defaultdict
from decimal import Decimal
import math
import re
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator

AGENTS = ('fundamental', 'market', 'risk', 'portfolio')


class KPI(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    entity: str
    metric: str
    period: str
    scope: str
    unit: str
    value: float
    definition: str
    status: str
    segment: str = ''
    evidence: list[dict] = Field(min_length=1)
    formula: str | None = None


class ResearchChart(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    title: str
    kind: Literal['line', 'bar']
    unit: str
    data: list[dict] = Field(min_length=1)
    evidence: list[dict] = Field(min_length=1)
    note: str = ''

    @field_validator('data')
    @classmethod
    def finite_points(cls,rows):
        if len(rows)>5000 or any(not isinstance(p.get('label'),str) or isinstance(p.get('value'),bool) or not isinstance(p.get('value'),(int,float)) or not math.isfinite(p['value']) for p in rows):
            raise ValueError('Charts require finite labelled numeric source points')
        if len({p['label'] for p in rows})!=len(rows):raise ValueError('Ambiguous duplicate chart periods')
        return rows


class EvidenceAssessment(BaseModel):
    execution: Literal['pending', 'verified', 'review_required']
    evidence: Literal['pending', 'sufficient_for_scoped_research', 'limited']
    material_gaps: list[str] = Field(default_factory=list)
    optional_observations: list[str] = Field(default_factory=list)
    disclosures: list[str] = Field(default_factory=list)
    calculations: dict[str, bool] = Field(default_factory=dict)
    meaning: str = 'Evidence sufficiency applies to this scoped research, not a full audit, valuation or personal suitability approval.'


class FinancialReport(BaseModel):
    valuation: dict = Field(default_factory=dict)
    portfolio_risk: dict = Field(default_factory=dict)
    financial_analysis: list[dict] = Field(default_factory=list)
    analyst_observations: list[dict] = Field(default_factory=list)
    tail_risk: list[dict] = Field(default_factory=list)
    skill_results: list[dict] = Field(default_factory=list)
    version: str = '1.0'
    conclusion: str
    assessment: EvidenceAssessment
    kpis: list[KPI] = Field(default_factory=list)
    charts: list[ResearchChart] = Field(default_factory=list)
    company_assessment: list[dict] = Field(default_factory=list)
    market_and_risk: list[dict] = Field(default_factory=list)
    sources: list[dict] = Field(default_factory=list)
    news: list[dict] = Field(default_factory=list)
    news_status: dict = Field(default_factory=dict)


def observations(state):
    for role, finding in state.get('findings', {}).items():
        for tool, obs in finding.get('observations', {}).items():
            if tool != 'validated_findings':
                yield role, tool, obs


def _category(metric):
    label = re.sub(r'[^a-z ]', ' ', metric.lower())
    if any(x in label for x in ('revenue', 'turnover', 'interest earned', 'interest income')): return 'revenue'
    if any(x in label for x in ('net income', 'net profit', 'profit after tax')): return 'profit'
    if 'operating cash flow' in label: return 'cash_flow'
    if 'total assets' in label: return 'assets'
    if 'debt' in label or 'borrowings' in label: return 'debt'
    return label.strip()


def assessment(request, state):
    findings = state.get('findings', {})
    complete = all(findings.get(a, {}).get('validated') is True for a in AGENTS)
    approved = state.get('critique', {}).get('approved') is True
    execution = 'verified' if complete and approved else 'review_required' if state.get('status') == 'needs_review' else 'pending'
    gaps, optional, disclosures, calculations = [], [], [], {}
    obs = {tool: value for _, tool, value in observations(state)}
    market = request.get('source_mode') == 'indian_market'
    fundamental = obs.get('company_fundamentals' if market else 'report_metrics', {})
    groups = defaultdict(set)
    for row in fundamental.get('records', []):
        if row.get('scope', 'consolidated') == 'consolidated' and row.get('evidence'):
            groups[row.get('symbol') if market else row.get('documentId')].add(_category(row.get('metricId', '')))
    selected = (request.get('market_preferences') or {}).get('symbols', []) if market else request.get('document_ids', [])
    for company in selected:
        for kind in ('revenue', 'profit'):
            if kind not in groups[company]: gaps.append(f'{company}: verified consolidated {kind} evidence unavailable.')
        # A financial investment assessment needs cash-flow support; do not confuse
        # a tool that returned one metric with complete financial coverage.
        if 'cash_flow' not in groups[company]: gaps.append(f'{company}: consolidated operating cash flow is not extracted/verified.')
        if re.search(r'\b(?:debt|borrowings)\b',request.get('objective',''),re.I) and 'debt' not in groups[company]:
            gaps.append(f'{company}: requested consolidated debt evidence is not extracted/verified.')
    if re.search(r'\b(?:latest|current|today|fresh)\b',request.get('objective',''),re.I):
        for company in fundamental.get('companies',[]):
            if company.get('filing_year',0)<company.get('discovery',{}).get('latest_year',0):
                gaps.append(f"{company.get('symbol')}: the latest discovered filing was not extracted; dated older evidence is shown.")
    required = {'market_history', 'market_risk', 'market_allocations'} if market else set()
    from .tools import required_tools
    if market and 'market_news' in required_tools(request,'market'):
        required.add('market_news')
        news=obs.get('market_news')
        if news is None:gaps.append('market_news: explicitly requested public news was not attempted.')
        elif news.get('available'):
            from app.data.web_research import publication_age_days
            for symbol in selected:
                articles=[a for a in news.get('sources',[]) if a.get('symbol')==symbol]
                if not articles:gaps.append(symbol+': requested original company news was not retrieved.')
                elif not any((age:=publication_age_days(a.get('publication_date'))) is not None and age<=31 for a in articles):
                    gaps.append(symbol+': no original article with a verified publication date in the past thirty-one days; retrieved dated/undated context is shown separately.')
    if not market and request.get('holdings'): required |= {'portfolio_exposure', 'optimize_allocations'}
    if not market and request.get('allow_market'): required.add('market_context')
    for _, tool, value in observations(state):
        if tool in ('market_risk', 'market_allocations', 'financial_ratios', 'optimize_allocations'):
            calculations[tool] = bool(value.get('available'))
        if not value.get('available'):
            reason = value.get('reason') or value.get('error') or '; '.join(value.get('limitations', [])) or 'Observation unavailable.'
            (gaps if tool in required else optional).append(f'{tool}: {reason}')
        disclosures.extend(value.get('limitations', []))
    # A request for fair value cannot pass as complete merely because earnings and
    # prices exist; the existing tools do not establish intrinsic valuation.
    if re.search(r'\b(?:fair value|intrinsic value|valuation|undervalued|overvalued|price target)\b', request.get('objective', ''), re.I):
        gaps.append('The supplied tools do not establish an independently verified forward valuation or price target.')
    if request.get('demand_shock_pct') is not None:
        gaps.append('Demand-to-profit/cash-flow/stock-return effects lack a verified model; only the disclosed revenue sensitivity is available.')
    if state.get('critique') and not approved: gaps.extend(state['critique'].get('issues') or ['Critic approval is outstanding.'])
    return EvidenceAssessment(execution=execution, evidence='limited' if gaps else 'sufficient_for_scoped_research' if execution == 'verified' else 'pending',
        material_gaps=list(dict.fromkeys(gaps)), optional_observations=list(dict.fromkeys(optional)),
        disclosures=list(dict.fromkeys(disclosures)), calculations=calculations)


def build_report(request, state, conclusion=''):
    assessed = assessment(request, state)
    report = FinancialReport(conclusion=conclusion or 'Evidence is being checked. No final investment conclusion is approved.', assessment=assessed)
    if assessed.execution != 'verified': return report.model_dump()
    return render_report(report, list(observations(state)))


def render_report(report, items):
    """Render an already verified scoped ledger; never runs or simulates agents."""
    seen, sources, series = set(), {}, defaultdict(list)
    for role, tool, obs in items:
        for skill in obs.get('skill_results', []):
            if skill['skill_id'] in ('statement-ratios','earnings-quality','portfolio-tail-risk','assumption-dcf'):
                report.skill_results.append(skill)
                if skill.get('available') and skill['skill_id']=='assumption-dcf':
                    report.valuation=skill['output']
                elif skill.get('available') and skill['skill_id']=='portfolio-tail-risk':
                    report.portfolio_risk=skill['output']
                elif skill.get('available'):
                    report.financial_analysis.append({'skill_id':skill['skill_id'],**skill['output']})
        for row in obs.get('records', []):
            evidence = row.get('evidence') or []
            if not evidence or not row.get('unit') or not row.get('period') or not row.get('metricId'): continue
            if row.get('value') is None or isinstance(row['value'], bool): continue
            try:
                if not math.isfinite(float(row['value'])): continue
            except (ValueError, TypeError): continue
            if any(not (e.get('documentId') and e.get('page') or e.get('url') and e.get('as_of')) for e in evidence): continue
            key = (row.get('documentId') or row.get('symbol'), row['metricId'], row['period'], row.get('scope', 'consolidated'), row.get('definition', row['metricId']), row['unit'], row.get('segment', ''))
            if key in seen: continue
            seen.add(key)
            kpi = KPI(entity=row.get('entity') or str(key[0]), metric=row['metricId'], period=str(row['period']), scope=row.get('scope', 'consolidated'),
                unit=row['unit'], value=row['value'], definition=row.get('definition') or row['metricId'], status=row.get('status', 'reported'), segment=row.get('segment',''), evidence=evidence, formula=row.get('formula'))
            report.kpis.append(kpi)
            for e in evidence: sources[(e.get('documentId'),e.get('url'),e.get('page'),e.get('as_of'))] = e
            if tool in ('report_metrics', 'company_fundamentals') and not kpi.segment and kpi.scope!='segment':
                series[(kpi.entity, kpi.metric, kpi.scope, kpi.unit, kpi.definition)].append(kpi)
    for key, rows in series.items():
        # Plot annual series only. Quarterly/H1 rows are useful KPIs, but must not
        # be connected to annual totals or compared as equivalent durations.
        annual = [r for r in rows if re.fullmatch(r'FY20\d{2}', r.period)]
        if len({r.period for r in annual}) < 2: continue
        if _category(key[1]) not in ('revenue', 'profit', 'cash_flow'): continue
        report.charts.append(ResearchChart(title=f'{key[0]} - {key[1]}', kind='line', unit=key[3],
            data=[{'label':r.period, 'value':r.value} for r in sorted(annual,key=lambda r:r.period)], evidence=[e for r in annual for e in r.evidence], note=f'{key[2]}; {key[4]}. Dated statement observations.'))
    for _, tool, obs in items:
        if tool == 'market_news':
            report.news_status={'requested':True,'provider':'Tavily','provider_requests':obs.get('provider_requests',0),
                'articles_retrieved':len(obs.get('sources',[])),'limitations':obs.get('limitations',[]),
                'provider_results':[{k:c.get(k) for k in ('symbol','attempted','provider_accepted','http_status','reason','retry_count','source_attempts')} for c in obs.get('companies',[])]}
            for article in obs.get('sources',[]):
                report.news.append({k:article.get(k) for k in ('symbol','title','url','publisher','publication_date','search_publication_date','date_basis','retrieved_at','excerpt','classification')})
                sources[(None,article['url'],None,article.get('publication_date'))]={
                    'url':article['url'],'symbol':article.get('symbol'),'source':article.get('title'),
                    'publisher':article.get('publisher'),'publication_date':article.get('publication_date'),
                    'retrieved_at':article.get('retrieved_at'),'source_type':'PUBLIC_NEWS'}
        if tool == 'market_history':
            report.skill_results.extend(obs.get('skill_results', []))
            for skill in obs.get('skill_results', []):
                if skill.get('skill_id')=='historical-tail-risk' and skill.get('available'):
                    tail=skill['output']
                    report.tail_risk.append({**tail,'input_fingerprint':skill['input_fingerprint'],'evidence':skill['evidence']})
                    report.charts.append(ResearchChart(title=tail['symbol']+' - historical weekly tail returns',kind='bar',unit='%',
                        data=[{'label':label,'value':tail[key]} for key,label in (
                            ('historical_var_95_pct','VaR: 5th percentile'),('expected_shortfall_95_pct','Expected shortfall'),('worst_week_return_pct','Worst observed week'))],
                        evidence=skill['evidence'],note='Signed historical weekly returns: negative means loss. Not a daily estimate or forecast.'))
                if not skill.get('available'):
                    report.assessment.optional_observations.extend(skill.get('limitations', []))
            for technical in obs.get('technical_observations',[]):
                if technical.get('available'):report.market_and_risk.append({'title':technical['symbol']+' weekly technical observations',**technical})
            for h in obs.get('histories', []):
                if not h.get('available') or len(h.get('series', [])) < 2: continue
                evidence = [{'url':h.get('url'), 'as_of':h.get('as_of'), 'source':h.get('source'), 'symbol':h.get('symbol')}]
                if not evidence[0]['url']: continue
                report.charts.append(ResearchChart(title=f"{h['entity']} - adjusted weekly price",kind='line',unit=h.get('currency','Currency not verified'),
                    data=[{'label':p['date'],'value':p['adjusted_close']} for p in h['series']],evidence=evidence,
                    note=f"{h.get('exchange', '')}; source as of {h.get('as_of')}. Not a live quote or forecast."))
        if tool == 'market_risk' and obs.get('available'):
            report.market_and_risk.append({'title':'Measured historical price risk','method':obs.get('method'), 'as_of':obs.get('as_of'), 'volatility_pct':obs.get('annualised_volatility_pct', {})})
            risk_sources=[e for e in sources.values() if e.get('symbol') in obs.get('annualised_volatility_pct',{}) and e.get('url') and not e.get('page') and e.get('source_type')!='PUBLIC_NEWS']
            if risk_sources:
                report.charts.append(ResearchChart(title='Historical annualised price volatility',kind='bar',unit='%',data=[{'label':s,'value':v} for s,v in obs.get('annualised_volatility_pct',{}).items()],evidence=risk_sources,note='Sample weekly returns, annualised by 52; past variation, not predicted risk.'))
    for (entity, metric, scope, unit, definition), rows in series.items():
        annual = sorted([r for r in rows if re.fullmatch(r'FY20\d{2}', r.period)],key=lambda r:r.period)
        if len(annual)<2 or _category(metric) not in ('revenue','profit','cash_flow'):continue
        previous,current=annual[-2:]
        if int(current.period[2:])-int(previous.period[2:])!=1 or previous.value==0:continue
        change=(Decimal(str(current.value))-Decimal(str(previous.value)))/abs(Decimal(str(previous.value)))*100
        report.company_assessment.append({'entity':entity,'metric':metric,'scope':scope,'period':current.period,
            'text':f'{metric} changed by {change:.2f}% from {previous.period} to {current.period}. This describes reported accounts, not future share returns.',
            'formula':'(current - previous) / abs(previous) * 100', 'inputs':[previous.model_dump(), current.model_dump()]})
    report.sources=list(sources.values())
    from app.services.financial_insights import report_insights
    result=report.model_dump()
    result['analyst_observations']=report_insights(result)
    return result
