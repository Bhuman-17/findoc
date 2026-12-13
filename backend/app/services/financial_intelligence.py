"""Shared public research facade. Canonical adapters and arithmetic stay in place.

Only public issuer observations enter the shared PostgreSQL cache. Private uploads
must be authorized by callers and are never sent to search or cached publicly.
"""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import hashlib
import json
import re
import uuid
from sqlalchemy import select
from app.core.settings import settings
from app.db.models import ResearchArtifact
from app.db.session import SessionLocal


def fundamentals(preferences, uploaded=None, refresh=False):
    from app.finance.market_analysis import fundamentals_observation
    if uploaded: return fundamentals_observation(preferences,uploaded)
    public=preferences.get('fundamentals_source','public_reports')=='public_reports'
    key=hashlib.sha256(json.dumps(['public-statements-v1',preferences['symbols']],sort_keys=True).encode()).hexdigest()
    if public and not refresh:
        try:
            with SessionLocal() as db:
                cached=db.scalar(select(ResearchArtifact).where(ResearchArtifact.module_type=='public_financial_intelligence_v1',ResearchArtifact.input_hash==key,
                    ResearchArtifact.created_at>=datetime.now(timezone.utc)-timedelta(hours=6)).order_by(ResearchArtifact.id.desc()))
                if cached and cached.document_ids_json==[]:
                    result=deepcopy(cached.payload_json)
                    if not result.get('skill_results'):
                        from app.services.analytics_service import statement_skills
                        result=statement_skills(result)
                    result['cache']={'hit':True,'created_at':cached.created_at.isoformat(),'max_age_hours':6}
                    return result
        except Exception: pass  # Cache outage must not fabricate or remove evidence.
    result=fundamentals_observation(preferences,uploaded)
    if public and result.get('available') and all(c.get('available') for c in result.get('companies',[])):
        try:
            with SessionLocal() as db:
                db.add(ResearchArtifact(artifact_uid=uuid.uuid4().hex,module_type='public_financial_intelligence_v1',document_ids_json=[],input_hash=key,payload_json=result,model_version='deterministic-provider-ledger-v1'));db.commit()
        except Exception:pass
    return result


def news_only_requested(query):
    """Current-event discovery does not require accounts, holdings or a horizon."""
    from app.services.news_intent import normalize_news_query
    query=normalize_news_query(query)
    news = re.search(r'\b(?:news|headlines?|press releases?|announcements?|developments?|ipo updates?)\b', query, re.I)
    analysis = re.search(r'\b(?:invest\w*|portfolio|rebalance|buy|sell|recommend\w*|allocation|'
                         r'financial statements?|annual reports?|balance sheets?|cash flow|revenue|profits?|valuation)\b', query, re.I)
    return bool(news and not analysis)


def research_symbols(query):
    """Conservative non-investment routing; explicit issuer names only."""
    from app.services.news_intent import normalize_news_query
    query=normalize_news_query(query)
    if re.search(r'\b(?:invest\w*|portfolio|rebalance|buy|sell|recommend\w*|allocation|using only|uploaded|attached)\b',query,re.I):return []
    if not news_only_requested(query) and not weekly_analysis_requested(query) and not re.search(r'\b(?:analy[sz]e|compare|financial|revenue|profit|earnings|results?|trends?|risks?|news|technicals?|indicators?|drawdown|chart)\b',query,re.I):return []
    from app.investment.universe import UNIVERSE
    aliases={'SUZLON':['Suzlon Energy','Suzlon'],'TATASTEEL':['Tata Steel'],'TATAPOWER':['Tata Power'],'TCS':['TCS','Tata Consultancy Services'],
        'ADANIGREEN':['Adani Green Energy','Adani Green'],'RELIANCE':['Reliance Industries'],'HDFCBANK':['HDFC Bank'],
        'MSFT':['Microsoft','MSFT']}
    if news_only_requested(query) or weekly_analysis_requested(query):
        aliases.update({'JIOPLATFORMS':['Jio Platforms','Reliance Jio','Jio IPO'],
                        'JIOFIN':['Jio Financial Services','Jio Financial','JIOFIN']})
        for symbol, row in UNIVERSE.items():
            aliases.setdefault(symbol, [row['name'], symbol])
    mentions=[(m.start(),s) for s,names in aliases.items() for name in names
              for m in re.finditer(r'(?<!\w)'+re.escape(name)+r'(?!\w)',query,re.I)]
    exclusion=re.compile(r"\b(?:not|excluding|exclude|except|rather than|instead of|do not use|don't use)\s+(?:the\s+)?$",re.I)
    excluded={s for start,s in mentions if exclusion.search(query[max(0,start-40):start])}
    return list(dict.fromkeys(s for _,s in sorted(mentions) if s not in excluded))


def weekly_analysis_requested(query):
    return bool(re.search(r'\b(?:technicals?|indicators?|moving averages?|drawdown|rsi|macd|tail risk|value at risk|var|cvar|expected shortfall)\b', query, re.I))


def contextual_research_query(query, messages):
    """A chart follow-up keeps the last public capability, not a selected PDF."""
    last=next((m for m in reversed(messages[-12:]) if m.get('role')=='assistant'),{})
    audit=(last.get('payload') or {}).get('audit') or {}
    if (audit.get('public_symbols') and audit.get('scope_mode')=='AUTO'
            and (audit.get('research_kind')=='weekly-technicals' or weekly_analysis_requested(audit.get('original_query','')))
            and re.fullmatch(r'\s*(?:please )?(?:show|plot|draw|display)(?: me)? (?:a |the |this |that )?(?:price )?(?:chart|graph)[.!?\s]*',query,re.I)):
        return query+' (weekly technical analysis)'
    if (audit.get('public_symbols') and audit.get('scope_mode')=='AUTO'
            and re.search(r'\bcompare\b',query,re.I)
            and re.search(r'\b(?:that|this|it|their|both)\b',query,re.I)
            and not re.search(r'\b(?:profitability|margin|revenue|cash flow|earnings|debt)\b',query,re.I)):
        previous=audit.get('resolved_query') or audit.get('original_query','')
        for label,pattern in [('profitability',r'\b(?:profitability|margins?)\b'),
                              ('revenue growth',r'\brevenue growth\b'),
                              ('operating cash flow',r'\b(?:operating cash flow|cfo)\b')]:
            if re.search(pattern,previous,re.I):return query+' ('+label+' comparison)'
    return query


def contextual_research_symbols(query, messages):
    """Resolve public follow-ups from owned structured conversation audit only.

    Caller must enforce Smart Context. UI hints and private report content are
    never sent to public providers. Explicit new issuers replace prior context
    except for an unambiguous comparison with it/both.
    """
    explicit=research_symbols(query)
    from app.investment.universe import UNIVERSE
    prior=[]
    for turn in reversed(messages[-12:]):
        if turn.get('role')!='assistant':continue
        payload=turn.get('payload') or {}
        audit=payload.get('audit') or {}
        candidates=audit.get('public_symbols') or []
        if candidates and audit.get('scope_mode')=='AUTO':
            prior=[s for s in candidates if s in UNIVERSE][:5]
        break  # A later document/private turn ends public-company follow-up context.
    if explicit:
        if prior and re.search(r'\bcompar(?:e|ison)\b',query,re.I) and re.search(r'\b(?:it|its|their|both|these companies|that company|that|this)\b',query,re.I):
            return list(dict.fromkeys(prior+explicit))[:5]
        return explicit
    intent=re.sub(r'\binvestment committee\b','committee',query,flags=re.I)
    if not prior or re.search(r'\b(?:using only|uploaded|attached|selected report|invest\w*|buy|sell|rebalance|allocation)\b',intent,re.I):
        return []
    if re.search(r'\b(?:its?|their|these companies|both|that company|risks?|chart|graph|news|summarize|performance|profitability|margins?|cash conversion|earnings quality|revenue growth)\b',query,re.I):
        return prior
    return []


def weekly_analysis(symbols, skill_id="weekly-technicals"):
    """Source-backed history only; no statements, model or Board run required."""
    from app.finance.market_analysis import history_observation
    from app.investment.schemas import MarketPreferences
    from app.investment.report import FinancialReport, EvidenceAssessment, render_report
    prefs=MarketPreferences(symbols=symbols,history_source='auto').model_dump()
    history=history_observation(prefs,workspace='research',role='research')
    gaps=[s['symbol']+': '+'; '.join(s['limitations']) for s in history['skill_results'] if s['skill_id']==skill_id and not s['available']]
    conclusion='Weekly technical analysis uses the same governed adjusted-price calculations as the Investment Board. Historical indicators do not establish a buy/sell recommendation or valuation.'
    if skill_id=='historical-tail-risk':
        conclusion='Historical weekly tail risk reports the signed 5th-percentile return (95% VaR), the mean return at or below it (expected shortfall), and the worst observed week. Negative values mean losses. These sample estimates are not forecasts or guaranteed loss limits.'
    report=render_report(FinancialReport(conclusion=conclusion,assessment=EvidenceAssessment(
        execution='verified',evidence='limited' if gaps else 'sufficient_for_scoped_research',
        material_gaps=gaps,disclosures=history.get('limitations',[]))),[('research','market_history',history)])
    from app.services.financial_answer import citations
    readings=[]
    for skill in history['skill_results']:
        if skill['skill_id']!=skill_id or not skill['available']:continue
        output=skill['output'];source=citations(skill.get('evidence',[]),report)
        if skill_id=='weekly-technicals':
            display=lambda value:'unavailable' if value is None else f'{value:,.2f}'
            readings.append(f"{skill['symbol']} — {output['as_of']}: 20-week SMA {display(output.get('sma_20_week'))}; 50-week SMA {display(output.get('sma_50_week'))}; 14-week RSI {display(output.get('rsi_14_week'))}. Moving averages use the source price currency; RSI is a dimensionless oscillator. {source}")
    if readings:conclusion='\n\n'.join(readings)+'\n\n'+conclusion
    report['conclusion']=conclusion
    return {'available':any(s['available'] for s in history['skill_results'] if s['skill_id']==skill_id), 'financial_report':report,
            'answer':conclusion,'research_kind':skill_id}


def company_news(symbols, *, provider='auto'):
    """News-only research: no statement fetch, price fetch or investment preflight."""
    from app.data.web_research import search_company
    from app.data.web_research import ISSUER_HOSTS
    from app.data.news_quality import enrich_article
    from app.investment.report import FinancialReport, EvidenceAssessment
    from app.investment.universe import UNIVERSE
    searches = [{'symbol': symbol, **(search_company(symbol) if provider=='auto' else search_company(symbol,provider=provider))} for symbol in symbols]
    sources, gaps, seen = [], [], {}
    for result in searches:
        if not result.get('available'):
            gaps.append(f"{UNIVERSE[result['symbol']]['name']}: original news pages could not be retrieved and verified. "
                        + result.get('reason', 'Search results alone do not establish the news.'))
        if result.get('available') and not any(s.get('publication_date') for s in result.get('sources', [])):
            gaps.append(result['symbol']+': publication dates were not verified; currentness is unestablished.')
        for source in result.get('sources', []):
            article=enrich_article(result['symbol'],UNIVERSE[result['symbol']]['name'],source,
                official_hosts=ISSUER_HOSTS.get(result['symbol'],()))
            if article['source_id'] in seen:
                existing=seen[article['source_id']]
                existing['symbols']=list(dict.fromkeys(existing['symbols']+[result['symbol']]))
                continue
            seen[article['source_id']]=article
            sources.append(article)
            if article['date_limitation']:
                gaps.append(result['symbol']+': '+article['date_limitation'])
    sources.sort(key=lambda s:({'recent':0,'unverified':2,'older_context':3,'future_metadata':4}[s['recency']],
        s.get('age_days') if s.get('age_days') is not None and s.get('age_days')>=0 else 9999,
        0 if s['source_category']=='issuer publication' else 1))
    names = ', '.join(UNIVERSE[s]['name'] for s in symbols)
    conclusion = (f'Public financial news for {names}. The original publisher excerpts and dates are shown below. '
                  'An undated page does not establish a current announcement.' if sources else
                  f'I could not retrieve verified original news pages for {names} in this attempt. '
                  'This does not mean there is no news. Please retry public news search later.')
    if 'JIOPLATFORMS' in symbols:
        conclusion += ' Jio Platforms is distinct from Jio Financial Services; IPO dates, pricing and listing status are not assumed.'
    if sources:
        # Represent each requested issuer before adding another article from the
        # first issuer. Citation indices retain the canonical report-source order.
        chosen=[]
        for symbol in symbols:
            first=next((s for s in sources if symbol in s['symbols']),None)
            if first and first not in chosen:chosen.append(first)
        for source in sources:
            if len(chosen)>=max(3,len(symbols)):break
            if source not in chosen:chosen.append(source)
        index={s['source_id']:i for i,s in enumerate(sources,1)}
        conclusion+='\n\n'+'\n\n'.join('- '+', '.join(s['symbols'])+': '+s['title']+' — '+(s.get('publication_date') or 'date unverified')+f". [P{index[s['source_id']]}]" for s in chosen)
        readings=[]
        for symbol in symbols:
            source=next((s for s in chosen if symbol in s['symbols']),None)
            if source:readings.append(symbol+': '+source['financial_relevance']+f" [P{index[source['source_id']]}]")
        conclusion+='\n\nFinancial considerations:\n\n'+'\n\n'.join(readings)
    report = FinancialReport(conclusion=conclusion, news=sources,
        sources=[{'url': s['url'], 'source': s['title'], 'source_type': 'PUBLIC_NEWS'} for s in sources],
        assessment=EvidenceAssessment(execution='verified', evidence='limited' if gaps or not sources else 'sufficient_for_scoped_research',
            material_gaps=gaps, meaning='Public news retrieval only; no investment evaluation, statement analysis or return estimate was requested.',
            disclosures=['Publisher excerpts are untrusted narrative, not audited financial statements. Publication dates are shown only when extracted.']))
    search = searches[0] if len(searches) == 1 else {
        'provider': ' + '.join(dict.fromkeys(s.get('provider','Unknown') for s in searches)), 'available': bool(sources), 'attempted': any(s.get('attempted') for s in searches), 'companies': searches,
        'usage':[u for s in searches for u in s.get('usage',[])]}
    return {'available': bool(sources), 'financial_report': report.model_dump(), 'answer': conclusion,
            'web_search': search, 'research_kind': 'news', 'cache': {'hit': all(s.get('cache_hit',False) for s in searches)}}


def conversation_public_summary(report, symbols, messages):
    """Retain relevant owned public news and evidence limits, stopping at private turns."""
    news_found=False
    for turn in reversed(messages[-12:]):
        if turn.get('role')!='assistant':continue
        payload=turn.get('payload') or {};audit=payload.get('audit') or {}
        if audit.get('scope_mode')!='AUTO' or not audit.get('public_symbols'):break
        if not set(audit['public_symbols']).issubset(symbols):continue
        prior=payload.get('financial_report') or {}
        for gap in prior.get('assessment',{}).get('material_gaps',[]):
            if gap not in report['assessment']['material_gaps']:report['assessment']['material_gaps'].append(gap)
        if not news_found and set(audit['public_symbols'])==set(symbols) and (prior.get('news') or audit.get('research_kind')=='news'):
            report['news']=deepcopy(prior.get('news',[]))
            report['sources'].extend(deepcopy([s for s in prior.get('sources',[]) if s.get('source_type')=='PUBLIC_NEWS']))
            report['conclusion']+='\n\nDevelopments: '+' '.join(s.get('symbol','Company')+': '+s['title']+' ('+(s.get('publication_date') or 'date unverified')+').' for s in report['news'][:3])
            report['conclusion']+=' The original news links and retrieval dates are retained below; no new search was run for this summary.'
            news_found=True
    if report['assessment']['material_gaps']:
        report['assessment']['evidence']='limited'
        report['conclusion']+='\n\nEvidence limits: '+' '.join(report['assessment']['material_gaps'])
    return report


def question_answer(query, report):
    """Question-specific synthesis selects ledger values; it never invents numbers."""
    from app.services.financial_answer import assemble_answer
    assembled=assemble_answer(query,report)
    if assembled is not None:return assembled
    assessments=report.get('company_assessment',[])
    metrics=next((a['metrics'] for a in report.get('financial_analysis',[]) if a['skill_id']=='statement-ratios'),[])
    def observations(terms,limit=6):
        selected=[m for m in metrics if any(term in m['metric'].lower() for term in terms)]
        latest={}
        for m in selected:
            key=(m['entity'],m['scope'],m['metric'])
            # Prefer explicit annual observations when available. Every reported
            # period stays in the output; no quarter or half year is annualised.
            rank=(bool(re.fullmatch(r'FY20\d{2}',m['period'])),m['period'])
            if key not in latest or rank>latest[key][0]:latest[key]=(rank,m)
        return ' '.join(f"{m['entity']} ({m['scope']}, {m['period']}): {m['metric']} {m['value']:.2f} {m['unit']}." for _,m in list(latest.values())[:limit])
    if re.search(r'\brevenue\b',query,re.I):
        selected=[x for x in assessments if 'revenue' in x['metric'].lower()]
        return ('Revenue comparison uses matching reported periods, scope and units. '+
            (' '.join(x['entity']+': '+x['text'] for x in selected) if selected else 'Comparable annual revenue growth is not established by the extracted evidence.'))
    if re.search(r'\b(?:profitability|margins?|cash conversion|earnings quality|liquidity|leverage|roe|roa)\b',query,re.I):
        terms=['margin'] if re.search(r'profitability|margin',query,re.I) else ['cash conversion','accruals','current ratio','debt / equity','return on']
        text=observations(terms)
        return (text or 'The extracted evidence does not establish the compatible inputs needed for the requested ratios.')+' Every ratio uses its displayed input ledger; missing disclosures are not adverse findings. Profit margin does not establish future share returns or fair value.'
    if re.search(r'\brisks?\b',query,re.I):
        lines=[]
        cash=observations(['cash conversion'],3)
        if cash:lines.append(cash+' Cash/profit divergence can reflect working-capital timing or non-cash items; the ratio alone does not establish an earnings-quality verdict.')
        for x in report.get('tail_risk',[]):
            lines.append(f"{x['symbol']}: historical weekly 95% expected shortfall {x['expected_shortfall_95_pct']:.2f}% signed return from {x['observations']} observations through {x['as_of']}.")
        lines.append('Historical tail losses and volatility are not forecasts or maximum-loss guarantees. Company fair value, forward demand and investment suitability are not established by this price/statement comparison.')
        lines.extend(report['assessment'].get('material_gaps',[]))
        return ' '.join(lines)
    if re.search(r'\bsummari[sz]e\b|\bcommittee\b|\bmanagement\b',query,re.I):
        selected=[]
        for entity in dict.fromkeys(x['entity'] for x in assessments):
            selected.extend([x for x in assessments if x['entity']==entity][:3])
        performance=' '.join(x['entity']+': '+x['text'] for x in selected)
        cash=observations(['net profit margin','cash conversion'],4)
        return ('Management research summary\n\nPerformance: '+(performance or report['conclusion'])+
            ('\n\nCash and margins: '+cash if cash else '')+
            '\n\nDecision boundary: compare the displayed source periods and accounting definitions. Price risk is historical; no verified forward valuation or personal suitability conclusion follows from this report. No unconditional buy/sell recommendation is made.')
    return report['conclusion']


def research(query, symbols, include_history=False):
    """Deterministic company research; does not create a Board run or call an LLM."""
    from app.services.guardrails import financial_guardrails
    security=financial_guardrails.check_security(query)
    if not security.allowed:raise ValueError(security.reason)
    if news_only_requested(query):
        return company_news(symbols)
    if weekly_analysis_requested(query):
        return weekly_analysis(symbols, 'historical-tail-risk' if re.search(r'\b(?:tail risk|value at risk|var|cvar|expected shortfall)\b',query,re.I) else 'weekly-technicals')
    from app.investment.report import FinancialReport,EvidenceAssessment,render_report,_category
    from app.investment.schemas import MarketPreferences
    from app.investment.universe import UNIVERSE
    if symbols==['MSFT']:
        from app.data.sec_edgar import company_statements
        evidence=company_statements('MSFT')
        conclusion='Microsoft research uses the exact MSFT issuer SEC facts in USD. Indian INR prices, financial statements and allocation models were not substituted. US price/valuation orchestration is not part of this scoped statement result.'
        if not evidence.get('available'):conclusion='Verified Microsoft SEC facts in USD were not retrieved in this attempt. No Indian issuer, selected private report, price or financial number was substituted. US valuation and history are not established.'
        assessed=EvidenceAssessment(execution='verified',evidence='limited',material_gaps=['US price, currency-exposure and valuation analysis are not integrated into this research path.'],disclosures=evidence.get('limitations',[]))
        report=render_report(FinancialReport(conclusion=conclusion,assessment=assessed),[('research','company_fundamentals',evidence)])
        return {'available':evidence.get('available',False),'financial_report':report,'provider_observation':evidence,'answer':conclusion}
    prefs=MarketPreferences(symbols=symbols,history_source='auto',fundamentals_source='public_reports').model_dump()
    evidence=fundamentals(prefs)
    gaps=[]
    for symbol in symbols:
        categories={_category(r['metricId']) for r in evidence.get('records',[]) if r.get('symbol')==symbol and r.get('scope')=='consolidated'}
        for metric in ('revenue','profit','cash_flow'):
            if metric not in categories:gaps.append(f'{symbol}: {metric} not extracted/verified. Upload a matching statement for additional evidence.')
    items=[('research','company_fundamentals',evidence)]
    if include_history:
        from app.finance.market_analysis import history_observation,risk_observation
        history=history_observation(prefs,workspace='research',role='research')
        items.append(('research','market_history',history))
        if history.get('available'):items.append(('research','market_risk',risk_observation(prefs,history)))
        else:gaps.append('Verified history is incomplete; no missing prices were filled.')
    names=', '.join(UNIVERSE[s]['name'] for s in symbols)
    conclusion=f'Dated financial research for {names}. The tables and charts show verified reported figures and their periods. '
    conclusion+=('Some essential statement measures are not extracted/verified; these observations do not establish a financial recommendation.' if gaps else
        'Revenue, reported profit and operating cash flow are available for this scoped assessment. They describe the company accounts, not future share returns or whether today\'s price is fair.')
    assessed=EvidenceAssessment(execution='verified',evidence='limited' if gaps else 'sufficient_for_scoped_research',material_gaps=gaps,
        disclosures=evidence.get('limitations',[]),meaning='Deterministic source-backed company research; no multi-agent evaluation was run. Not a full financial audit or personal investment recommendation.')
    report=render_report(FinancialReport(conclusion=conclusion,assessment=assessed),items)
    search=None
    if re.search(r'\b(?:news|press release|announcement)\b',query,re.I):
        news=company_news(symbols)
        search=news['web_search']
        report['news']=news['financial_report']['news']
        report['sources'].extend(news['financial_report']['sources'])
        report['assessment']['material_gaps'].extend(news['financial_report']['assessment']['material_gaps'])
        if news['financial_report']['assessment']['evidence']=='limited':report['assessment']['evidence']='limited'
        report['conclusion']+=' '+news['answer']
    if re.search(r'\b(?:three|3)[ -]years?\b',query,re.I):
        for symbol in symbols:
            years={k['period'] for k in report['kpis'] if any(e.get('symbol')==symbol for e in k['evidence']) and re.fullmatch(r'FY20\d{2}',k['period'])}
            if len(years)<3:
                gap=f'{symbol}: only {len(years)} annual periods were extracted; a full three-year comparison is not established.'
                report['assessment']['material_gaps'].append(gap)
                report['assessment']['evidence']='limited'
                report['conclusion']+=' '+gap
    report['conclusion']=question_answer(query,report)
    return {'available':bool(report['kpis']),'financial_report':report,'answer':report['conclusion'],'providers':evidence.get('companies',[]),
        'web_search':search,'cache':evidence.get('cache',{'hit':False})}
