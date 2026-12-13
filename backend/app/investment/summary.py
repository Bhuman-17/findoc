"""Plain-language delivery from the same authorized governed execution ledger."""
from .universe import UNIVERSE
from decimal import Decimal, ROUND_HALF_UP



def price_only_assessment(request,state):
    """Missing statement evidence cannot substantiate company-specific business claims."""
    if request.get('source_mode')!='indian_market':return None
    findings=state.get('findings',{})
    fundamental=findings.get('fundamental',{}).get('observations',{}).get('company_fundamentals',{})
    if fundamental.get('available') is not False or fundamental.get('records'):return None
    symbols=(request.get('market_preferences') or {}).get('symbols',[])
    if symbols==['JIOPLATFORMS']:return None  # Retain the issuer-specific evidence-limited IPO synthesis.
    names=', '.join(UNIVERSE.get(symbol,{}).get('name',symbol) for symbol in symbols)
    market=findings.get('market',{}).get('observations',{}).get('market_history',{})
    has_history=bool(market.get('available'))
    available='Adjusted weekly stock-price history was retrieved.' if has_history else 'Complete verified stock-price history was not available.'
    return (f'The selected company research concerns {names}. {available} '
            + ('You chose price-history-only research. This is not an investment recommendation; company financial recommendations are excluded. ' if request.get('financial_evidence_choice')=='price_only' else 'Matching verified company financial statements were not retrieved, so profits, debt, valuation and company-specific reasons to invest cannot be assessed from this evidence. ')
            + ('Any historical illustration below describes past price behaviour under stated assumptions; it is not an investment recommendation or a prediction. Consider concentration risk and the recorded historical price volatility. ' if has_history else 'No historical price illustration or measured volatility can be provided from this missing history. ')
            + 'Obtain matching issuer financial statements before deciding. '
            + market_news_summary(state))


def market_news_summary(state):
    news=state.get('findings',{}).get('market',{}).get('observations',{}).get('market_news')
    if news is None:return ''
    if news.get('sources'):
        return ('Original company news pages were retrieved and are linked in Latest Company Developments / Market News. '
                'Check their publication dates; news context does not replace the missing financial statements or predict investment returns.')
    return 'Requested company news could not be verified. The specific search/source limitation is shown in Market News; no news-based investment claim is made.'


def user_summary(request,state,status):
    prefs=request.get('market_preferences') or {}
    names=[UNIVERSE.get(s,{}).get('name',s) for s in prefs.get('symbols',[])]
    amount=prefs.get('investment_amount');months=prefs.get('horizon_months')
    subject=', '.join(names) if names else 'the selected company reports'
    question=f"Researching {subject}"
    if amount is not None:question+=f" with INR {amount:,.2f}"
    if months:question+=f" over {months} months"
    draft=state.get('draft') or {}
    allocation=draft.get('allocation') or ((state.get('findings') or {}).get('portfolio') or {}).get('observations',{}).get('market_allocations',{})
    estimates=[{'name':s['name'],'return_pct':s.get('estimated_horizon_return_pct'),'end_value_inr':s.get('estimated_end_value_inr'),'horizon_months':s.get('horizon_months')} for s in allocation.get('scenarios',[]) if s.get('feasible') and s.get('estimated_horizon_return_pct') is not None]
    limits=list(draft.get('limitations') or [])
    mismatch=False
    if request.get('source_mode')=='indian_market':
        from .request_binding import bind_market_request
        try:
            bound=bind_market_request(request['objective'],prefs)
            mismatch=any(bound.get(k)!=prefs.get(k) for k in ('symbols','horizon_months','investment_amount'))
        except ValueError:mismatch=True
        if mismatch:
            estimates=[];limits.insert(0,'This older saved run used a different company, amount or period from the objective, or an ambiguous issuer. Re-run the objective; its estimates must not be used for the requested investment.')

    # A retained draft can survive a failed Critic pass, pause or resume. Only
    # finalized, verified evidence may appear as the user's investment result.
    checked=status in ('completed','limited') and state.get('critique',{}).get('approved') is True and all(
        state.get('findings',{}).get(agent,{}).get('validated') is True for agent in ('fundamental','market','risk','portfolio'))
    if not checked:
        estimates=[]
        if draft:limits.insert(0,'A retained draft is not an approved investment assessment. Resolve the outstanding review or resume the analysis before using its results.')

    if allocation.get('reason'):limits.append(allocation['reason'])
    sources=[];seen=set()
    for finding in state.get('findings',{}).values():
        for tool,observation in finding.get('observations',{}).items():
            if tool=='validated_findings':continue
            limits.extend(observation.get('limitations',[]))
            if not observation.get('available') and observation.get('reason'):limits.append(observation['reason'])
            if tool=='market_news' and finding.get('validated'):
                for article in observation.get('sources',[]):
                    key=('PUBLIC_NEWS',article['url'])
                    if key not in seen:
                        seen.add(key);sources.append({k:article.get(k) for k in ('url','title','publisher','publication_date','retrieved_at','symbol')}|{'source_type':'PUBLIC_NEWS'})
            for record in observation.get('records',[]):
                for evidence in record.get('evidence',[]):
                    key=(evidence.get('documentId'),evidence.get('url'),evidence.get('page'),evidence.get('as_of'))
                    if key not in seen:seen.add(key);sources.append(evidence)
    answer='This older evaluation does not match the requested company, amount or period. Start a new evaluation to obtain a correctly scoped assessment.' if mismatch else draft.get('recommendation') if checked else None
    if checked and not mismatch:answer=price_only_assessment(request,state) or answer
    if not answer:
        if status=='failed':
            answer='The research service could not finish this evaluation. Your saved progress is retained. Resume this evaluation to continue; no final investment assessment is approved yet.'
        elif status=='paused':
            answer='This evaluation is paused and its progress is saved. Resume it to continue checking the evidence; the final investment assessment is not ready yet.'
        elif status=='needs_review':
            fundamental=state.get('findings',{}).get('fundamental',{}).get('observations',{}).get('company_fundamentals',{})
            market=state.get('findings',{}).get('market',{}).get('observations',{}).get('market_history',{})
            if request.get('source_mode')=='indian_market' and not fundamental.get('records') and market.get('available'):
                answer='Price history was retrieved, but verified company financial statements are missing. This evaluation needs review: past prices alone are not enough to recommend the investment. No unapproved return estimate is shown.'
            else:
                answer='The evaluation needs review before it can support an investment decision. The findings below show what was retrieved and what remains unresolved.'
        else:
            answer='The specialists are collecting and checking evidence. A final assessment will appear here when the review finishes.'
    assumptions=[];allocations=[]
    if request.get('source_mode')=='indian_market' and not mismatch:
        from .request_binding import explicit_inputs,requested_shortlist_size
        explicit_symbols,explicit_changes,_=explicit_inputs(request['objective'])
        if not explicit_symbols and requested_shortlist_size(request['objective']):
            assumptions.append('These companies are starting candidates from the supported sector/company list, not a ranking of all Indian stocks. No existing ownership was assumed.')
        if months and 'horizon_months' not in explicit_changes:
            assumptions.append(f'No investment period was specified in the question. The editable illustration uses {months} months.')
        assumptions.append('Allocation setting: '+request.get('risk_preference','balanced')+'. These settings do not establish personal suitability.')
    if checked and not mismatch:
        for scenario in allocation.get('scenarios',[]):
            if not scenario.get('feasible'):continue
            holdings=[]
            for item in scenario.get('holdings',[]):
                weight=item['weight']
                cash=float((Decimal(str(amount))*Decimal(str(weight))/100).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)) if amount is not None else None
                holdings.append({'label':item['label'],'weight_pct':weight,'amount_inr':cash})
            if holdings:allocations.append({'name':scenario['name'],'holdings':holdings})
    evidence_note=''
    fundamental=(state.get('findings',{}).get('fundamental',{}).get('observations',{}).get('company_fundamentals',{}))
    if request.get('source_mode')=='indian_market' and fundamental and not fundamental.get('records'):
        evidence_note='Automatic financial-report retrieval did not yield verified statement evidence. Any illustration below uses stock prices only; it does not establish whether the company is fairly valued.'
        if any('403' in str(c.get('reason','')) for c in fundamental.get('companies',[])):evidence_note='The official report site rejected automatic retrieval (HTTP 403). Any illustration below uses stock prices only; it does not establish whether the company is fairly valued.'
    next_step='Review the company valuation and risks before deciding. Consider how much of your savings would depend on this single company.' if len(names)==1 else 'Review each company and the proposed allocation alongside the evidence gaps before deciding.'
    if status in ('failed','paused'):next_step='Use Resume execution to continue this saved evaluation. Check the final evidence and limitations before making any decision.'
    elif status=='needs_review':next_step='Review Sources and evidence gaps. Add a matching verified company report in the optional report choices, then start a new evaluation; repeating unchanged evidence will not resolve the gap.'
    return {'evidence_note':evidence_note,'question':question+'.','answer':answer,'status':status,'estimates':estimates,'assumptions':assumptions,'allocations':allocations,
        'estimate_note':'These figures extend past average returns into the future. They are illustrations, not predictions; you can lose money.' if estimates else 'No data-based future value is available from the verified evidence. A report or IPO offer price alone cannot predict future stock returns.',
        'next_step':next_step,
        'limitations':list(dict.fromkeys(limits)),'sources':sources}


def summary_text(summary):
    parts=[summary['question'],summary['answer']]
    if summary.get('evidence_note'):parts.append(summary['evidence_note'])
    parts.extend(summary.get('assumptions',[]))
    for scenario in summary.get('allocations',[]):
        lines=[]
        for item in scenario['holdings']:
            line=f"{item['label']}: {item['weight_pct']:.2f}%"
            if item.get('amount_inr') is not None:line+=f" (INR {item['amount_inr']:,.2f})"
            lines.append(line)
        parts.append('Illustrative '+scenario['name']+' allocation: '+ '; '.join(lines)+'.')
    for item in summary.get('estimates',[]):
        text=f"{item['name']}: historical illustration {item['return_pct']:.2f}% over {item['horizon_months']} months"
        if item.get('end_value_inr') is not None:text+=f"; estimated end value INR {item['end_value_inr']:,.2f}"
        parts.append(text+'.')
    parts.extend([summary['estimate_note'],summary['next_step']])
    return '\n\n'.join(parts)
