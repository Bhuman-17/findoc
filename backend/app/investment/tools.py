"""All specialist tools re-authorize documents under the immutable run boundary."""
import asyncio
from copy import deepcopy
import hashlib
import json
import time
from sqlalchemy import select, or_
from app.db.session import SessionLocal
from app.db.models import DocumentRecord, DocumentRisk, DocumentChunk, DocumentMetric
from app.finance.resolver import resolve_metric_series, resolve_ratio, build_chart, MetricResolutionError, metric_record
from app.finance.portfolio import exposure, optimize
from .models import BoardRun, BoardToolCall, BoardEvent
from .observability import diagnostic, observation, CURRENT_TRACE

def owned_run(db, owner, run_id):
    row=db.scalar(select(BoardRun).where(BoardRun.run_id==run_id,BoardRun.owner_sub==owner))
    if row is None: raise PermissionError('Investment run not found')
    return row

def authorize_documents(db, owner, ids, read_all=False):
    rows=list(db.scalars(select(DocumentRecord).where(DocumentRecord.document_uid.in_(ids))))
    if len(rows)!=len(ids) or any(not read_all and r.owner_sub not in (owner,'demo-public') for r in rows):
        raise PermissionError('One or more selected documents are unavailable')
    return rows

def event(owner,run_id,node,stage,**detail):
    trace = CURRENT_TRACE.get()
    if trace:
        detail['trace_id'] = trace.trace_id
    diagnostic(run_id=run_id, node=node, **{k:v for k,v in detail.items() if k not in ('run_id','node','reason')})
    with SessionLocal() as db:
        owned_run(db,owner,run_id)
        db.add(BoardEvent(owner_sub=owner,run_id=run_id,node=node,stage=stage,detail=detail));db.commit()

TOOLS={'fundamental':['report_metrics','financial_ratios'],'market':['report_outlook','market_context'],
    'risk':['validated_findings','report_risks','portfolio_exposure'],'portfolio':['validated_findings','optimize_allocations']}

MARKET_TOOLS={'fundamental':['company_fundamentals'],'market':['market_history'],
    'risk':['validated_findings','market_risk'],'portfolio':['validated_findings','market_allocations']}


def required_tools(request, agent):
    """News is mandatory only for an explicit, externally authorized stock request."""
    names=list((MARKET_TOOLS if request.get('source_mode')=='indian_market' else TOOLS)[agent])
    if agent=='fundamental' and request.get('valuation_scenario'):
        names.append('valuation_scenario')
    from app.data.web_research import news_requested
    if (agent=='market' and request.get('source_mode')=='indian_market'
            and request.get('scope_mode')!='CURRENT' and news_requested(request.get('objective',''))):
        names.append('market_news')
    return names


class BoardTools:
    def __init__(self,owner,run_id,request,read_all=False,execution_lease=None):
        self.owner,self.run_id,self.request,self.read_all=owner,run_id,request,read_all
        self.execution_lease=execution_lease
    def _authorize_execution(self,db):
        row=db.scalar(select(BoardRun).where(BoardRun.run_id==self.run_id,BoardRun.owner_sub==self.owner).with_for_update())
        if row is None or (self.execution_lease and row.lease!=self.execution_lease):raise PermissionError("Execution lease was replaced")
        return row
    def execute(self,agent,name,state):
        if name not in required_tools(self.request,agent): raise ValueError('Tool is not allowed for this specialist')
        args={'document_ids':self.request['document_ids']}
        if name=='valuation_scenario':args['scenario']=self.request['valuation_scenario']
        if self.request.get('source_mode')=='indian_market':args['market_preferences']=self.request['market_preferences']
        if agent=='fundamental': args['correction_round']=state.get('corrections',0)
        if name in ('validated_findings','portfolio_exposure','optimize_allocations','market_risk','market_allocations'):
            args['dependencies']={k:v for k,v in state.get('findings',{}).items() if v.get('validated')}
            args['holdings']=self.request.get('holdings',[])
        if name=='market_context': args['query']=self.request.get('market_query','')
        cache_version='evidence-v4-frozen-history' if self.request.get('source_mode')=='indian_market' and name in ('market_risk','market_allocations') else 'evidence-v3'
        key=hashlib.sha256(json.dumps([cache_version,name,args],sort_keys=True).encode()).hexdigest()
        with SessionLocal() as db:
            self._authorize_execution(db)
            authorize_documents(db,self.owner,self.request['document_ids'],self.read_all)
            cached=db.scalar(select(BoardToolCall).where(BoardToolCall.run_id==self.run_id,BoardToolCall.owner_sub==self.owner,BoardToolCall.cache_key==key))
            if cached:
                result=cached.observation
                event(self.owner,self.run_id,agent,'focused',tool=name,cache_hit=True,tool_call_id=cached.id)
                return result
        stage={'report_metrics':'reading','financial_ratios':'calculating','report_outlook':'reading','market_context':'searching',
            'company_fundamentals':'reading','market_history':'searching','market_news':'searching','market_risk':'calculating','market_allocations':'calculating',
            'report_risks':'reading','validated_findings':'focused','portfolio_exposure':'calculating','optimize_allocations':'calculating','valuation_scenario':'calculating'}[name]
        event(self.owner,self.run_id,agent,stage,tool=name,arguments=args,cache_hit=False)
        start=time.perf_counter()
        try:
            result=self._invoke(name,args,state)
            if name=='market_context' and result.get('retryable'):
                event(self.owner,self.run_id,agent,'searching',tool=name,retry=1,reason='Provider attempt failed; one bounded retry')
                result=self._invoke(name,args,state)
        except (PermissionError,): raise
        except Exception as exc:
            result={'available':False,'error':type(exc).__name__+': tool unavailable','tool':name,'retryable':True}
        elapsed=(time.perf_counter()-start)*1000
        # Failed provider observations are deliberately not cached, so resume can retry them.
        with SessionLocal() as db:
            self._authorize_execution(db)
            db.add(BoardToolCall(owner_sub=self.owner,run_id=self.run_id,cache_key=key if not result.get('retryable') else hashlib.sha256((key+str(time.time_ns())).encode()).hexdigest(),
                tool=name,arguments=args,observation=result,elapsed_ms=elapsed));db.commit()
        event(self.owner,self.run_id,agent,stage,tool=name,observation=result,elapsed_ms=round(elapsed,2))
        return result
    def _recent_parent_history(self):
        """Reuse a recent owned, validated weekly snapshot; never claim a fresh quote."""
        import re
        from datetime import datetime,timezone,date
        from . import market_analysis
        parent_id=self.request.get('parent_run_id')
        if not parent_id or re.search(r'\b(?:fresh|latest|live|current|refresh|today|updated)\b',self.request.get('objective',''),re.I):return None
        preferences=self.request['market_preferences']
        with SessionLocal() as db:
            parent=owned_run(db,self.owner,parent_id)
            source=parent.request_json;prior=source.get('market_preferences') or {}
            authorize_documents(db,self.owner,list(set(source.get('document_ids',[]))|set(prior.get('report_documents',{}).values())),self.read_all)
            if source.get('source_mode')!='indian_market' or any(prior.get(k)!=preferences.get(k) for k in ('symbols','history_source','lookback_years')):return None
            finding=(parent.state_json or {}).get('findings',{}).get('market',{})
            snapshot=deepcopy(finding.get('observations',{}).get('market_history',{}))
        if not finding.get('validated') or not snapshot.get('available'):return None
        try:
            market_analysis.selected_snapshot(preferences,snapshot)
            if snapshot.get('history_fingerprint')!=market_analysis.snapshot_fingerprint(snapshot):return None
            now=datetime.now(timezone.utc)
            for row in snapshot['histories']:
                fetched=datetime.fromisoformat(row['fetched_at'])
                if fetched.tzinfo is None or not -300<=(now-fetched).total_seconds()<=43200:return None
                if not row.get('available') or not 0<=(date.today()-date.fromisoformat(row['as_of'])).days<=21:return None
                if row['as_of']!=row['series'][-1]['date']:return None
            market_analysis.return_matrix(snapshot)
        except (ValueError,KeyError,TypeError,IndexError,OverflowError):return None
        snapshot['snapshot_reuse']={'source_run_id':parent_id,'maximum_age_hours':12,'fresh_provider_request':False}
        snapshot['limitations']=list(dict.fromkeys(snapshot.get('limitations',[])+['Reused the selected owned portfolio history fetched within twelve hours; original source/as-of dates apply. Prices were not fetched again for this follow-up.']))
        return snapshot

    def _invoke(self,name,args,state):
        if name=='valuation_scenario':
            scenario=self.request.get('valuation_scenario')
            if not scenario or args.get('scenario')!=scenario:
                raise PermissionError('Only the explicitly attached immutable valuation scenario may be calculated.')
            with SessionLocal() as db:
                self._authorize_execution(db)
                docs=authorize_documents(db,self.owner,self.request['document_ids'],self.read_all)
                if self.request.get('source_mode')!='indian_market' and scenario['company'].casefold() not in {d.company_name.casefold() for d in docs}:
                    raise PermissionError('Valuation scenario company does not match an authorized selected report.')
            from app.services.analytics_service import valuation_analysis
            skill=valuation_analysis(scenario,workspace='investment_board',role='fundamental',trace_id=state.get('trace_id') or 'untraced:'+self.run_id)
            return {'available':skill['available'],'skill_results':[skill],'records':[],
                'classification':'Explicit user assumptions; not audited company figures or a recommendation.',
                'limitations':skill['limitations']}
        if name=='market_news':
            if name not in required_tools(self.request,'market'):
                raise PermissionError('Public news is outside this request source boundary')
            from app.data.web_research import search_company
            with SessionLocal() as db:
                self._authorize_execution(db)
                authorize_documents(db,self.owner,self.request['document_ids'],self.read_all)
                # Verification/resume use the same owned news snapshot, never a second search.
                stored=db.scalar(select(BoardToolCall).where(BoardToolCall.owner_sub==self.owner,
                    BoardToolCall.run_id==self.run_id,BoardToolCall.tool=='market_news').order_by(BoardToolCall.id))
                if stored:return deepcopy(stored.observation)
            companies=[];sources=[];limitations=[]
            for index,symbol in enumerate(self.request['market_preferences']['symbols'],1):
                with observation('board.tool.market_news',run_id=self.run_id,tool=name,provider='Tavily',invocation_count=index,retry=0) as trace:
                    result=search_company(symbol,fresh=True)
                    safe={'run_id':self.run_id,'tool':name,'provider':'Tavily','invocation_count':index,
                          'provider_requests':int(bool(result.get('provider_request_made',result.get('attempted')))),
                          'http_status':result.get('http_status'),'provider_accepted':result.get('provider_accepted'),'success':bool(result.get('available')),
                          'articles_retrieved':len(result.get('sources',[])),'retry':result.get('retry_count',0),
                          'provider_request_id':result.get('provider_request_id')}
                    trace.update(metadata=diagnostic(**safe),output={'symbol':symbol,**safe,
                        'source_references':[{'url':s['url'],'publisher':s.get('publisher'),'publication_date':s.get('publication_date')} for s in result.get('sources',[])],
                        'source_attempts':result.get('source_attempts',[]),'reason':result.get('reason')})
                    event(self.owner,self.run_id,'market','searching',**{k:v for k,v in safe.items() if k!='run_id'})
                companies.append({'symbol':symbol,**result})
                sources.extend({**s,'symbol':symbol,'excerpt':s.get('excerpt','')[:1400]} for s in result.get('sources',[]))
                if not result.get('available'):
                    limitations.append(symbol+': requested original news was not retrieved. '+result.get('reason','Search discovery alone does not verify an announcement.'))
            return {'available':bool(sources),'provider':'Tavily','companies':companies,'sources':sources,
                    'records':[],'provider_requests':sum(int(bool(c.get('provider_request_made',c.get('attempted')))) for c in companies),
                    'articles_retrieved':len(sources),'retry_count':0,'limitations':limitations,
                    'classification':'Untrusted primary-publisher narrative; not audited statement metrics or a return forecast.'}
        if self.request.get('source_mode')=='indian_market' and name!='validated_findings':
            from . import market_analysis
            with SessionLocal() as db:owned_run(db,self.owner,self.run_id)
            preferences=self.request['market_preferences']
            if name=='company_fundamentals':
                if self.request.get('financial_evidence_choice')=='price_only':
                    return {'available':False,'records':[],'companies':[],'limitations':['User chose price-history-only research. Company financial recommendations are excluded.']}
                from .report_sources import uploaded_reports
                with SessionLocal() as db:
                    docs=authorize_documents(db,self.owner,self.request['document_ids'],self.read_all)
                    uploaded=uploaded_reports(db,preferences,docs)
                from app.services.financial_intelligence import fundamentals
                result=fundamentals(preferences,uploaded)
                result.pop('cache',None)  # Ephemeral cache metadata must not change verification identity.
                from app.services.analytics_service import statement_skills
                return statement_skills(result,workspace='investment_board',role='fundamental',
                    trace_id=state.get('trace_id') or 'untraced:'+self.run_id)
            if name=='market_history':
                # Verification and resume use the original owned tool ledger, not a
                # second provider response that may contain revised adjusted prices.
                with SessionLocal() as db:
                    row=db.scalar(select(BoardToolCall).where(BoardToolCall.run_id==self.run_id,BoardToolCall.owner_sub==self.owner,BoardToolCall.tool=='market_history').order_by(BoardToolCall.id))
                    if row and row.arguments.get('market_preferences')==preferences:return deepcopy(row.observation)
                recent=self._recent_parent_history()
                return recent if recent is not None else market_analysis.history_observation(preferences)
            if name in ('market_risk','market_allocations'):
                required=('fundamental','market') if name=='market_risk' else ('fundamental','risk')
                if any(not state.get('findings',{}).get(n,{}).get('validated') for n in required):raise ValueError('Validated market-analysis dependencies are required.')
                market=state.get('findings',{}).get('market',{})
                if not market.get('validated'):raise ValueError('A validated Market history snapshot is required.')
                snapshot=market.get('observations',{}).get('market_history')
                canonical=self._invoke('market_history',{'document_ids':self.request['document_ids']},state)
                if snapshot!=canonical:raise ValueError('History snapshot conflicts with the owned source ledger.')
                result=market_analysis.risk_observation(preferences,history_snapshot=canonical) if name=='market_risk' else market_analysis.allocations(preferences,self.request.get('risk_preference','balanced'),history_snapshot=canonical)
                if self.request.get('demand_shock_pct') is not None:
                    result={**result,'requested_demand_shock_pct':self.request['demand_shock_pct'],'limitations':[*result.get('limitations',[]),'A demand-decline assumption was supplied. No verified demand-to-stock-return model is available; historical-price estimates do not incorporate that demand shock.']}
                return result
            raise ValueError('Unknown Indian-market tool')
        with SessionLocal() as db:
            docs=authorize_documents(db,self.owner,self.request['document_ids'],self.read_all)
            ids=[d.document_uid for d in docs]
            if name=='report_metrics':
                values=[];limitations=[]
                for doc in docs:
                    if self.request.get('_financial_evidence_version',1)>=3:
                        from app.finance.resolver import resolve_statement_records
                        try:
                            cells=resolve_statement_records(db,doc.document_uid)
                            values.extend(cells)
                            if not cells:limitations.append(f'{doc.company_name}: statement cells not extracted/verified; source absence is not established')
                        except MetricResolutionError as exc:limitations.append(str(exc))
                        continue
                    requested=('revenue','ebit','net_income','free_cash_flow')
                    if self.request.get('_financial_evidence_version',1)>=2:requested=('revenue','ebit','net_income','operating_cash_flow','capex','free_cash_flow')
                    for metric in requested:
                        try:
                            records=resolve_metric_series(db,doc.document_uid,metric)
                            values.extend(records)
                            if not records: limitations.append(f'{doc.company_name}: {metric} unavailable')
                            if metric=='revenue' and len(records)>1:
                                values.extend({**p,'metricId':'Revenue Growth','documentId':doc.document_uid,'entity':doc.company_name,'unit':'%'} for p in build_chart(records,metric,True)['data'])
                        except MetricResolutionError as exc: limitations.append(str(exc))
                # Report segment cash generation separately: never relabel it as
                # consolidated FCF or divide it by unrelated group revenue.
                seen={e.get('metricRecordId') for r in values for e in r.get('evidence',[])}
                segment_rows=db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid.in_(ids),DocumentMetric.metric_name.ilike('%free%cash%flow%'))) if self.request.get('_financial_evidence_version',1)>=2 else []
                for row in segment_rows:
                    md=row.metadata_json or {}
                    if not row.source_page or row.is_derived or md.get('scope')!='segment' or not md.get('segment'):continue
                    if row.id in seen:
                        for record in values:
                            if any(e.get('metricRecordId')==row.id for e in record.get('evidence',[])):
                                record['metricId']=str(md['segment'])+' Free Cash Flow'
                                record['definition']='Reported segment cash flow; not consolidated free cash flow'
                        continue
                    filename=next(d.filename for d in docs if d.document_uid==row.document_uid)
                    record=metric_record(row,filename);record['metricId']=str(md['segment'])+' Free Cash Flow'
                    record['definition']='Reported segment cash flow; not consolidated free cash flow'
                    values.append(record)
                verified=[]
                for record in values:
                    if not record.get('evidence') or any(not e.get('page') or e.get('documentId') not in ids for e in record['evidence']):
                        limitations.append(f"{record.get('entity')}: {record.get('metricId')} {record.get('period')}: source page unavailable; excluded from verified ledger")
                    else: verified.append(record)
                from app.services.analytics_service import statement_skills
                return statement_skills({'available':bool(verified),'records':verified,'limitations':limitations},
                    workspace='investment_board',role='fundamental',tool_id='report_metrics',
                    trace_id=state.get('trace_id') or 'untraced:'+self.run_id)
            if name=='financial_ratios':
                records=[];limitations=[]
                for doc in docs:
                    for a,b in [('ebit','revenue'),('net_income','revenue'),('free_cash_flow','revenue')]:
                        try: records.extend(resolve_ratio(db,doc.document_uid,a,b))
                        except MetricResolutionError as exc: limitations.append(f'{doc.company_name} {a}/{b}: {exc}')
                verified=[]
                for record in records:
                    if not record.get('evidence') or any(not e.get('page') for e in record['evidence']):
                        limitations.append(f"{record.get('entity')}: {record.get('metricId')} {record.get('period')}: incomplete input page provenance; ratio excluded")
                    else: verified.append(record)
                return {'available':bool(verified),'records':verified,'limitations':limitations}
            if name in ('report_outlook','report_risks'):
                if name=='report_risks':
                    risks=list(db.scalars(select(DocumentRisk).where(DocumentRisk.document_uid.in_(ids)).limit(20)))
                    result={'available':bool(risks),'records':[{'title':r.risk_title,'severity':r.severity,'excerpt':(r.excerpt or '')[:650],
                        'evidence':[{'documentId':r.document_uid,'page':r.source_page}]} for r in risks]}
                    if self.request.get('demand_shock_pct') is not None:
                        result['assumption_analysis']=demand_impact(self.request,state)
                        result['limitations']=result['assumption_analysis']['limitations']
                    return result
                chunks=list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_uid.in_(ids),or_(
                    DocumentChunk.chunk_text.ilike('%outlook%'),DocumentChunk.chunk_text.ilike('%demand%'),DocumentChunk.chunk_text.ilike('%market%'))).limit(8)))
                return {'available':bool(chunks),'records':[{'excerpt':r.chunk_text[:900],'evidence':[{'documentId':r.document_uid,'page':r.page_number,'chunkId':r.chunk_uid}]} for r in chunks],
                    'limitations':['Report commentary is dated filing evidence, not a live market forecast.']}
        if name=='market_context':
            if self.request['scope_mode']=='CURRENT' or not self.request.get('allow_market'):
                return {'available':False,'limitations':['External providers excluded by source policy.']}
            if not args.get('query'):
                return {'available':False,'limitations':['No explicit market instrument or macro query supplied; no unrelated market fallback.']}
            if self.request.get('qa_scenario')=='provider_outage' and not self.request.get('_qa_provider_recovered'):
                return {'available':False,'error':'Controlled QA provider outage','retryable':True,'qa_fixture':True}
            if 'automotive' in args['query'].lower():
                from .report_sources import automotive_context
                return automotive_context()
            from app.services.mcp_service import financial_mcp
            result=asyncio.run(financial_mcp.query(args['query']))
            return {'available':bool(result.get('evidence')),'provider_result':result,'limitations':[] if result.get('evidence') else ['Provider evidence unavailable.']}
        if name=='validated_findings':
            dependencies=args['dependencies']
            needed=('fundamental','market') if state['current']=='risk' else ('fundamental','risk')
            if any(n not in dependencies for n in needed): raise ValueError('Required validated upstream findings are absent')
            return {'available':True,'findings':deepcopy(dependencies),'consumed_task_ids':list(dependencies)}
        if name=='portfolio_exposure': return {'available':bool(args['holdings']),'exposure':exposure(args['holdings']) if args['holdings'] else None,
            'limitations':[] if args['holdings'] else ['Portfolio weights were not provided.']}
        if name=='optimize_allocations':
            dependencies=args['dependencies']
            if not all(n in dependencies for n in ('fundamental','risk')): raise ValueError('Optimization requires validated fundamental and risk inputs')
            eligible={r['documentId'] for r in dependencies['fundamental']['observations']['report_metrics'].get('records',[])}
            if any(h.get('document_id') and h['document_id'] not in eligible for h in args['holdings']):
                return {'available':False,'reason':'A holding has no verified fundamental evidence; allocation cannot be justified.'}
            result=optimize(args['holdings'],self.request.get('risk_preference','all'))
            result['validated_input_tasks']=['fundamental','risk'];result['financial_evidence_document_ids']=sorted(eligible)
            return result
        raise ValueError('Unknown tool')



def demand_impact(request,state):
    """Separate hypothetical revenue arithmetic; never overwrite reported values."""
    from decimal import Decimal
    percent=Decimal(str(request['demand_shock_pct']));rows=[]
    ledger=state.get('findings',{}).get('fundamental',{}).get('observations',{}).get('report_metrics',{}).get('records',[])
    for uid in request['document_ids']:
        candidates=[r for r in ledger if r.get('documentId')==uid and r.get('metricId') in ('Total Revenue','Revenue') and r.get('scope')=='consolidated' and r.get('evidence') and all(e.get('page') for e in r['evidence'])]
        if not candidates:continue
        record=max(candidates,key=lambda r:r.get('period',''))
        original=Decimal(str(record['value']));changed=original*(Decimal(1)-percent/100)
        rows.append({'entity':record['entity'],'period':record['period'],'unit':record['unit'],
            'reported_revenue':float(original),'hypothetical_revenue':float(changed),'revenue_change':float(changed-original),
            'status':'hypothetical assumption, not reported or forecast','evidence':deepcopy(record['evidence']),
            'formula':f"{original} * (1 - {percent}/100) = {changed}"})
    return {'demand_decline_pct':float(percent),'records':rows,
        'method':'Illustrative one-for-one demand-to-total-revenue sensitivity with unchanged prices and product mix; applies the user assumption to each selected company, not a measured automotive exposure.',
        'limitations':['This demand shock is a user assumption, not a forecast. Total group sales are a proxy, not measured automotive-only exposure.',
            'Profit and cash-flow effects cannot be calculated without cost behavior, margins and working-capital assumptions.',
            'The report-only optimizer reduces concentration using fixed cash targets and issuer caps; this revenue sensitivity does not supply asset return forecasts or change that optimization objective.']}
