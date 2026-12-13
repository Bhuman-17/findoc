"""Actual serialized GPT-5 client payloads against local mock transports; no paid calls."""
import asyncio,json
from types import SimpleNamespace
import httpx,pytest
from app.core import model_provider as provider
from app.core.settings import settings
from test_model_provider import direct


def test_router_composer_critic_and_nl2sql_payloads_omit_rejected_parameters(direct,monkeypatch):
    payloads=[]
    def respond(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200,json={'id':'fixture','object':'chat.completion','created':1,'model':'gpt-5.4-mini',
            'choices':[{'index':0,'message':{'role':'assistant','content':'Fixture answer'},'finish_reason':'stop'}],
            'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}},request=request)
    def transport(asynchronous=False):
        cls=httpx.AsyncClient if asynchronous else httpx.Client
        return {'http_client':cls(transport=httpx.MockTransport(respond))}
    monkeypatch.setattr(provider,'_offline_transport',transport)
    from app.chat.router import answer_directly
    provider.langchain_chat().bind_tools([answer_directly],**provider.tool_call_options()).invoke('Fixture finance concept')
    from app.services.llm_service import LLMService
    service=LLMService()
    for phase in ('planner','composer','critic'):assert service.complete('Fixture',phase)=='Fixture answer'
    nl=provider.llama_chat()._get_model_kwargs(max_tokens=1,temperature=0,top_p=.5)
    payloads.append(nl)
    assert len(payloads)==5 and 'tools' in payloads[0]
    # gpt-5.4-mini rejects function tools with any effort but "none" on Chat Completions (HTTP 400, 13 Dec 2026).
    assert payloads[0]['reasoning_effort']=='none'
    for body in payloads:
        assert body['model']=='gpt-5.4-mini' and body['reasoning_effort']==('none' if 'tools' in body else 'low')
        assert body['max_completion_tokens']>=256
        assert not {'max_tokens','temperature','top_p'}.intersection(body)
    service.client.close()


def test_board_payload_uses_same_normalizer(direct,monkeypatch):
    from app.investment import agents
    captured=[]
    async def create(**kwargs):captured.append(kwargs);return SimpleNamespace(usage=None)
    class FakeClient:
        async def __aenter__(self):return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        async def __aexit__(self,*args):return False
    monkeypatch.setattr(agents,'sdk_client',lambda **kwargs:FakeClient())
    asyncio.run(agents._async_completion(kwargs={'max_tokens':1,'temperature':0,'top_p':.2},messages=[],timeout=1))
    assert captured[0]['max_completion_tokens']>=256
    assert not {'max_tokens','temperature','top_p'}.intersection(captured[0])


def test_invalid_provider_parameters_never_silently_fall_back(direct,monkeypatch):
    from openai import BadRequestError
    from app.chat import router,models
    from app.services.provider_health import ProviderUnavailable
    class Model:
        def bind_tools(self,tools,**options):return self
        def invoke(self,*args,**kwargs):
            raise BadRequestError('fixture invalid request',response=httpx.Response(400,request=httpx.Request('POST','https://fixture.invalid')),body={})
    monkeypatch.setattr(models,'_FACTORY',lambda effort:Model())
    with pytest.raises(ProviderUnavailable) as error:router.decide('Explain financial diversification',document_labels=[])
    assert error.value.status==400 and error.value.kind=='invalid_request'


def test_warmup_never_generates_and_touches_transport_at_most_once_in_five_minutes(direct,monkeypatch):
    from app.chat import warmup,graph
    from app.services.llm_service import llm_service
    monkeypatch.setattr(graph,'front_door_graph',lambda:None);monkeypatch.setattr(graph,'research_graph',lambda:None)
    monkeypatch.setattr(warmup,'_CONNECT_LAST',None)
    clock=[0.0];monkeypatch.setattr(warmup.time,'monotonic',lambda:clock[0])
    calls=[];monkeypatch.setattr(llm_service,'client',SimpleNamespace(_client=SimpleNamespace(get=lambda *a,**k:calls.append(a))))
    warmup._warm_connections();warmup._warm_connections();assert len(calls)==1
    clock[0]=299;warmup._warm_connections();assert len(calls)==1
    clock[0]=300;warmup._warm_connections();assert len(calls)==2
    assert all('/chat/completions' not in call[0] for call in calls)


def test_async_embedding_transports_also_block_remote_calls(direct,monkeypatch):
    from openai import AuthenticationError
    async def forbidden(self,request):raise AssertionError('No external HTTP allowed')
    monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',forbidden)
    async def scenario():
        embedding=provider.langchain_embeddings()
        with pytest.raises(AuthenticationError):await embedding.aembed_query('fixture')
        await embedding.http_async_client.aclose();embedding.http_client.close()
        llama=provider.llama_embeddings()
        with pytest.raises(AuthenticationError):await llama.aget_text_embedding('fixture')
        await llama._get_aclient().close()
    asyncio.run(scenario())


def test_board_bad_request_is_counted_and_uses_safe_notice(direct,monkeypatch):
    from app.investment import agents
    from app.services.provider_health import ProviderUnavailable,MESSAGE
    from openai import BadRequestError
    def fail(**kwargs):
        raise BadRequestError('fixture private provider body',response=httpx.Response(400,request=httpx.Request('POST','https://fixture.invalid')),body={})
    monkeypatch.setattr(agents,'_completion',fail)
    with pytest.raises(ProviderUnavailable) as result:agents.model_json('Fixture',{},agents.Decision)
    assert str(result.value)==MESSAGE and result.value.reported and result.value.status==400


def test_langchain_error_telemetry_records_class_not_provider_body(monkeypatch):
    from app.chat import models
    from app.services import langfuse_service
    import sys
    seen=[]
    class Handler:
        def on_llm_error(self,error,*args,**kwargs):seen.append(str(error))
    monkeypatch.setattr(langfuse_service,'get_client',lambda:object())
    monkeypatch.setitem(sys.modules,'langfuse.langchain',SimpleNamespace(CallbackHandler=Handler))
    class FixtureProviderError(Exception):pass
    models.callbacks()[0].on_llm_error(FixtureProviderError('fixture-private-provider-body'))
    assert seen==['FixtureProviderError']
