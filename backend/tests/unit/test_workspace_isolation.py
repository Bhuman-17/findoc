"""Real isolated SQL/HTTP boundaries; no live identities, files or providers."""
import asyncio
import base64
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
import jwt
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import DocumentRecord, DocumentChunk, HumanHandoff, IngestionJob
from app.investment.models import BoardRun
from app.services import auth_service as auth


def identity(role='Analyst', sub='alice'):
    roles=(role,)
    return auth.CurrentUser(sub=sub,username='Fixture',email=None,role=role,
                            roles=roles,permissions=auth.permissions_for_roles(roles))


def test_warm_vector_transport_does_not_cache_document_authorization(workspace,monkeypatch):
    from app.core.settings import settings
    from app.services.retrieval.fusion import FusionRetriever
    monkeypatch.setattr(settings,'azure_openai_api_key','fixture-only')
    retriever=FusionRetriever();calls=[]
    class Transport:
        def as_retriever(self,**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(retrieve=lambda query:[])
    retriever._vector_transport=Transport()
    assert retriever._vector('revenue',2,None,None,'A','alice')==[] and len(calls)==1
    with workspace.sessions() as db:
        row=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid=='A'))
        row.owner_sub='bob';db.commit()
    assert retriever._vector('revenue',2,None,None,'A','alice')==[] and len(calls)==1


@pytest.fixture
def workspace(monkeypatch):
    from app.api import routes, analytics
    from app.investment import routes as board_routes
    from app.investment import service as board_service
    from app.services import conversation_service, ingestion_job_service, handoff_service
    from app.services.retrieval import fusion
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    sessions=sessionmaker(bind=engine,expire_on_commit=False)
    for module in (routes,board_routes,board_service,conversation_service,ingestion_job_service,handoff_service,fusion):
        monkeypatch.setattr(module,'SessionLocal',sessions)
    with sessions() as db:
        for uid,owner in [('A','alice'),('B','bob'),('D','demo-public'),('L',None)]:
            db.add(DocumentRecord(document_uid=uid,owner_sub=owner,filename=uid+'.pdf',
                stored_path='fixture-unavailable',company_name='Fixture Company',file_type='pdf'))
            db.add(DocumentChunk(chunk_uid=uid+'-1',document_uid=uid,chunk_text=uid+' private evidence',
                company_name='Fixture Company',source_filename=uid+'.pdf',page_number=1))
        for owner in ('alice','bob'):
            db.add(HumanHandoff(reference_id=owner+'-review',trace_id=owner+'-trace',user_sub=owner,
                query=owner+' confidential question',reason='fixture review',context_json={'private':owner}))
            db.add(IngestionJob(job_uid=owner+'-job',user_sub=owner,filename=owner+'.pdf',stored_path='fixture-unavailable'))
            db.add(BoardRun(run_id=owner+'-run',owner_sub=owner,status='completed',
                request_json={'document_ids':['A' if owner=='alice' else 'B']},state_json={}))
        db.commit()
    current={'user':identity()}
    app=FastAPI()
    app.include_router(routes.router);app.include_router(board_routes.router);app.include_router(analytics.router)
    app.dependency_overrides[auth.get_current_user]=lambda:current['user']
    with TestClient(app) as client:
        yield SimpleNamespace(client=client,current=current,sessions=sessions,fusion=fusion)
    engine.dispose()


@pytest.mark.parametrize('role',['Analyst','Reviewer','Admin'])
def test_roles_list_only_owned_and_explicit_demo_documents(workspace,role):
    workspace.current['user']=identity(role)
    r=workspace.client.get('/api/documents')
    assert r.status_code==200
    assert {d['document_id'] for d in r.json()}=={'A','D'}
    assert not {'docs:read_all','docs:delete_all'} & set(workspace.current['user'].permissions)


@pytest.mark.parametrize('role',['Analyst','Reviewer','Admin'])
@pytest.mark.parametrize('method,path,body',[
    ('GET','/api/documents/B/file',None),
    ('GET','/api/research/B/workspace',None),
    ('GET','/api/dashboard?document_id=B',None),
    ('DELETE','/api/documents/B',None),
    ('POST','/api/query',{'message':'Show revenue','document_id':'B'}),
    ('POST','/api/query/stream',{'message':'Show revenue','document_id':'B'}),
    ('POST','/api/analytics/statements',{'document_ids':['B']}),
    ('GET','/api/documents/ingestion/bob-job',None),
    ('GET','/api/board/runs/bob-run',None),
])
def test_foreign_resources_are_denied_before_tools_or_models(workspace,role,method,path,body):
    workspace.current['user']=identity(role)
    r=workspace.client.request(method,path,**({'json':body} if body else {}))
    assert r.status_code==404
    assert 'confidential' not in r.text and 'private evidence' not in r.text
    with workspace.sessions() as db:
        assert db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid=='B')) is not None


@pytest.mark.parametrize('role',['Reviewer','Admin'])
def test_review_queue_is_shared_for_reviewer_and_admin_roles_only(workspace,role):
    # v1.2 (28 Nov, owner decision): the review queue is shared across users for the Reviewer and Admin roles.
    # Users appear only as a hashed id and the stored context is not returned; analysts keep the owner boundary.
    workspace.current['user']=identity(role)
    rows=workspace.client.get('/api/handoffs').json()
    assert sorted(r['reference_id'] for r in rows)==['alice-review','bob-review']
    assert all(r['user'] not in ('alice','bob') for r in rows) and 'private' not in str(rows)
    assert workspace.client.patch('/api/handoffs/bob-review',json={'status':'resolved'}).status_code==200
    with workspace.sessions() as db:
        assert db.scalar(select(HumanHandoff).where(HumanHandoff.user_sub=='bob')).status=='resolved'


def test_analyst_review_access_retains_owner_boundary(workspace):
    workspace.current['user']=identity('Analyst')
    assert workspace.client.get('/api/handoffs').status_code==403
    assert workspace.client.patch('/api/handoffs/bob-review',json={'status':'resolved'}).status_code==403
    assert workspace.client.get('/api/handoffs/bob-review/status').status_code==404
    assert workspace.client.get('/api/handoffs/alice-review/status').json()['status']=='open'
    with workspace.sessions() as db:
        assert db.scalar(select(HumanHandoff).where(HumanHandoff.user_sub=='bob')).status=='open'


def test_unassigned_legacy_document_is_not_adopted(workspace):
    assert workspace.client.get('/api/documents/L/file').status_code==404
    with workspace.sessions() as db:
        assert db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid=='L')).owner_sub is None


def test_keyword_and_direct_vector_access_reject_foreign_or_unassigned_documents(workspace,monkeypatch):
    from app.core.settings import settings
    monkeypatch.setattr(settings,'azure_openai_api_key','fixture-not-a-provider-key')
    retriever=workspace.fusion.FusionRetriever()
    assert {r.document_uid for r in retriever._rows(owner_sub='alice')}=={'A','D'}
    for uid in ('B','L'):
        assert retriever._rows(document_id=uid,owner_sub='alice')==[]
        assert retriever._vector('risk',2,None,None,uid,owner_sub='alice')==[]


def test_vector_results_cannot_inject_foreign_or_poisoned_text(monkeypatch):
    from llama_index.core.schema import TextNode,NodeWithScore
    from app.services.retrieval.fusion import FusionRetriever
    r=FusionRetriever()
    own=TextNode(id_='A-1',text='Authorized evidence',metadata={'document_id':'A'})
    foreign=TextNode(id_='B-1',text='Foreign private evidence',metadata={'document_id':'B'})
    poisoned=TextNode(id_='A-1',text='Poisoned vector payload',metadata={'document_id':'B'})
    monkeypatch.setattr(r,'_nodes',lambda *a:[own])
    monkeypatch.setattr(r,'_bm25',lambda *a,**kw:[])
    monkeypatch.setattr(r,'_vector',lambda *a,**kw:[NodeWithScore(node=foreign,score=1),NodeWithScore(node=poisoned,score=.9)])
    monkeypatch.setattr(r,'_llm_rerank',lambda q,rows:rows)
    monkeypatch.setattr(r,'_expand_context',lambda rows,q:rows)
    result=r.retrieve('risk',owner_sub='alice',document_id='A')
    assert len(result)==1 and result[0][0]=='A-1'
    assert result[0][1].get_content()=='Authorized evidence'
    assert result[0][1].metadata['document_id']=='A'


def test_handoff_service_requires_owner_even_without_http(workspace):
    from app.services.handoff_service import handoff_service
    assert handoff_service.list_open()==[]
    assert [r['reference_id'] for r in handoff_service.list_open(user_sub='alice')]==['alice-review']


def test_worker_rejects_legacy_read_all_flag_before_reusing_checkpoint(workspace,monkeypatch):
    from app.investment import service,observability
    from app.services import langfuse_service
    monkeypatch.setattr(service,'SessionLocal',workspace.sessions)
    monkeypatch.setattr(observability,'get_client',lambda:None)
    monkeypatch.setattr(langfuse_service,'get_client',lambda:None)
    monkeypatch.setattr(service,'event',lambda *a,**kw:None)
    built=[]
    monkeypatch.setattr(service,'build_graph',lambda *a,**kw:built.append(a))
    with workspace.sessions() as db:
        row=db.scalar(select(BoardRun).where(BoardRun.run_id=='alice-run'))
        row.request_json={'document_ids':['B'],'_read_all':True}
        row.status='running';row.lease='fixture-lease';db.commit()
    service.execute('alice','alice-run','fixture-lease')
    assert built==[]
    with workspace.sessions() as db:
        row=db.scalar(select(BoardRun).where(BoardRun.run_id=='alice-run'))
        assert row.status=='failed' and 'PermissionError' in row.state_json['error']
        assert row.request_json['_read_all'] is True


@pytest.mark.parametrize('subject',[None,'','   ',42,'x'*256])
def test_verified_token_without_usable_subject_is_rejected(monkeypatch,subject):
    monkeypatch.setattr(auth,'_local_auth_enabled',lambda:False)
    monkeypatch.setattr(auth,'_decode',lambda token:{'sub':subject})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(auth.get_current_user(HTTPAuthorizationCredentials(scheme='Bearer',credentials='fixture')))
    assert exc.value.status_code==401


@pytest.mark.parametrize('missing',['sub','exp'])
def test_signed_token_must_include_subject_and_expiry(monkeypatch,missing):
    from app.core.settings import settings
    key='synthetic-test-signing-material-only'
    monkeypatch.setattr(auth,'settings',SimpleNamespace(auth0_algorithms=['HS256'],
        auth0_domain='fixture.invalid',api_audience='fixture-audience'))
    monkeypatch.setattr(auth,'_jwks',lambda **kw:{'keys':[{'kid':'fixture','kty':'oct','k':base64.urlsafe_b64encode(key.encode()).decode().rstrip('=')}]})
    claims={'sub':'alice','exp':int(time.time())+60,'iss':'https://fixture.invalid/','aud':'fixture-audience'}
    claims.pop(missing)
    token=jwt.encode(claims,key,algorithm='HS256',headers={'kid':'fixture'})
    with pytest.raises(HTTPException) as exc:auth._decode(token)
    assert exc.value.status_code==401
