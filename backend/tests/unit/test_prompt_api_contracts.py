"""Independent schema, provenance, context isolation and API error boundaries."""
import asyncio
import hashlib
import json
from types import SimpleNamespace
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
from app.services import langfuse_service as telemetry
from app.services.prompt_contracts import RouterOutput,TRUST_GUARD,catalog
from app.services.prompts import answer_prompt
from app.services.llm_service import llm_service
from app.services.router_service import QueryRouter
from app.api.errors import install_error_handlers,ERROR_RESPONSES


@pytest.fixture(autouse=True)
def no_remote_prompts(monkeypatch):monkeypatch.setattr(telemetry,'get_client',lambda:None)


def test_prompt_catalog_keeps_existing_role_identity_without_raw_prompts():
    result=catalog()
    assert len(result['services'])==17 and len(result['board'])==8
    assert len({r['id'] for r in result['services']+result['board']})==25
    assert all(r['version'] and r['sha256'] and r['owner'] for r in result['services']+result['board'])
    assert not result['raw_prompts_in_response']


@pytest.mark.parametrize('word',['synthetic','PDF','public','test','document','summary'])
def test_generic_document_words_never_name_an_unrelated_issuer(monkeypatch,word):
    from app.services import orchestrator_service as module
    records=[SimpleNamespace(document_uid='N',company_name='Northstar Motors',filename='Northstar_Synthetic_Financial_Report_2025.pdf'),
             SimpleNamespace(document_uid='A',company_name='Alpine Group',filename='Alpine_Synthetic_Financial_Report_2025.pdf')]
    monkeypatch.setattr(module,'_latest_document_records',lambda *a,**kw:records)
    question=f'What risks does the selected Northstar {word} report disclose?'
    named=module._resolve_document_scope(question,None,None,'AUTO','fixture-owner')
    assert named==['N']
    assert module._source_scope_limitation(question,['N'],named,'CURRENT') is None
    assert module._source_scope_limitation(question,['A'],named,'CURRENT')


@pytest.mark.parametrize('references',['[S1] [S2]','[S1; S2]','[REPORTED: S1; S2]'])
def test_citation_formatting_keeps_known_source_identity(references):
    from app.services.guardrails import financial_guardrails
    result=financial_guardrails.citation_check('Source-backed claim '+references,[{'citation_id':'S1','source_type':'DOCUMENT'},{'citation_id':'S2','source_type':'DOCUMENT'}])
    assert result['verified'] and set(result['used'])=={'S1','S2'}


def test_grouped_unknown_source_and_uncited_answer_still_fail():
    from app.services.guardrails import financial_guardrails
    sources=[{'citation_id':'S1','source_type':'DOCUMENT'}]
    assert not financial_guardrails.citation_check('Claim [REPORTED: S1; S99]',sources)['verified']
    assert not financial_guardrails.citation_check('Uncited claim',sources)['verified']


def test_local_prompt_guard_and_provenance_survive_managed_outage(monkeypatch,caplog):
    def unavailable(*a,**kw):raise RuntimeError('fixture-secret-must-not-be-logged')
    monkeypatch.setattr(telemetry,'get_client',lambda:SimpleNamespace(get_prompt=unavailable))
    token=llm_service.begin_usage_tracking()
    try:
        text=answer_prompt();audit=llm_service.usage_snapshot()['prompts'][0]
        assert text.endswith(TRUST_GUARD) and audit['source']=='local_fallback'
        assert audit['sha256']==hashlib.sha256(text.encode()).hexdigest()
        assert audit['managed_version'] is None
        assert 'fixture-secret-must-not-be-logged' not in caplog.text
    finally:llm_service.end_usage_tracking(token)


def test_managed_version_and_local_contract_are_distinct(monkeypatch):
    monkeypatch.setattr(telemetry,'get_client',lambda:SimpleNamespace(get_prompt=lambda *a,**kw:SimpleNamespace(prompt='Controlled managed instructions',version=7,is_fallback=False)))
    token=llm_service.begin_usage_tracking()
    try:
        text=answer_prompt();audit=llm_service.usage_snapshot()['prompts'][0]
        assert audit['managed_version']==7 and audit['version']=='2.0.0'
        assert audit['source']=='langfuse_production' and text.endswith(TRUST_GUARD)
    finally:llm_service.end_usage_tracking(token)


def test_prompt_records_are_request_isolated_and_follow_to_thread():
    async def run():
        a=llm_service.begin_usage_tracking()
        try:
            await asyncio.to_thread(answer_prompt)
            assert len(llm_service.usage_snapshot()['prompts'])==1
            b=llm_service.begin_usage_tracking()
            try:assert llm_service.usage_snapshot()['prompts']==[]
            finally:llm_service.end_usage_tracking(b)
            assert len(llm_service.usage_snapshot()['prompts'])==1
        finally:llm_service.end_usage_tracking(a)
    asyncio.run(run())


@pytest.mark.parametrize('patch',[{'route':'DELETE'},{'confidence':float('nan')},{'confidence':1.1},
    {'confidence':'0.9'},{'years':[True]},{'sql':'DROP TABLE documents'},{'reason':''}])
def test_router_rejects_invalid_model_contract_without_executing_tools(monkeypatch,patch):
    output={'route':'SQL','confidence':.9,'metric':None,'years':None,'reason':'Controlled classification',**patch}
    seen=[]
    monkeypatch.setattr(llm_service,'json',lambda system,user:seen.append(json.loads(user)) or output)
    result=QueryRouter().route('Consider issuer prospects')
    assert len(seen)==1 and seen[0]['user_question']=='Consider issuer prospects'
    assert result.route=='RAG' and result.confidence==.70


def test_router_validates_and_retains_financial_period(monkeypatch):
    monkeypatch.setattr(llm_service,'json',lambda *a:{'route':'HYBRID','confidence':.91,'metric':None,'years':[2025],'reason':'Needs metrics and narrative'})
    r=QueryRouter().route('Consider issuer prospects')
    assert r.route=='HYBRID' and r.years==[2025]


def test_json_service_rejects_non_object_output(monkeypatch):
    monkeypatch.setattr(llm_service,'complete',lambda *a,**kw:'[]')
    with pytest.raises(ValueError,match='JSON object'):llm_service.json('Controlled JSON contract','Synthetic evidence')


def test_generation_trace_has_parent_model_usage_without_private_text(monkeypatch):
    captured=[]
    generation=SimpleNamespace(update=lambda **kw:captured.append(kw),end=lambda:captured.append({'ended':True}))
    monkeypatch.setattr(telemetry,'get_client',lambda:SimpleNamespace(start_observation=lambda **kw:captured.append(kw) or generation))
    response=SimpleNamespace(model='gpt-5.4-mini',usage=SimpleNamespace(prompt_tokens=20,completion_tokens=10,total_tokens=30),
        choices=[SimpleNamespace(message=SimpleNamespace(content='fixture-private-output'))])
    monkeypatch.setattr(llm_service,'client',SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw:response))))
    token=llm_service.begin_usage_tracking(trace_id='a'*32,parent_span_id='b'*16)
    try:
        result=llm_service.complete('Controlled system','fixture-private-input')
        assert result=='fixture-private-output'
        assert captured[0]['as_type']=='generation' and captured[0]['trace_context']['trace_id']=='a'*32
        assert captured[1]['usage_details']=={'input':20,'output':10}
        assert 'fixture-private-input' not in json.dumps(captured) and 'fixture-private-output' not in json.dumps(captured)
    finally:llm_service.end_usage_tracking(token)


def error_app():
    app=FastAPI(responses=ERROR_RESPONSES);install_error_handlers(app)
    class Body(BaseModel):amount:int
    @app.post('/validate')
    def validate(body:Body):return body
    @app.get('/expected')
    def expected():raise HTTPException(503,'fixture-private-password')
    @app.get('/unexpected')
    def unexpected():raise RuntimeError('fixture-private-password')
    @app.get('/not-found')
    def missing():raise HTTPException(404,'Resource not found')
    return app


@pytest.mark.parametrize('path,status',[('/expected',503),('/unexpected',500),('/not-found',404)])
def test_api_errors_keep_status_and_detail_without_raw_exception(path,status,caplog):
    with TestClient(error_app(),raise_server_exceptions=False) as client:
        response=client.get(path)
    assert response.status_code==status
    assert response.json()['error']['request_id']==response.headers['X-Request-ID']
    assert 'fixture-private-password' not in response.text+caplog.text
    if status==404:assert response.json()['detail']=='Resource not found'


def test_invalid_api_request_omits_echoed_body_and_validation_input():
    with TestClient(error_app()) as client:r=client.post('/validate',json={'amount':'fixture-private-password'})
    assert r.status_code==422 and r.json()['error']['code']=='validation_error'
    assert 'input' not in r.json()['detail'][0] and 'fixture-private-password' not in r.text


def test_security_middleware_consumes_private_exception_before_server_logging(caplog):
    from app.main import SecurityHeadersMiddleware
    app=error_app();app.add_middleware(SecurityHeadersMiddleware)
    with TestClient(app) as client:r=client.get('/unexpected')
    assert r.status_code==500 and r.headers['X-Frame-Options']=='DENY'
    assert 'fixture-private-password' not in r.text+caplog.text


@pytest.mark.parametrize('role,status',[('Analyst',403),('Admin',200)])
def test_prompt_catalog_requires_admin_role(role,status):
    from app.api.operations import router
    from app.services.auth_service import CurrentUser,get_current_user
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[get_current_user]=lambda:CurrentUser(sub='test-owner',username='QA',email=None,role=role,roles=(role,))
    with TestClient(app) as client:r=client.get('/api/ops/prompt-catalog')
    assert r.status_code==status
    if status==200:assert not r.json()['raw_prompts_in_response']
