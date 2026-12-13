"""Stabilization regressions: supported tracing, privacy, bounded failures and context."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from app.investment import agents
from app.investment.policy import policy
from app.investment.prompts import PROMPTS, resolve_prompt
from app.investment.observability import diagnostic
from app.investment.schemas import IntentResult, Decision
from app.services import langfuse_service


def test_langfuse_v4_supported_observation_api(monkeypatch):
    span = SimpleNamespace(trace_id='actual-trace', update=Mock(), end=Mock())
    client = SimpleNamespace(start_observation=Mock(return_value=span))
    monkeypatch.setattr(langfuse_service, 'get_client', lambda: client)
    handle = langfuse_service.start_trace('board.run', metadata={'run_id': 'run'})
    assert handle.trace_id == 'actual-trace'
    client.start_observation.assert_called_once_with(name='board.run', as_type='span', input=None, metadata={'run_id': 'run'})
    handle.update(metadata={'status': 'completed'})
    handle.end()
    span.end.assert_called_once()


def test_local_diagnostics_exclude_document_and_credentials(caplog):
    with caplog.at_level('INFO'):
        fields = diagnostic(run_id='run', node='risk', token='private-token', observations='private-document', error_type='TimeoutError')
    assert 'token' not in fields and 'observations' not in fields
    assert 'private-token' not in caplog.text and 'private-document' not in caplog.text


def test_prompt_fallback_and_version(monkeypatch):
    monkeypatch.delenv('FINDOC_BOARD_REMOTE_PROMPTS', raising=False)
    text, metadata = resolve_prompt(PROMPTS['specialist'], {'agent': 'risk'})
    assert text == PROMPTS['specialist']
    assert metadata['prompt_id'] == 'findoc-board-risk' and metadata['prompt_version'] == '1.9.0'


def test_policy_bounds_retries_and_timeout(monkeypatch):
    monkeypatch.setenv('FINDOC_BOARD_MODEL_TIMEOUT', '999')
    monkeypatch.setenv('FINDOC_BOARD_TRANSPORT_RETRIES', '999')
    assert policy().model_timeout == 180 and policy().transport_retries == 1


def test_followup_keeps_horizon_and_changes_risk_preference(monkeypatch):
    monkeypatch.setattr(agents, 'model_json', lambda *args: IntentResult(investment=True, confidence=.95, use_previous=True, risk_preference='conservative'))
    previous = {'document_ids': ['A', 'B'], 'holdings': [], 'horizon': 'five years', 'risk_preference': 'balanced'}
    result = agents.classify('Make this portfolio more conservative.', [{'document_id':'A'}, {'document_id':'B'}], previous)
    assert result.document_ids == ['A', 'B'] and result.horizon == 'five years' and result.risk_preference == 'conservative'


def test_model_transport_retry_is_bounded_and_metadata_only(monkeypatch, caplog):
    calls = []
    monkeypatch.setenv('FINDOC_BOARD_RETRY_BACKOFF', '0')
    def fail(**kwargs):
        calls.append(kwargs['timeout'])
        raise TimeoutError('sensitive request body must not enter diagnostics')
    monkeypatch.setattr(agents, '_completion', fail)
    from app.services.provider_health import ProviderUnavailable
    with caplog.at_level('INFO'), pytest.raises(ProviderUnavailable) as result:
        agents.model_json('Return JSON', {}, Decision)
    assert result.value.kind=='timeout' and result.value.reported
    assert len(calls) == 2 and all(t <= 60 for t in calls)
    assert 'sensitive request body' not in caplog.text


def test_status_stream_authorizes_before_sending_and_stops_at_terminal(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.investment import routes
    from app.services.auth_service import CurrentUser, get_current_user
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(sub='alice', username='QA Analyst', email='qa@example.invalid', role='analyst', roles=(), permissions=())
    def detail(owner, run_id, read_all=False):
        if run_id == 'foreign':
            raise PermissionError('foreign evidence')
        return {'status':'limited', 'state':{'current':'portfolio'}, 'checkpoint_count':20, 'events':[]}
    monkeypatch.setattr(routes.service, 'detail', detail)
    with TestClient(app) as client:
        denied = client.get('/api/board/runs/foreign/events')
        assert denied.status_code == 404 and 'foreign evidence' not in denied.text
        result = client.get('/api/board/runs/owned/events')
        assert result.status_code == 200 and 'text/event-stream' in result.headers['content-type']
        assert 'event: status' in result.text and 'event: done' in result.text


def test_react_contract_excludes_completed_tools_and_explicitly_finishes(monkeypatch):
    seen = []
    def decide(instruction, data, schema):
        seen.append(data)
        if data['required_next_action'] == 'tool':
            return Decision(action='tool', tool=data['allowed_tools'][0], reason='Retrieve remaining evidence')
        return Decision(action='finish', finding='Available report outlook is retained; external evidence remains unavailable.')
    monkeypatch.setattr(agents, 'model_json', decide)
    monkeypatch.setattr(agents, 'event', lambda *args, **kwargs: None)
    class Tools:
        def execute(self, agent, name, state):
            return {'available':False,'reason':'Not enabled'} if name=='market_context' else {'available':True,'records':[]}
    state = {'request':{'objective':'Review outlook'},'tasks':{'market':{}},'issues':[]}
    result = agents.specialist('owner','run','market',state,Tools())
    assert len(seen)==2 and seen[-1]['allowed_tools']==[] and seen[-1]['required_next_action']=='finish'
    assert seen[0]['allowed_tools'] == ['market_context','report_outlook']
    assert set(result['observations'])=={'market_context','report_outlook'}


def test_synthesis_context_deduplicates_upstream_ledger_without_dropping_risk():
    base = {'fundamental': {'summary':'Governed facts', 'validated':True,
                           'observations':{'report_metrics':{'available':True,'records':[{'value':200,'evidence':[{'page':2}]}]}}}}
    risk = {'summary':'Demand risk', 'validated':True, 'observations':{
        'validated_findings':{'findings':base}, 'report_risks':{'available':True,'records':[{'title':'Demand'}]}}}
    actual = agents.compact_findings({**base, 'risk':risk})
    assert actual['risk']['summary']=='Demand risk'
    assert actual['risk']['observations']['report_risks']['records'][0]['title']=='Demand'
    assert 'validated_findings' not in actual['risk']['observations']
    assert actual['fundamental']['observations']['report_metrics']['records'][0]['value']==200


@pytest.mark.parametrize('mode',['timeout_then_recover','pause_in_flight'])
def test_actual_azure_sdk_loopback_transport_timeout_retry_and_pause(monkeypatch,mode):
    # Real HTTP + actual SDK, dummy credentials only. This is not a natural Azure outage.
    import json,threading,time
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from app.core.settings import settings
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            self.rfile.read(int(self.headers.get('Content-Length','0')));calls.append(time.monotonic())
            if mode=='pause_in_flight' or len(calls)==1:time.sleep(1.5)
            body=json.dumps({'id':'controlled-http','object':'chat.completion','created':1,'model':'controlled',
                'choices':[{'index':0,'message':{'role':'assistant','content':json.dumps({'action':'finish','finding':'Controlled local response'})},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}).encode()
            try:self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    monkeypatch.setattr(settings,'azure_openai_endpoint',f'http://127.0.0.1:{server.server_port}')
    monkeypatch.setattr(settings,'azure_openai_api_key','dummy-loopback-key')
    monkeypatch.setattr(settings,'azure_openai_llm_deployment','controlled')
    monkeypatch.setattr(agents.llm_service,'client',object())
    monkeypatch.setattr(agents.llm_service,'_record_usage',lambda *a:None)
    monkeypatch.setenv('FINDOC_BOARD_MODEL_TIMEOUT','1');monkeypatch.setenv('FINDOC_BOARD_RETRY_BACKOFF','0')
    pause=agents.MODEL_PAUSE_CHECK.set((lambda:True) if mode=='pause_in_flight' else None)
    started=time.monotonic()
    try:
        if mode=='pause_in_flight':
            with pytest.raises(agents.BoardPauseRequested):agents.model_json('Return JSON',{},Decision)
            assert len(calls)==1 and time.monotonic()-calls[0]<1.4
        else:
            result=agents.model_json('Return JSON',{},Decision)
            assert result.action=='finish' and len(calls)==2 and calls[1]-calls[0]<2.5
    finally:
        agents.MODEL_PAUSE_CHECK.reset(pause);server.shutdown();server.server_close();thread.join(timeout=2)
