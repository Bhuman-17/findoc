"""Real RS256 validation with two synthetic identities; never live Auth0 accounts.

File-backed isolated SQLite permits concurrent requests without shared-connection
artifacts. PostgreSQL RLS is measured by the separate rollback-only diagnostic.
"""
from concurrent.futures import ThreadPoolExecutor
import time
from types import SimpleNamespace
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
import json
import jwt
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import create_engine,select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def signed_workspace(monkeypatch,tmp_path):
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization
    from app.services import auth_service as auth,conversation_service,handoff_service,ingestion_job_service,storage_lifecycle
    from app.api import routes,analytics,capstone as capstone_api
    from app.investment import routes as board_routes
    from app.db import session,identities,capstone_models
    from app.db.base import Base
    from app.db.models import DocumentRecord,DocumentChunk
    from app.db.scope import DatabaseScopeMiddleware,PRINCIPAL,SYSTEM
    from app.services.retrieval import fusion
    private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    private_pem=private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
    public_pem=private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    public=json.loads(RSAAlgorithm.to_jwk(private.public_key()))|{'kid':'synthetic-two-user'}
    monkeypatch.setattr(auth,'settings',SimpleNamespace(auth_mode='auth0',app_env='development',
        auth0_domain='fixture.invalid',api_audience='fixture-api',auth0_algorithms=['RS256'],
        auth0_roles_claim='https://fixture.invalid/roles',auth0_role_namespace='https://fixture.invalid'))
    monkeypatch.setattr(auth,'_jwks',lambda **kw:{'keys':[public]})
    engine=create_engine('sqlite:///'+(tmp_path/'users.sqlite').as_posix(),connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine);sessions=sessionmaker(bind=engine,expire_on_commit=False)
    for module in (session,routes,analytics,board_routes,conversation_service,handoff_service,ingestion_job_service,storage_lifecycle,fusion):
        if hasattr(module,'SessionLocal'):monkeypatch.setattr(module,'SessionLocal',sessions)
    with sessions() as db:
        for subject,uid in [('auth0|fixture-alice','A'),('auth0|fixture-bob','B')]:
            db.add(DocumentRecord(document_uid=uid,owner_sub=subject,filename=uid+'.pdf',stored_path='not-a-real-upload',file_type='pdf',company_name='Synthetic Fixture'))
            db.add(DocumentChunk(chunk_uid=uid+'-1',document_uid=uid,chunk_text=uid+' isolated fixture evidence',source_filename=uid+'.pdf',page_number=1,company_name='Synthetic Fixture'))
        db.commit()
    def token(subject,role='Analyst',expired=False,audience='fixture-api'):
        return jwt.encode({'sub':subject,'iss':'https://fixture.invalid/','aud':audience,
            'exp':int(time.time())+(-30 if expired else 300),'https://fixture.invalid/roles':[role]},
            private_pem,algorithm='RS256',headers={'kid':'synthetic-two-user'})
    app=FastAPI();app.add_middleware(DatabaseScopeMiddleware)
    app.include_router(routes.router);app.include_router(board_routes.router);app.include_router(analytics.router);app.include_router(capstone_api.router)
    @app.get('/fixture-scope')
    def scope(user=__import__('fastapi').Depends(auth.get_current_user)):
        return {'principal_matches_authenticated_user':PRINCIPAL.get()==user.sub,'maintenance':SYSTEM.get()}
    with TestClient(app) as client:
        yield SimpleNamespace(client=client,token=token,sessions=sessions)
    engine.dispose()


@pytest.mark.parametrize('role',['Analyst','Reviewer','Admin'])
def test_signed_roles_cannot_read_delete_or_analyze_another_users_document(signed_workspace,role):
    w=signed_workspace;headers={'Authorization':'Bearer '+w.token('auth0|fixture-alice',role)}
    assert {r['document_id'] for r in w.client.get('/api/documents',headers=headers).json()}=={'A'}
    for method,path,body in [('GET','/api/documents/B/file',None),('DELETE','/api/documents/B',None),
            ('POST','/api/query',{'message':'Show revenue','document_id':'B'}),
            ('POST','/api/analytics/statements',{'document_ids':['B']})]:
        assert w.client.request(method,path,headers=headers,**({'json':body} if body else {})).status_code==404


@pytest.mark.parametrize('kwargs',[{'expired':True},{'audience':'wrong-api'}])
def test_expired_or_wrong_audience_signed_tokens_fail_before_identity_creation(signed_workspace,kwargs):
    w=signed_workspace
    assert w.client.get('/api/documents',headers={'Authorization':'Bearer '+w.token('auth0|rejected',**kwargs)}).status_code==401
    from app.db.identities import WorkspaceIdentity
    with w.sessions() as db:
        assert db.scalar(select(WorkspaceIdentity).where(WorkspaceIdentity.auth_subject=='auth0|rejected')) is None


def test_two_signed_users_and_anonymous_requests_remain_isolated_under_concurrency(signed_workspace):
    w=signed_workspace
    def request(index):
        subject='auth0|fixture-alice' if index%2==0 else 'auth0|fixture-bob'
        headers={'Authorization':'Bearer '+w.token(subject)}
        response=w.client.get('/api/documents',headers=headers)
        assert response.status_code==200
        assert {r['document_id'] for r in response.json()}==({'A'} if index%2==0 else {'B'})
        assert w.client.get('/fixture-scope',headers=headers).json()=={'principal_matches_authenticated_user':True,'maintenance':False}
        assert w.client.get('/api/documents').status_code==401
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(request,range(16)))
    from app.db.identities import WorkspaceIdentity
    with w.sessions() as db:
        rows=list(db.scalars(select(WorkspaceIdentity)))
        assert len(rows)==2 and len({r.id for r in rows})==2


def test_authentication_timing_is_separate_and_contains_no_token_or_subject(signed_workspace):
    import asyncio,json
    from fastapi.security import HTTPAuthorizationCredentials
    from app.services import auth_service as auth
    from app.services.performance import CURRENT,Measurements
    timing=Measurements();context=CURRENT.set(timing)
    try:
        user=asyncio.run(auth.get_current_user(HTTPAuthorizationCredentials(scheme='Bearer',credentials=signed_workspace.token('auth0|fixture-alice'))))
        snapshot=timing.snapshot()
        assert user.sub=='auth0|fixture-alice'
        assert snapshot['stages']['authentication']['calls']==1
        assert snapshot['stages']['auth0_jwt_validation']['calls']==1
        assert 'fixture-alice' not in json.dumps(snapshot) and 'Bearer' not in json.dumps(snapshot)
    finally:CURRENT.reset(context)
