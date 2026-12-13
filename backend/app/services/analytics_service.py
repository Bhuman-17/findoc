"""Shared governed analytics facade; callers enforce source and user boundaries."""
from app.skills.registry import invoke


def statement_skills(observation: dict, *, workspace='research', role='research', tool_id='company_fundamentals', trace_id=None) -> dict:
    records = observation.get('records', [])
    evidence = [e for r in records for e in r.get('evidence', [])]
    payload = {'symbol': observation.get('symbol', 'AUTHORIZED_STATEMENTS'), 'records': records,
        'evidence': evidence, 'limitations': observation.get('limitations', [])}
    results = [invoke(skill, payload, workspace=workspace, role=role, tool_id=tool_id, trace_id=trace_id)
        for skill in ('statement-ratios', 'earnings-quality')]
    return {**observation, 'skill_results': results}


def portfolio_analysis(preferences: dict, assumptions: dict, *, workspace='portfolio', role='research', snapshot=None) -> dict:
    from app.finance.market_analysis import histories
    from app.core.settings import settings
    snapshot = snapshot if snapshot is not None else histories(preferences) if settings.financial_skills_enabled else {'available':False,'histories':[],'limitations':[]}
    payload = {'symbol': ','.join(preferences['symbols']), 'snapshot': snapshot, 'assumptions': assumptions,
        'currency': next(iter(snapshot.get('histories', [])), {}).get('currency'),
        'evidence': [{k: h.get(k) for k in ('symbol','source','url','exchange','provider_symbol','as_of','fetched_at','currency')}
            for h in snapshot.get('histories', [])], 'limitations': snapshot.get('limitations', [])}
    return invoke('portfolio-tail-risk', payload, workspace=workspace, role=role, tool_id='market_risk')


def valuation_analysis(scenario: dict, *, workspace='valuation', role='research', trace_id=None) -> dict:
    payload = {'symbol': scenario['company'], 'currency': scenario['currency'], 'as_of': scenario['valuation_date'],
        'scenario': scenario, 'evidence': [{'source': 'Explicit user assumptions', 'classification': 'USER_ASSUMPTION',
            'as_of': scenario['valuation_date'], 'label': scenario['assumption_label']}]}
    return invoke('assumption-dcf', payload, workspace=workspace, role=role, tool_id='valuation_scenario',trace_id=trace_id)


def skill_report(skill: dict) -> dict:
    from app.investment.report import FinancialReport, EvidenceAssessment
    available = skill['available']
    output = skill['output']
    valuation = skill['skill_id']=='assumption-dcf'
    report = FinancialReport(conclusion=(
        'Explicit-assumption FCFF valuation. This is a user-defined scenario, not an independently established company fair value.'
        if valuation else 'Historical constant-weight portfolio risk from aligned weekly adjusted returns. These observations are not forecasts.'),
        assessment=EvidenceAssessment(execution='verified', evidence='limited' if valuation or not available else 'sufficient_for_scoped_research',
            material_gaps=skill['limitations'] if not available else [],
            disclosures=output.get('limitations', []), meaning='Local governed calculation; no Investment Board or language-model analysis was run.'),
        skill_results=[skill])
    if valuation:
        report.valuation = output if available else {}
    else:
        report.portfolio_risk = output if available else {}
    from app.services.financial_insights import report_insights
    result=report.model_dump()
    result['analyst_observations']=report_insights(result)
    if result['analyst_observations']:result['conclusion']=result['analyst_observations'][0]['text']
    return result
