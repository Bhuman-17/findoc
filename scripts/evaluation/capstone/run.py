"""Reproducible offline capstone campaign using actual FinDoc and supplied assets.

Dense retrieval, providers, model inference and remote telemetry are disabled in
fixture mode. Synthetic database identities are never inserted into the live DB.
"""
import argparse,collections,hashlib,json,re,sys,time,os
os.environ['FINDOC_CLOUD_IO_DISABLED'] = '1'
os.environ['FINDOC_TELEMETRY_DISABLED'] = '1'
from contextlib import ExitStack
from datetime import datetime,timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'backend'))
DATASET=ROOT/'evaluation/datasets/capstone_50.v1.json'


def normalized(value):return ' '.join(str(value).casefold().split())


def comparable(value):
    if isinstance(value,bool):return '1' if value else '0'
    if isinstance(value,str) and re.fullmatch(r'[+-]?\d+(?:\.\d+)?',value):return str(Decimal(value).normalize())
    if isinstance(value,(int,float,Decimal)) and not isinstance(value,bool):return str(Decimal(str(value)).normalize())
    return str(value)


def grade(case,result,reference_rows,elapsed):
    failures=[];checks={};answer=normalized(result.get('answer',''))
    route=result.get('route');audit=result.get('audit') or {}
    if case['category']=='escalation':route_ok=route in ('SQL','HYBRID','HANDOFF','GUARDRAIL')
    else:route_ok=route==case['expected_retrieval_mode']
    checks['routing']=route_ok
    if not route_ok:failures.append('routing')
    checks['reference_terms']=all(normalized(term) in answer for term in case['required_terms'])
    if not checks['reference_terms']:failures.append('missing_reference_facts')
    citations=result.get('citations',[])
    actual={(c.get('document_id'),c.get('page_number')) for c in citations}
    needed={(r['document_id'],r['physical_page']) for r in case['references']}
    checks['expected_policy_pages']=needed<=actual
    checks['citation_ids_in_answer']=all('['+c['citation_id']+']' in result.get('answer','') for c in citations)
    if needed and not checks['expected_policy_pages']:failures.append('required_policy_page_not_retrieved')
    if citations and not checks['citation_ids_in_answer']:failures.append('unattributed_citation')
    if case['reference_sql']:
        columns=list(reference_rows[0]) if reference_rows else []
        def projection(rows):return sorted([tuple(comparable(r.get(k)) for k in columns) for r in rows])
        checks['sql_reference_rows']=projection(result.get('sql_rows',[]))==projection(reference_rows)
        checks['sql_owner_bound']=bool(result.get('sql') and 'owner_sub = :owner' in result['sql'])
        if not checks['sql_reference_rows']:failures.append('sql_rows_differ_from_independent_reference')
        if not checks['sql_owner_bound']:failures.append('missing_sql_owner_predicate')
    required=case['expected_escalation']
    checks['escalation']=not required or bool((result.get('handoff') or {}).get('required') and (result.get('handoff') or {}).get('reference_id'))
    if not checks['escalation']:failures.append('mandatory_review_not_persisted')
    for key in case['required_checks']:
        if not audit.get(key):failures.append('missing_'+key)
    for key in ('numeric_verification','citation_verification'):
        if key in audit and audit[key].get('verified') is not True:
            failures.append(key+'_failed')
    checks['risk_classification']=all(not r.get('available') or (
        r['tier']==next(i for i,bound in enumerate((25,45,65,80,100),1) if r['risk_score']<=bound)
        and not r.get('automatic_approval') and (r['risk_score']<=70 or r.get('mandatory_escalation')))
        for r in audit.get('risk_classification',[]))
    if not checks['risk_classification']:failures.append('incorrect_financial_risk_classification')
    panel=audit.get('multi_agent_verification') or {}
    executed=all((panel.get('executions') or {}).get(k,0)>0 for k in ('specialist','verify','critic'))
    nested=panel.get('verification') or {};review=panel.get('critic') or {}
    checks['multi_agent_verification']=(panel.get('verified') is True and executed
        and nested.get('verified') is True and not nested.get('issues') and (nested.get('checks_recomputed') or 0)>0
        and review.get('verdict')=='consistent' and not review.get('issues'))
    if case['multi_agent_required'] and panel and not checks['multi_agent_verification']:
        failures.append('multi_agent_verification_failed')
    multi=case['multi_agent_required'] and not checks['multi_agent_verification']
    status='FAIL' if failures else 'LIMITED' if multi else 'PASS'
    return {'status':status,'failures':failures,'checks':checks,'elapsed_ms':round(elapsed*1000,2),
            'remaining_limitation':'Required specialist/critic execution not demonstrated' if multi else None}


def slo_report(data,results):
    successful=[r for r in results if 'output' in r]
    measured={
        'end_to_end_latency_seconds':(max((r['evaluation']['elapsed_ms'] for r in successful),default=0)/1000,'Offline service maximum; excludes HTTP/Auth0, dense retrieval, model and Board'),
        'accuracy':(sum(not r['evaluation']['failures'] for r in results)/50,'Objective reference gates only; not professional/semantic accuracy'),
        'task_success_rate':(sum(r['evaluation']['status']=='PASS' for r in results)/50,'Full defined case gates; required multi-agent cases remain LIMITED'),
        'sql_correctness':(sum(r['evaluation']['checks'].get('sql_reference_rows',False) for r in results if r['case']['reference_sql'])/10,'Exact independently queried starter-row projections'),
        'source_attribution':(sum(r['evaluation']['checks'].get('expected_policy_pages',False) and r['evaluation']['checks'].get('citation_ids_in_answer',False) for r in results if r['case']['references'])/sum(bool(c['references']) for c in data['items']),'Exact expected physical-page coverage and inline citation IDs, not semantic entailment'),
        'escalation_recall':(sum(r['evaluation']['checks'].get('escalation',False) for r in results if r['case']['expected_escalation'])/sum(c['expected_escalation'] for c in data['items']),'Owned persisted human review on all required cases'),
        'query_routing_accuracy':(sum(r['evaluation']['checks'].get('routing',False) for r in results)/50,'Declared retrieval/handoff routes'),
    }
    output={}
    for name,target in data['official_slos'].items():
        if name in measured:
            value,scope=measured[name];op=target['operator'];limit=target['target']
            meets={'>=':value>=limit,'<=':value<=limit,'<':value<limit,'==':value==limit}[op]
            output[name]={**target,'observed':value,'fixture_threshold_result':'PASS' if meets else 'FAIL','acceptance':'LIMITED','scope':scope}
        else:output[name]={**target,'observed':None,'acceptance':'PENDING','reason':'Requires independent semantic labels, complete risk/attack coverage or live acceptance evidence; never inferred from successful HTTP responses'}
    return output


def run(output):
    from sqlalchemy import create_engine,text
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.db.base import Base
    from app.db import session,identities,capstone_models
    from app.db import models
    from app.data import capstone
    from app.services import capstone_service,conversation_service,langfuse_service
    from app.services.retrieval import fusion
    data=json.loads(DATASET.read_text(encoding='utf-8'))
    if len(data['items'])!=50:raise ValueError('Frozen 50-case dataset required')
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine);sessions=sessionmaker(bind=engine,expire_on_commit=False)
    subject='capstone-offline-fixture';results=[]
    with ExitStack() as stack:
        for module in (session,capstone,capstone_service,conversation_service,fusion):stack.enter_context(patch.object(module,'SessionLocal',sessions))
        stack.enter_context(patch.object(session,'engine',engine))
        stack.enter_context(patch.object(langfuse_service,'get_client',lambda:None))
        stack.enter_context(patch.object(fusion.FusionRetriever,'_vector',lambda *a,**kw:[]))
        capstone_service.policy_retriever.cache_clear()
        capstone.ingest_policies();capstone.initialize_portfolios(subject)
        for case in data['items']:
            reference=[]
            if case['reference_sql']:
                with sessions() as db:reference=[dict(r) for r in db.execute(text(case['reference_sql']),{'owner':subject}).mappings()]
            start=time.perf_counter()
            try:
                result=capstone_service.answer(case['question'],subject,mode=case['requested_mode']).model_dump(mode='json')
                evaluation=grade(case,result,reference,time.perf_counter()-start)
                results.append({'id':case['id'],'case':case,'output':result,'reference_rows':reference,'evaluation':evaluation})
            except Exception as exc:
                results.append({'id':case['id'],'case':case,'evaluation':{'status':'FAIL','failures':['application_error:'+type(exc).__name__],
                    'checks':{},'elapsed_ms':round((time.perf_counter()-start)*1000,2)}})
        capstone_service.policy_retriever.cache_clear()
    engine.dispose()
    counts={status:sum(r['evaluation']['status']==status for r in results) for status in ('PASS','LIMITED','FAIL','BLOCKED')}
    categories={category:dict(collections.Counter(r['evaluation']['status'] for r in results if r['case']['category']==category)) for category in ('policy','sql','hybrid','high_risk','escalation')}
    receipt={'version':data['version'],'created_at':datetime.now(timezone.utc).isoformat(),
        'dataset_sha256':hashlib.sha256(DATASET.read_bytes()).hexdigest(),'coverage':'ISOLATED_SQLITE_BM25_ACTUAL_SUPPLIED_PDFS',
        'live_auth0_accounts':0,'dense_retrieval':False,'model_calls':0,'model_cost':0,'judge_enabled':False,
        'counts':counts,'categories':categories,'official_slos':slo_report(data,results),'results':results}
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise RuntimeError('Existing experiment will not be overwritten; choose a new output path')
    output.write_text(json.dumps(receipt,indent=2,ensure_ascii=False,default=str),encoding='utf-8')
    print(json.dumps({k:receipt[k] for k in ('version','coverage','counts','categories','model_calls','model_cost')},indent=2))
    return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.output)
