"""Free diagnostics are private, bounded, non-generating and content-free."""
from types import SimpleNamespace as N
import json
import pytest
from app.core.settings import settings
from app.services import provider_connectivity as probe
from test_authenticated_two_user_isolation import signed_workspace

@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv('FINDOC_CLOUD_IO_DISABLED','0')
    monkeypatch.setattr(settings,'llm_provider','openai');monkeypatch.setattr(settings,'openai_api_key','fixture-only')
    monkeypatch.setattr(probe,'_LAST',None);monkeypatch.setattr(probe,'_RESULT',None)
    calls=[]
    def listing(**kwargs):calls.append(kwargs);return N(status_code=200,http_response=N(close=lambda:None))
    client=N(default_headers={'Authorization':'Bearer fixture-only'},models=N(with_raw_response=N(list=listing)),close=lambda:None)
    monkeypatch.setattr(probe,'sdk_client',lambda **kwargs:client)
    return calls,client

def test_free_read_is_cached_and_never_exposes_values(setup):
    calls,_=setup;first=probe.check();second=probe.check()
    assert first['state']=='reachable' and second['cached'] and len(calls)==1
    assert first['generation_calls']==0 and 'fixture-only' not in json.dumps(first)

@pytest.mark.parametrize('bad',['Bearer fixture\nvalue','Bearer fixture\tvalue','Bearer fixture ', 'Bearer nonascii-\u200b'])
def test_invalid_headers_are_detected_without_any_remote_call(setup,bad):
    calls,client=setup;client.default_headers['Authorization']=bad
    result=probe.check()
    assert result['state']=='invalid_header' and result['invalid_header_names']==['Authorization']
    assert not calls and bad not in json.dumps(result)

def test_failure_exposes_classes_only_and_is_cached(setup):
    calls,client=setup
    def fail(**kwargs):
        calls.append(kwargs)
        try:raise ConnectionError('fixture-private-key-body')
        except ConnectionError as cause:raise RuntimeError('fixture-private-header') from cause
    client.models.with_raw_response.list=fail
    result=probe.check();probe.check()
    assert result['cause_classes']==['RuntimeError','ConnectionError'] and len(calls)==1
    assert 'fixture-private' not in json.dumps(result)

def test_offline_never_constructs_or_calls_a_client(setup,monkeypatch):
    monkeypatch.setenv('FINDOC_CLOUD_IO_DISABLED','1')
    monkeypatch.setattr(probe,'sdk_client',lambda **kwargs:pytest.fail('No network/client in offline mode'))
    assert probe.check()['state']=='offline_disabled'

def test_admin_only_auth_boundary(signed_workspace,monkeypatch):
    from app.api.admin_v1 import router
    w=signed_workspace;w.client.app.include_router(router)
    calls=[];monkeypatch.setattr(probe,'check',lambda:calls.append(1) or {'generation_calls':0})
    assert w.client.get('/api/admin/provider-connectivity').status_code==401
    for role in ('Analyst','Reviewer'):
        assert w.client.get('/api/admin/provider-connectivity',headers={'Authorization':'Bearer '+w.token('auth0|fixture-alice',role)}).status_code==403
    assert not calls
    assert w.client.get('/api/admin/provider-connectivity',headers={'Authorization':'Bearer '+w.token('auth0|fixture-admin','Admin')}).json()['generation_calls']==0
    assert len(calls)==1


def test_actual_sdk_model_list_raw_response_is_compatible(setup,monkeypatch):
    import httpx
    from openai import OpenAI
    calls=[]
    def respond(request):
        calls.append((request.method,request.url.path))
        return httpx.Response(200,json={'object':'list','data':[]},request=request)
    client=OpenAI(api_key='fixture-only',max_retries=0,http_client=httpx.Client(transport=httpx.MockTransport(respond)))
    monkeypatch.setattr(probe,'sdk_client',lambda **kwargs:client)
    result=probe.check()
    assert result['state']=='reachable' and result['http_status']==200
    assert calls==[('GET','/v1/models')]
