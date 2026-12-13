"""Portfolio Manager planning and synthesis; model decisions stay in the shared client."""
import re
from .prompts import PROMPTS
from . import agents
from .schemas import Plan

def _unsupported_cash_claims(state, recommendation):
    """A positive issuer cash-generation claim needs that issuer's cash-flow row."""
    observation = state.get('findings', {}).get('fundamental', {}).get('observations', {})
    records = [r for tool in observation.values() for r in tool.get('records', [])]
    text = re.sub(r'[\u2010-\u2015]', '-', recommendation)
    claim = re.compile(r'\bcash[-\s]+generati(?:ve|ng)\b|\bgenerates?\s+(?:positive\s+|strong\s+)?cash\b|\b(?:positive operating|strong)\s+cash[-\s]+flows?\b', re.I)
    issues = []
    symbols = (state.get('request', {}).get('market_preferences') or {}).get('symbols', [])
    from .universe import UNIVERSE
    for symbol in symbols:
        names = [symbol, UNIVERSE.get(symbol, {}).get('name', '')]
        sentences = [s for s in re.split(r'[.!?;]', text) if claim.search(s)
                     and any(n and re.search(r'(?<!\w)' + re.escape(n) + r'(?!\w)', s, re.I) for n in names)]
        if not sentences:
            continue
        cash_rows = [r for r in records if r.get('symbol') == symbol
                     and r.get('scope') != 'segment'
                     and re.search(r'operating cash flow|free cash flow|cash flow from operations|net cash.*operating', str(r.get('metricId', '')), re.I)
                     and '%' not in str(r.get('unit', ''))]
        if not any(isinstance(r.get('value'), (int, float)) and r['value'] > 0 for r in cash_rows):
            issues.append(symbol + ': positive cash generation is not established by its supplied cash-flow evidence')
    return issues


def plan(request):
    data=dict(request)
    allowed={float(v) for v in re.findall(r'(\d+(?:\.\d+)?)\s*%',request.get('objective',''))}
    allowed.update(float(h['weight']) for h in request.get('holdings',[]))
    allowed.update(float(v) for v in (request.get('market_preferences') or {}).get('weights',{}).values())
    if request.get('demand_shock_pct') is not None:allowed.add(float(request['demand_shock_pct']))
    expected = {'fundamental': set(), 'market': set(), 'risk': {'fundamental', 'market'}, 'portfolio': {'fundamental', 'risk'}}
    for attempt in range(2):
        result=agents.model_json(PROMPTS['manager_plan'],data,Plan)
        proposed={float(v) for t in result.tasks for v in re.findall(r'(\d+(?:\.\d+)?)\s*%',t.purpose)}
        actual={t.agent:set(t.dependencies) for t in result.tasks}
        if proposed-allowed:
            issue='Manager introduced a percentage assumption absent from the authorized request'
            feedback='Remove percentage assumptions absent from the request. Do not import a demand shock from another analysis. Keep task purposes qualitative; tools will provide numerical observations.'
        elif len(result.tasks)!=4 or actual!=expected:
            issue='Manager plan violates the validated dependency contract'
            feedback='Return exactly one task for each specialist. Dependencies must be fundamental: [], market: [], risk: [fundamental, market], portfolio: [fundamental, risk]. Preserve the user objective and source boundaries.'
        else:break
        if attempt:raise ValueError(issue)
        data['previous_contract_error']=feedback
    return {t.agent: {**t.model_dump(), 'status': 'pending', 'attempts': 0} for t in result.tasks}

def synthesize(state):
    request=state['request']
    symbols=(request.get('market_preferences') or {}).get('symbols',[])
    if request.get('source_mode')=='indian_market' and symbols==['JIOPLATFORMS']:
        # No verified traded listing/history exists in the tool contract. Do not
        # let general model knowledge turn an IPO disclosure into a buy forecast.
        observation=state['findings']['fundamental']['observations'].get('company_fundamentals',{})
        disclosed=any(row.get('symbol')=='JIOPLATFORMS' and row.get('scope')=='IPO disclosure' for row in observation.get('records',[]))
        text=('Your request concerns Jio Platforms and its IPO, which is different from Jio Financial Services. '
              +('The official dated disclosure provides offer terms, shown with their source below. ' if disclosed else 'Official IPO offer terms could not be verified in this execution. ')
              +'A verified traded listing, sufficient price history and a complete financial valuation are unavailable in this assessment, so a future investment value cannot be estimated from the evidence. '
              +'There is not enough verified evidence here to support a buy decision. Review the latest prospectus, company finances and issue valuation before deciding; the entire amount would depend on one company.')
        return {'recommendation':text,'evidence_document_ids':request['document_ids'],'evidence_market_symbols':['JIOPLATFORMS'],'synthesis_mode':'Evidence-limited IPO policy summary from validated tool observations; no model return forecast.'}
    from .summary import price_only_assessment
    limited=price_only_assessment(request,state)
    if limited:
        return {'recommendation':limited,'evidence_document_ids':request['document_ids'],'evidence_market_symbols':symbols,
                'synthesis_mode':'Price-only policy summary from validated observations; no unsupported company-business claims.'}
    data = {'qa_reasoning_fixture': state['request'].get('qa_reasoning_fixture', False),
            'user_profile_preferences_not_evidence':state['request'].get('_user_profile',''),
            'authorized_document_ids': state['request']['document_ids'],
            'authorized_market_symbols': (state['request'].get('market_preferences') or {}).get('symbols', []),
            'source_mode': state['request'].get('source_mode', 'reports'),
            'objective': state['request']['objective'], 'horizon': state['request']['horizon'],
            'findings': agents.compact_findings(state['findings']),
            'correction_feedback': {'issues':state.get('issues',[]),'critic':state.get('critique',{})}}
    for attempt in range(2):
        result = agents.model_json(PROMPTS['manager_synthesis'], data, agents.Synthesis)
        numeric = bool(re.search(r'\d', result.recommendation))
        cash_issues = _unsupported_cash_claims(state, result.recommendation)
        if not numeric and not cash_issues:
            break
        if attempt:
            raise ValueError('Manager numeric prose must use the governed evidence ledger' if numeric
                             else 'Manager cash-generation claim lacks issuer cash-flow evidence')
        # Reword prose only; never strip, recalculate or replace governed values.
        # Schema/transport repairs remain bounded by the shared model client.
        data['previous_contract_error'] = ('The recommendation contained numerals. Rewrite it qualitatively using words only; '
                                           'omit years, amounts, percentages, numbered lists and numbered references. '
                                           'Keep numerical observations in the separate evidence ledger and preserve limitations.' if numeric else
                                           'Remove unsupported issuer cash-generation claims: ' + '; '.join(cash_issues) +
                                           '. Reported profit or revenue does not establish cash generation. Discuss only observed accounting metrics; '
                                           'do not substitute another company cash-flow row. Preserve the evidence ledger and disclose the missing cash-flow support.')
    if state['request'].get('source_mode')=='indian_market':
        allowed=set(state['request']['market_preferences']['symbols'])
        if set(result.evidence_document_ids)-set(state['request']['document_ids']) or not result.evidence_market_symbols or set(result.evidence_market_symbols)-allowed:
            raise ValueError('Manager market evidence must reference only selected Indian symbols.')
    elif not result.evidence_document_ids or set(result.evidence_document_ids)-set(state['request']['document_ids']):
        raise ValueError('Manager cited evidence outside the source boundary')
    return result.model_dump()
