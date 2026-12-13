"""SQLite-backed action integration (NOT PostgreSQL or browser E2E).

Runs in its own process and replaces only the DB engine before application imports.
Exercises actual SQLAlchemy models, service, persistence, ownership and math.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))
import sqlalchemy
from sqlalchemy.pool import StaticPool
old_create_engine=sqlalchemy.create_engine
sqlalchemy.create_engine=lambda *args,**kwargs:old_create_engine('sqlite://',future=True,
    connect_args={'check_same_thread':False}, poolclass=StaticPool)
from app.db.session import engine,SessionLocal
from app.db.base import Base
from app.db.models import Conversation, Message, DocumentMetric, DocumentRecord, FinWorkspaceArtifact
from app.fin.actions.service import FinActionRequest, execute, list_artifacts
from app.domain.financial.resolver import growth_pct, resolve_metric_series, MetricResolutionError
from fastapi import HTTPException

Base.metadata.create_all(bind=engine,tables=[Conversation.__table__,Message.__table__,DocumentRecord.__table__,
     DocumentMetric.__table__,FinWorkspaceArtifact.__table__])
checks=[]
def check(label,statement):
    if not statement: raise AssertionError(label)
    checks.append(label)

with SessionLocal() as db:
    db.add(DocumentRecord(document_uid='A-MERC',owner_sub='alice',filename='Mercedes_2025.pdf',
        stored_path='synthetic-fixture-only',company_name='Mercedes-Benz',fiscal_year=2025,file_type='pdf',status='processed'))
    db.add(DocumentRecord(document_uid='B-BMW',owner_sub='bob',filename='BMW_2025.pdf',
        stored_path='synthetic-fixture-only',company_name='BMW',fiscal_year=2025,file_type='pdf',status='processed'))
    db.add(Conversation(conversation_uid='alice-conv',user_sub='alice',title='Analysis'))
    for year,value in [(2023,153.2),(2024,151.2),(2025,140.0)]:
        db.add(DocumentMetric(document_uid='A-MERC',company_name='Mercedes-Benz',fiscal_year=year,
            metric_name='Total Revenue',raw_value=value,unit='EUR billion',source_page=31,
            metadata_json={'period':f'FY{year}','scope':'consolidated','definition':'Total Revenue'}))
    db.commit()

check('FIN-09 negative revenue growth',abs(float(growth_pct('153.2','151.2'))+1.30548302872)<0.0000001)
req=FinActionRequest(action_type='create_chart',document_id='A-MERC',metric_id='revenue',growth=True,
    conversation_id='alice-conv',original_query='Graph revenue growth FY2023-FY2025',idempotency_key='golden-fixture-1')
r=execute(req,'alice'); artifact=r['artifact']
check('FIN-05 created sourced chart',artifact['kind']=='line' and len(artifact['payload']['data'])==2)
check('FIN-09 chart retained negative sign',artifact['payload']['data'][0]['value']<0)
check('FIN-22 cited PDF page',artifact['payload']['sources'][0]['page']==31)
check('FIN-21 action survives DB session reopen',len(list_artifacts('alice'))==1)
check('FIN-21 idempotent action replay',execute(req,'alice')['replayed'] and len(list_artifacts('alice'))==1)
execute(FinActionRequest(action_type='pin_dashboard_widget',artifact_id=artifact['artifactId']),'alice')
check('FIN-21 pin survives DB session reopen',len(list_artifacts('alice',pinned=True))==1)
check('FIN-20 other owner cannot list',len(list_artifacts('bob'))==0)
try:
    execute(FinActionRequest(action_type='unpin_dashboard_widget',artifact_id=artifact['artifactId']),'bob')
    raise AssertionError('Other owner modified artifact')
except HTTPException as exc:
    check('FIN-20 other owner cannot modify',exc.status_code==404)
try:
    execute(FinActionRequest(action_type='create_chart',document_id='B-BMW'),'alice')
    raise AssertionError('Other owner read financial source')
except HTTPException as exc:
    check('FIN-20 other owner cannot read',exc.status_code==404)
r2=execute(FinActionRequest(action_type='create_table',document_id='A-MERC',metric_id='revenue'),'alice')
check('FIN-06 built sourced table',r2['artifact']['kind']=='table' and len(r2['artifact']['payload']['rows'])==3)
with SessionLocal() as db:
    hist=db.query(Message).all()
    check('FIN-21 persisted conversation action and response',len(hist)==2 and hist[1].payload['artifact']['artifactId']==artifact['artifactId'])
    db.add(DocumentMetric(document_uid='A-MERC',company_name='Mercedes-Benz',fiscal_year=2024,
        metric_name='Total Revenue',raw_value=160.0,unit='EUR billion',source_page=40,
        metadata_json={'period':'FY2024','scope':'consolidated','definition':'Total Revenue'}))
    db.commit()
    try:
        resolve_metric_series(db,'A-MERC','revenue')
        raise AssertionError('Like-for-like material conflict not rejected')
    except MetricResolutionError:
        check('FIN-10 same-definition conflicts rejected',True)
    # Scope mismatch should never be conflated with same-definition contradiction.
    db.add(DocumentMetric(document_uid='A-MERC',company_name='Mercedes-Benz',fiscal_year=2024,
        metric_name='Free Cash Flow',raw_value=7.5,unit='EUR billion',source_page=44,
        metadata_json={'period':'FY2024','scope':'industrial','definition':'FCF industrial'}))
    db.add(DocumentMetric(document_uid='A-MERC',company_name='Mercedes-Benz',fiscal_year=2024,
        metric_name='Free Cash Flow',raw_value=8.5,unit='EUR billion',source_page=54,
        metadata_json={'period':'FY2024','scope':'consolidated','definition':'OCF - capex proxy'}))
    db.commit()
    fcf=resolve_metric_series(db,'A-MERC','free_cash_flow')
    check('FIN-10 different-scope FCF kept separate',len(fcf)==1 and fcf[0]['scope']=='consolidated')

from app.services.market_intents import is_gold_quote_request
from app.services.handoff_service import HandoffService
check('FIN-03 gold typo classified as gold', is_gold_quote_request('What is the rate og gold?'))
check('FIN-03 FX is never accidentally gold', not is_gold_quote_request('USD to INR exchange rate'))
check('FIN-03 gold mining income query is not a spot quote', not is_gold_quote_request('Analyze Gold Mining Corp revenue'))
review=HandoffService()
check('FIN-13 normal verified finance answer bypasses Human Review',not review.should_handoff(route='RAG',explicit=False,confidence=0.55,no_evidence=False,numeric_verified=True,citation_verified=True)[0])
check('FIN-13 transient numeric warning bypasses Human Review',not review.should_handoff(route='SQL',explicit=False,confidence=0.55,no_evidence=False,numeric_verified=False,citation_verified=True)[0])
check('FIN-13 unresolved verified conflict requires Human Review',review.should_handoff(route='RAG',explicit=False,confidence=0.75,no_evidence=False,numeric_verified=False,conflicting_evidence=True)[0])

print(json.dumps({'type':'SQLite SQLAlchemy integration, external services mocked/not used',
                  'passed':len(checks),'checks':checks},indent=2))
