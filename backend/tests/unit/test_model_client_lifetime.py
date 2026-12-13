"""Real SDKs over mocked transports across independently created loops/threads."""
import asyncio,json,threading
import httpx
from app.core import model_provider as provider
from app.core.settings import settings
from test_model_provider import direct


def response(request):
    return httpx.Response(200,json={'id':'fixture','object':'chat.completion','created':1,'model':'gpt-5.4-mini',
        'choices':[{'index':0,'message':{'role':'assistant','content':'Fixture answer'},'finish_reason':'stop'}],
        'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}},request=request)


def in_two_independent_threads(operation):
    loops=[];values=[];errors=[]
    def work():
        async def run():
            loops.append(asyncio.get_running_loop());return await operation()
        try:values.append(asyncio.run(run()))
        except BaseException as error:errors.append(error)
    for label in ('first-fixture-worker','second-fixture-worker'):
        thread=threading.Thread(target=work,name=label);thread.start();thread.join(timeout=5)
        assert not thread.is_alive()
    assert not errors and len(loops)==2 and loops[0] is not loops[1]
    assert all(loop.is_closed() for loop in loops)
    return values


def test_sync_compose_client_survives_two_sequential_loops_and_worker_threads(direct,monkeypatch):
    from app.services.llm_service import LLMService
    clients=[];requests=[]
    def transport(asynchronous=False):
        assert not asynchronous,'Compose must use a sync client in worker threads'
        def handle(request):requests.append(request.method);return response(request)
        client=httpx.Client(transport=httpx.MockTransport(handle));clients.append(client)
        return {'http_client':client}
    monkeypatch.setattr(provider,'_offline_transport',transport)
    monkeypatch.setattr(settings,'performance_streaming_measurement',False)
    service=LLMService()
    assert type(service.client).__name__=='OpenAI'
    async def call():return await asyncio.to_thread(service.complete,'Fixture system','Fixture subject')
    try:assert in_two_independent_threads(call)==['Fixture answer','Fixture answer']
    finally:service.client.close()
    assert requests==['POST','POST'] and len(clients)==1 and clients[0].is_closed


def test_async_board_clients_belong_to_each_loop_and_are_closed(direct,monkeypatch):
    clients=[];called_loops=[]
    def transport(asynchronous=False):
        assert asynchronous
        async def handle(request):called_loops.append(asyncio.get_running_loop());return response(request)
        client=httpx.AsyncClient(transport=httpx.MockTransport(handle));clients.append(client)
        return {'http_client':client}
    monkeypatch.setattr(provider,'_offline_transport',transport)
    from app.investment.agents import _async_completion
    async def call():
        result=await _async_completion(kwargs={},messages=[{'role':'user','content':'Fixture'}],timeout=1)
        return result.choices[0].message.content
    assert in_two_independent_threads(call)==['Fixture answer','Fixture answer']
    assert len(clients)==2 and clients[0] is not clients[1] and all(c.is_closed for c in clients)
    assert called_loops[0] is not called_loops[1]


def test_override_logging_contains_names_never_values(direct,monkeypatch,caplog):
    for name in ('OPENAI_BASE_URL','OPENAI_API_BASE','HTTP_PROXY','HTTPS_PROXY'):
        monkeypatch.setenv(name,'fixture-private-override')
    with caplog.at_level('INFO'):
        client=provider.sdk_client();client.close()
    assert all(name in caplog.text for name in ('OPENAI_BASE_URL','OPENAI_API_BASE','HTTP_PROXY','HTTPS_PROXY'))
    assert 'fixture-private-override' not in caplog.text
    from app.services.provider_health import metrics
    value=metrics()
    assert 'HTTP_PROXY' in value['environment_names_set'] and 'fixture-private-override' not in json.dumps(value)
