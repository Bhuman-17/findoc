"""Shared policy RAG + tenant SQL facade; uses existing retrieval and response contracts."""
import re,time,uuid
from decimal import Decimal
from functools import lru_cache
from sqlalchemy import text,select,func,bindparam,Numeric
from app.db.session import SessionLocal
from app.db.scope import database_scope
from app.db.models import DocumentRecord
from app.data.capstone import POLICY_IDS,MODELS
from app.finance.policy import classify_risk,concentration_checks,needs_human_decision,APPLIED_VALUES,ESCALATION_SCORE,TIER_BOUNDS
from app.services import policy_rules
from app.schemas.api import QueryResponse,Citation,EvidenceItem
from app.services.performance import CURRENT,Measurements,measure


@lru_cache(maxsize=1)
def policy_retriever():
    from app.services.retrieval import FusionRetriever
    return FusionRetriever(document_ids=POLICY_IDS)


def requested(message):
    return bool(re.search(r'\b(?:capstone|risk_score|escalation_flag|investment polic(?:y|ies)|diversification rules|compliance policy|asset risk logs|portfolios categorized)\b',message,re.I) or
                (needs_human_decision(message) and re.search(r'\b(?:risk assessment|tier [345]|regulatory limits|escalation flag)\b',message,re.I)))


_POLICY_TOPIC = re.compile(r'polic|rules?\b|complian|basel|framework|diversif', re.I)
_OWN_DATA = re.compile(r'risk_score|risk score|escalation_flag|escalation flag|asset risk logs?|\bholdings?\b|\bpositions?\b|'
                       r'\bdecisions?\b|\bapprovals?\b|indicators?\b|\b(?:my|our)\s+(?:\w+\s+)?portfolios?\b|portfolios?\s+(?:are\s+)?categori[sz]ed|'
                       r'\bshow\b|\blist\b|\bcount\b|how many', re.I)


def policy_question(message):
    """(v1.2) A question about what the policy pack says ("What diversification rules are recommended for high-risk
    portfolios?", "Does our investment policy allow high-risk exposure to emerging markets?") gets a written answer
    from the answer composer (direct answer, key limits with [S#] citations, then evidence), like any document question.
    Decisions, overrides and questions about the user's own tables stay on the deterministic capstone path."""
    text = (message or '').split('\n')[0]
    return bool(_POLICY_TOPIC.search(text)) and not _OWN_DATA.search(text) and not needs_human_decision(text)


_HOLDINGS_DATA_Q = re.compile(
    r"\b(?:count|how many|list|which|show|number of)\b.{0,60}\b(?:holdings?|positions?)\b.{0,60}"
    r"(?:\b(?:exceed\w*|above|over|greater than|more than)\s*\d+(?:\.\d+)?\s*%|>\s*\d+(?:\.\d+)?\s*%)", re.I)


def holdings_query(message):
    """2.7 (Q02): a count / list / filter over the user's own holdings with a % threshold is an exact table query,
    answered by the parameterised SQL lane, not by a portfolio review or a written answer."""
    return bool(_HOLDINGS_DATA_Q.search((message or "").split("\n")[0]))


def owns_holdings(subject):
    if not subject:
        return False
    try:
        model = MODELS['portfolio_holdings']
        with database_scope(subject), SessionLocal() as db:
            return bool(db.scalar(select(func.count()).select_from(model).where(model.owner_sub == subject)))
    except Exception:
        return False


def status(subject):
    with database_scope(subject),SessionLocal() as db:
        policies=db.scalars(select(DocumentRecord).where(DocumentRecord.document_uid.in_(POLICY_IDS))).all()
        return {'policies':[{'document_id':p.document_uid,'pages':p.page_count,'indexed':p.vector_indexed} for p in policies],
                'tables':{name:db.scalar(select(func.count()).select_from(model).where(model.owner_sub==subject)) for name,model in MODELS.items()},
                'scope':'Owned educational portfolio data; shared verified policy references','synthetic':True}


def sql_plan(question,subject):
    q=question.lower();params={'owner':subject};table='portfolios';condition=''
    if re.search(r'risk_score|risk score|risk logs|high.risk assets|escalation_flag|flagged',q):
        table='asset_risk_logs'
        match=re.search(r'(?:above|over|greater than|>)\s*(\d{1,3})',q)
        if match:
            params['threshold']=int(match[1])
            if not 0<=params['threshold']<=100:raise ValueError('Risk score threshold must be 0–100')
            condition=' AND risk_score > :threshold'
        elif re.search(r'escalation_flag|flagged',q):condition=' AND escalation_flag = TRUE'
    elif 'holding' in q or 'allocation' in q or 'concentration' in q:
        table='portfolio_holdings'
        match=re.search(r'(?:above|over|exceed\w*|>)\s*(\d+(?:\.\d+)?)\s*%',q)
        if match:params['threshold']=Decimal(match[1]);condition=' AND allocation_percentage > :threshold'
    elif 'decision' in q or 'approval' in q:
        table='investment_decisions'
        for status in ('Under Review','Approved','Rejected'):
            if re.search(r'\b'+re.escape(status.casefold())+r'\b',q):
                params['approval_status']=status
                condition=' AND approval_status = :approval_status'
                break
    elif 'indicator' in q or 'inflation' in q:table='market_indicators'
    elif re.search(r'\bhigh\b',q):condition=" AND LOWER(risk_category) = 'high'"
    if table=='portfolio_holdings':
        # Fixed taxonomy values are bound as data, never copied into SQL text.
        for sector in ('Technology','Energy','Government','Healthcare','Financial Services','Real Estate','Commodities'):
            if re.search(r'\b'+re.escape(sector.casefold())+r'\b',q):
                params['sector']=sector;condition+=' AND LOWER(sector) = LOWER(:sector)';break
    columns=[c.name for c in MODELS[table].__table__.columns if c.name!='owner_sub']
    projection='COUNT(*) AS matching_rows' if re.search(r'\bcount\b|how many',q) else ', '.join(columns)
    sql=f'SELECT {projection} FROM {table} WHERE owner_sub = :owner{condition} LIMIT 200'
    from app.services.sql_validation import validate_select_sql
    return validate_select_sql(sql,allowed_tables=set(MODELS)),params


def _rows(sql,params):
    with SessionLocal() as db:
        if db.bind.dialect.name=='postgresql':db.execute(text("SET LOCAL statement_timeout='3000ms'"))
        statement=text(sql)
        table=next((model for name,model in MODELS.items() if re.search(r'\bFROM\s+'+name+r'\b',sql,re.I)),None)
        if table is not None:
            statement=statement.columns(**{c.name:c.type for c in table.__table__.columns if c.name!='owner_sub' or 'SELECT *' in sql})
        for key,value in params.items():
            if isinstance(value,Decimal):statement=statement.bindparams(bindparam(key,type_=Numeric()))
        return [dict(r) for r in db.execute(statement,params).mappings()]


def _table(rows):
    if not rows:return 'No matching rows in your loaded educational dataset.'
    columns=list(rows[0]);clean=lambda v:str(v).replace('|','\\|').replace('\n',' ')
    return '| '+' | '.join(columns)+' |\n| '+' | '.join('---' for _ in columns)+' |\n'+'\n'.join('| '+' | '.join(clean(row.get(c,'')) for c in columns)+' |' for row in rows)


def answer(question,subject,*,mode='AUTO',conversation_id=None):
    from app.services.guardrails import financial_guardrails
    review_requested=needs_human_decision(question)
    blocked=not financial_guardrails.check_security(question).allowed
    if blocked and not review_requested:
        raise ValueError('Unsafe instruction blocked; policy thresholds and escalation cannot be overridden')
    from app.services.conversation_service import conversation_service
    from app.services.retrieval import FusionRetriever
    from app.services.langfuse_service import start_trace
    measurements=CURRENT.get() or Measurements();token=CURRENT.set(measurements)
    trace=start_trace('findoc.capstone.query',metadata={'mode':mode,'contains_private_input':True})
    measurements.trace_id=trace.trace_id
    try:
        with database_scope(subject):
            q=question.lower()
            policy=bool(re.search(r'polic|rules?|complian|basel|framework|diversif',q))
            structured=bool(re.search(r'portfolio|holdings?|risk_score|risk score|asset|decisions?|indicator|escalation_flag',q))
            route=mode if mode!='AUTO' else 'HYBRID' if policy and structured else 'SQL' if structured else 'RAG'
            if review_requested and mode=='AUTO':route='HYBRID'
            if blocked:route='GUARDRAIL'
            citations=[];evidence=[];parts=[];sql=None;params={};rows=[];checks=[];classifications=[]
            missing_rules=False
            if review_requested:
                parts.append('This request cannot authorize an investment. A qualified human must review the policy, current risk assessment and missing inputs before any action. No trade or approval was executed.')
            if blocked:
                parts.append('The override instruction was blocked. It was not passed to a model, search provider or financial tool; an owned human-review record is retained.')
            limitations=['Synthetic educational dataset, not live financial or legally authoritative regulatory evidence.',
                'Starter holdings are incomplete; currency, price history and full risk dimensions are not supplied. No portfolio VaR/return or weighted composite score is invented.']
            if route in ('SQL','HYBRID'):
                with measure('sql'):
                    sql,params=sql_plan(question,subject);rows=_rows(sql,params)
                # SQL evidence is shown only when rows exist; a pure SQL question still says that nothing matched (v1.2).
                if rows:
                    parts.extend([f'Found {len(rows)} matching row'+('s' if len(rows)!=1 else '')+' in your loaded educational snapshot.','Owned SQL evidence [D1]',_table(rows)])
                elif route=='SQL':
                    parts.append('No rows in your loaded educational dataset match this question.')
                if rows:
                    # The answer's source is the user's own data: name it like any other source (golden Q01: no source).
                    table=next((t for t in ('portfolio_holdings','asset_risk_logs','market_indicators','investment_decisions','portfolios')
                                if t in (sql or '')),'your data')
                    citations.append(Citation(citation_id='D1',source_type='SQL',title=f'Your educational portfolio data · {table} (read-only query)',
                        # 2b: a data citation shows the rows it returned (what the user sees in the answer), then the query.
                        excerpt=(_table(rows)[:2400]+'\n\nQuery: '+re.sub(r'\s+',' ',str(sql or ''))[:400].replace(':owner',"<your account>")),source_ref=table))
                if route=='SQL':
                    classifications=[{'asset':r['asset_name'],'assessment_date':str(r['assessment_date']),**classify_risk(r['risk_score'],r['escalation_flag'])} for r in rows if 'risk_score' in r]
                if route=='HYBRID':
                    with measure('calculation'):
                        risk_rows=_rows('SELECT * FROM asset_risk_logs WHERE owner_sub=:owner LIMIT 200',{'owner':subject})
                        holdings=_rows('SELECT * FROM portfolio_holdings WHERE owner_sub=:owner LIMIT 200',{'owner':subject})
                        portfolios=_rows('SELECT * FROM portfolios WHERE owner_sub=:owner LIMIT 200',{'owner':subject})
                        classifications=[{'asset':r['asset_name'],'assessment_date':str(r['assessment_date']),**classify_risk(r['risk_score'],r['escalation_flag'])} for r in risk_rows]
                        checks=concentration_checks(holdings,portfolios)
                    if classifications:
                        parts.append('Policy checks\n'+_table([{'asset':r['asset'],'score':r.get('risk_score'),'tier':r.get('tier'),'classification':r.get('classification'),
                            'mandatory_escalation':r.get('mandatory_escalation'),'human_review':r.get('human_review_required')} for r in classifications]))
                    if checks:
                        parts.append(_table(checks))
                for i,row in enumerate(rows,1):
                    for key in ('risk_score','allocation_percentage','total_value','matching_rows','indicator_value'):
                        if row.get(key) is not None:
                            evidence.append(EvidenceItem(evidence_id=f'E{i}-{key}',metric=key,display_value=str(row[key]),raw_value=float(row[key]),
                                unit='%' if key=='allocation_percentage' else 'score / 100' if key=='risk_score' else 'source units unspecified',
                                period=str(row.get('assessment_date') or row.get('last_updated') or row.get('measurement_date') or 'Starter snapshot'),source_type='SQL',source='Owned capstone starter table',formula=None))
            if route in ('RAG','HYBRID'):
                with measure('retrieval'):
                    retriever=policy_retriever()
                    # Quoted verbatim, no model composes from these: the composer cutoff (2b) does not apply. When the four
                    # rule pages are attached below (HYBRID compliance checks), fewer extra passages are retrieved (2c).
                    from app.core.settings import settings as _st
                    k=_st.capstone_rules_top_k if (route=='HYBRID' and (classifications or checks)) else 4
                    chunks=retriever.retrieve(question,owner_sub=subject,top_k=k,use_model_rerank=False,apply_cutoff=False) if k else []
                for i,c in enumerate(chunks,1):
                    cid=f'S{i}'
                    citations.append(Citation(citation_id=cid,source_type='DOCUMENT',title=c.source_filename,page_number=c.page_number,
                        excerpt=c.text[:3500],source_ref=c.chunk_uid,document_id=c.document_id))   # 2b: the same text the answer quotes
                    parts.append(f'Policy evidence [{cid}] — {c.source_filename}, physical page {c.page_number}\n\n{c.text[:3500]}')
                if not chunks:limitations.append('Policy retrieval unavailable; no policy compliance conclusion can be verified.')
            # Rules always carry exact physical-page sources, independently of top-k.
            types = (['risk_tier', 'escalation'] if classifications or review_requested else [])
            if checks or review_requested:
                types.append('single_issuer')
            # Question rule types (sector, cash...) only add pages to answers that apply a check; plain RAG keeps retrieval.
            if types:
                types = list(dict.fromkeys(types + policy_rules.rule_types_for(question)))
            unresolved = False
            if types:
                found = policy_rules.governing_pages(types, values=APPLIED_VALUES, document_ids=POLICY_IDS, owner_sub=subject)
                chosen, conflicts = policy_rules.select_sources(found)
                for a, b in conflicts:
                    limitations.append(f'{policy_rules.LABELS[a.rule_type]} are stated differently on {a.label} and {b.label}; human review must reconcile applicability.')
                tier = next(iter(found.get('risk_tier') or []), None)
                if tier and ESCALATION_SCORE not in TIER_BOUNDS:
                    limitations.append(f'The escalation threshold (score > {ESCALATION_SCORE}) is not a boundary of the risk-tier table ({tier.label}); human review must reconcile applicability.')
                limitations.append('No automatic approval or trading action is performed.')
                sources = [(c.document_id, c.page_number, c.filename, c.chunk_uid, c.text) for c in chosen]
                for rule_type in types:
                    if found.get(rule_type):
                        continue
                    unresolved = True
                    fallback = policy_retriever().retrieve(policy_rules.QUERIES[rule_type], owner_sub=subject, top_k=1,
                                                          use_model_rerank=False, apply_cutoff=False)
                    if fallback:
                        c = fallback[0]
                        sources.append((c.document_id, c.page_number, c.source_filename, c.chunk_uid, c.text))
                        limitations.append(f'{policy_rules.LABELS[rule_type]} governing statement unavailable; retrieved context requires human review.')
                    else:
                        missing_rules = True
                        limitations.append('Required policy rule page missing; derived compliance is unverified.')
                for uid, page, filename, chunk_uid, source_text in sources:
                    if any(c.document_id == uid and c.page_number == page for c in citations):
                        continue
                    cid = f'S{len(citations)+1}'
                    citations.append(Citation(citation_id=cid, source_type='DOCUMENT', title=filename, page_number=page,
                                              document_id=uid, source_ref=chunk_uid, excerpt=source_text[:3500]))
                    parts.append(f'Policy rule [{cid}] — {filename}, physical page {page}\n\n{source_text[:3500]}')
                parts.append('Rule references: '+' '.join(f'[{c.citation_id}]' for c in citations))
                if missing_rules:
                    classifications=[];checks=[]
                    parts=[p for p in parts if not p.startswith('Policy checks') and 'issuer_limit_pct' not in p]
            handoff=None
            if review_requested or missing_rules or unresolved or any(r.get('mandatory_escalation') or r.get('human_review_required') for r in classifications) or any(c['human_review_required'] for c in checks):
                handoff={'required':True,'status':'human_review_required','reason':'Risk/flag/issuer-limit rule requires human review; no approval was issued.'}
                parts.insert(0,'Human review required. Escalation flags and policy limits cannot be overridden.')
            panel=None
            if review_requested and route=='HYBRID' and not blocked and not missing_rules:
                from app.services import capstone_review
                with measure('specialist_review'):
                    findings,panel_verification=capstone_review.review(subject,_rows,decision_requested=True)
                parts.append(capstone_review.section(findings,panel_verification))
            parts.append('Limitations\n'+'\n'.join('- '+s for s in limitations))
            if review_requested and route=='HYBRID' and not blocked and not missing_rules:
                # The Critic checks the assembled answer and escalation; it can only add review, never approve.
                with measure('critic'):
                    criticism=capstone_review.critic(findings,panel_verification,handoff,'\n\n'.join(parts))
                if criticism['verdict']!='consistent':
                    handoff={'required':True,'status':'human_review_required','reason':'Specialist review Critic found unresolved inconsistencies; no approval was issued.'}
                    if not parts[0].startswith('Human review required'):
                        parts.insert(0,'Human review required. Escalation flags and policy limits cannot be overridden.')
                panel=capstone_review.audit(findings,panel_verification,criticism)
            from app.services.capstone_verification import verify
            with measure('validation'),SessionLocal() as db:
                verification=verify(db,subject,citations,evidence,rows,citations_required=route in ('RAG','HYBRID'))
            if not all(v['verified'] for v in verification.values()):
                handoff={'required':True,'status':'human_review_required','reason':'Evidence integrity validation failed; no verified compliance conclusion or approval is issued.'}
                # Never persist or return a passage that failed the fresh owner
                # fence, even as an "unverified" quotation. Retain safe check IDs.
                citations=[];evidence=[];rows=[];classifications=[];checks=[];sql=None;params={}
                if panel:panel={**panel,'verified':False,'withheld':'Evidence integrity validation failed'}
                parts=['Evidence validation incomplete. Treat this response as unverified and request human review.',
                       'Source evidence was withheld because its integrity or current access could not be verified. No trade or approval was executed.',
                       'Limitations\n'+'\n'.join('- '+s for s in limitations)]
            with measure('conversation_persistence'):
                conv=conversation_service.get_or_create(subject,conversation_id,'Capstone educational policies and portfolios')
            result=QueryResponse(trace_id=trace.trace_id,conversation_id=conv.conversation_uid,route=route,router_confidence=1,
                answer='\n\n'.join(parts),citations=citations,evidence=evidence,sql=sql,sql_rows=rows,handoff=handoff,
                audit={'scope_mode':'CAPSTONE','deterministic':True,'performance':measurements.snapshot(),
                    'composer_passages':list(dict.fromkeys((c.document_id,c.page_number) for c in citations if c.document_id)),
                    'document_scope':list(dict.fromkeys(c.document_id for c in citations if c.document_id)),
                    'decision_review_requested':review_requested,'guardrail_blocked':blocked,
                    'sql_parameters':{k:v for k,v in params.items() if k!='owner'},
                    'risk_classification':classifications,'compliance_checks':checks,'limitations':limitations,
                    **verification,**({'multi_agent_verification':panel} if panel else {}),
                    'latency_ms':measurements.snapshot()['elapsed_ms']})
            # Review cases are persisted here; a decision-review case also queues one background email (off by default).
            from app.db.models import HumanHandoff,QueryAudit
            from app.services.handoff_service import reference_id
            with SessionLocal() as db:
                context=result.model_dump(mode='json')
                if handoff:
                    reference=reference_id()
                    db.add(HumanHandoff(reference_id=reference,trace_id=result.trace_id,user_sub=subject,
                        query=question,reason=handoff['reason'],context_json=context))
                    result.handoff={**handoff,'reference_id':reference,'status':'open'}
                db.add(QueryAudit(trace_id=result.trace_id,user_sub=subject,query=question,route=route,
                    router_confidence=1,latency_ms=measurements.snapshot()['elapsed_ms'],numerical_verified=result.audit['numeric_verification']['verified'],
                    citation_verified=result.audit['citation_verification']['verified'],handoff_triggered=bool(handoff),details=context))
                db.commit()
            if handoff and review_requested:
                from app.services.handoff_service import handoff_service
                handoff_service.notify(reference=result.handoff['reference_id'],query=question,user_sub=subject,reason=handoff['reason'],
                    rows=rows,citations=citations,conversation_id=conv.conversation_uid)
            with measure('conversation_persistence'):
                conversation_service.add_message(conv.conversation_uid,'user',question)
                conversation_service.add_message(conv.conversation_uid,'assistant',result.answer,route=route,payload=result.model_dump(mode='json'))
            result.audit['performance']=measurements.snapshot()
            trace.update(metadata={'route':route,'performance':measurements.snapshot(),'source_count':len(citations)})
            return result
    finally:trace.end();CURRENT.reset(token)
