"""Actual FastAPI TestClient HTTP endpoint integration against SQLite fixture.

Mocks only database engine and Auth0 JWT verification: it does not test real Auth0,
PostgreSQL, full app startup, browser, MCP or model providers. Uses real action router,
Pydantic validation, SQLAlchemy storage, source ownership and response JSON.
"""
from __future__ import annotations
import sys, types, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
import sqlalchemy
from sqlalchemy.pool import StaticPool
original_create_engine=sqlalchemy.create_engine
sqlalchemy.create_engine=lambda *args,**kwargs: original_create_engine('sqlite://',future=True,
    connect_args={'check_same_thread':False},poolclass=StaticPool)
# Production validates Auth0 tokens with PyJWT; this test overrides authentication explicitly.
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.services.auth_service import get_current_user, CurrentUser
from app.fin.actions.routes import router
from app.db.base import Base
from app.db.session import engine, SessionLocal
from app.db.models import DocumentRecord, DocumentMetric, FinWorkspaceArtifact
Base.metadata.create_all(bind=engine,tables=[DocumentRecord.__table__,DocumentMetric.__table__,FinWorkspaceArtifact.__table__])
with SessionLocal() as db:
    db.add(DocumentRecord(document_uid='HTTP-A',owner_sub='alice',company_name='Fixture Corp',
        filename='annual.pdf',stored_path='synthetic',file_type='pdf',fiscal_year=2025,status='processed'))
    db.add(DocumentRecord(document_uid='HTTP-B',owner_sub='bob',company_name='Other Corp',
        filename='annual.pdf',stored_path='synthetic',file_type='pdf',fiscal_year=2025,status='processed'))
    for y,v in [(2023,120),(2024,110),(2025,105)]:
        db.add(DocumentMetric(document_uid='HTTP-A',company_name='Fixture Corp',fiscal_year=y,
            metric_name='Total Revenue',raw_value=v,unit='EUR million',source_page=11,
            metadata_json={'period':f'FY{y}','scope':'consolidated','definition':'Total Revenue'}))
    db.commit()
app=FastAPI();app.include_router(router)
identity={'sub':'alice'}
app.dependency_overrides[get_current_user]=lambda:CurrentUser(sub=identity['sub'], username='Fixture',
    email=None,role='analyst',roles=('analyst',),permissions=())
checks=[]
def check(condition, name):
    if not condition: raise AssertionError(name)
    checks.append(name)
with TestClient(app) as client:
    r=client.get('/api/fin/artifacts')
    check(r.status_code==200 and r.json()=={'artifacts':[]}, 'GET user artifact list initially empty')
    r=client.post('/api/fin/actions',json={'action_type':'create_chart','document_id':'HTTP-B'})
    check(r.status_code==404,'Unauthorized document ID returns 404')
    r=client.post('/api/fin/actions',json={'action_type':'create_chart','document_id':'HTTP-A','metric_id':'revenue','years':[2023,2024,2025],'idempotency_key':'HTTP-A-1'})
    check(r.status_code==200,'POST create chart responds successfully')
    artifact=r.json()['artifact'];aid=artifact['artifactId']
    check(artifact['payload']['data'][1]['value']==110 and artifact['payload']['sources'][0]['page']==11,
        'Chart payload returns sourced reporting period and page')
    r=client.post('/api/fin/actions',json={'action_type':'create_chart','document_id':'HTTP-A','metric_id':'revenue','years':[2023,2024,2025],'idempotency_key':'HTTP-A-1'})
    check(r.status_code==200 and r.json()['replayed'],'Duplicate create action replays')
    r=client.post('/api/fin/actions',json={'action_type':'pin_dashboard_widget','artifact_id':aid})
    check(r.status_code==200 and r.json()['artifact']['pinned'],'POST pin persists')
    r=client.get('/api/fin/artifacts?pinned=true')
    check(r.status_code==200 and len(r.json()['artifacts'])==1,'GET pinned query lists widget')
    identity['sub']='bob'
    r=client.get('/api/fin/artifacts')
    check(r.status_code==200 and len(r.json()['artifacts'])==0,'GET never exposes other tenant widgets')
    r=client.post('/api/fin/actions',json={'action_type':'delete_widget','artifact_id':aid})
    check(r.status_code==404,'DELETE action refuses cross-owner widget')
    identity['sub']='alice'
    r=client.post('/api/fin/actions',json={'action_type':'create_chart','metric_id':'nonsense','document_id':'HTTP-A'})
    check(r.status_code==422,'Unsupported financial metric rejects rather than guessing')
    r=client.post('/api/fin/actions',json={'action_type':'evaluate_js','document_id':'HTTP-A'})
    check(r.status_code==422,'Unlisted code execution action type is rejected by Pydantic')
print(json.dumps({'type':'actual HTTP in-process FastAPI TestClient, Auth0 and DB engine mocked',
                  'passed':len(checks),'checks':checks},indent=2))
