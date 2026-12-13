"""Ask FinDoc latency: draft streaming, reasoning effort, judge off the response path.

Offline only: fake Azure clients and retrievers; no paid model/provider calls.
"""
import asyncio
import threading
from types import SimpleNamespace as NS

import pytest

from app.services.answer_draft import DraftRelay, redact_pii


class Clock:
    def __init__(self):self.now=0.0
    def __call__(self):return self.now


def _stream_text(relay, text, clock, step=1.0):
    for i in range(1, len(text) + 1):
        clock.now += step
        relay(text[:i])


# --- DraftRelay -------------------------------------------------------------

def test_draft_holds_back_unfinished_tail_and_ends_on_word_boundary():
    events=[];clock=Clock()
    relay=DraftRelay(events.append,holdback=10,min_interval=0,clock=clock)
    text='Revenue rose to EUR 180mn in FY2025 driven by pricing [S1].'
    _stream_text(relay,text,clock)
    visible=relay.visible
    assert visible and text.startswith(visible) and visible.endswith(' ')
    assert len(text)-len(visible)>=10, 'the trailing window is never streamed'
    assert ''.join(e.get('delta','') for e in events)==visible


def test_draft_never_shows_a_partially_generated_email_or_phone():
    events=[];clock=Clock()
    relay=DraftRelay(events.append,min_interval=0,clock=clock)
    text=('Contact the investor desk at jane.doe@northstar-example.com or +44 20 7946 0958 '
          'for the restated FY2024 segment table, which the report discusses at length on page 12.')
    _stream_text(relay,text,clock)
    shown=''.join(e.get('delta','') if not e.get('reset') else '' for e in events)
    for leaked in ('jane.doe','northstar-example','7946 0958','7946'):
        assert all(leaked not in (e.get('delta') or e.get('text') or '') for e in events), leaked
    assert '[REDACTED_EMAIL]' in relay.visible and '[REDACTED_PHONE]' in relay.visible
    assert shown or relay.visible


def test_draft_is_throttled():
    events=[];clock=Clock()
    relay=DraftRelay(events.append,holdback=0,min_interval=0.12,clock=clock)
    text='word '*400
    _stream_text(relay,text,clock,step=0.001)   # 2,000 chunks in 2 seconds
    assert 0<len(events)<=int(2.0/0.12)+2


def test_draft_resets_when_generation_restarts():
    events=[];clock=Clock()
    relay=DraftRelay(events.append,holdback=0,min_interval=0,clock=clock)
    _stream_text(relay,'First attempt text that failed ',clock)
    before=len(events)
    _stream_text(relay,'Second ',clock)        # tenacity retry restarts accumulation
    assert any(e.get('reset') for e in events[before:]) and relay.visible=='Second '
    assert 'First' not in relay.visible


def test_draft_relay_is_thread_safe():
    events=[];lock=threading.Lock()
    def sink(e):
        with lock:events.append(e)
    relay=DraftRelay(sink,holdback=0,min_interval=0)
    text='alpha beta gamma delta '*50
    threads=[threading.Thread(target=lambda:[relay(text[:i]) for i in range(1,len(text)+1)]) for _ in range(4)]
    for t in threads:t.start()
    for t in threads:t.join()
    assert relay.visible==text


def test_final_sanitizer_uses_the_same_patterns_as_drafts():
    from app.services.guardrails import financial_guardrails
    text='Email ir@issuer-example.com, call +91 22 6633 1234. Margin was 12.345678%.'
    final,_=financial_guardrails.sanitize_output(text)
    assert redact_pii(text) in final or final==redact_pii(text)
    assert '12.345678%' in final, 'financial decimals are never treated as phone numbers'


# --- LLM service --------------------------------------------------------------

class FakeStream:
    def __init__(self,pieces):self.pieces=pieces
    def __enter__(self):
        chunks=[NS(choices=[NS(delta=NS(content=p))],usage=None,model='gpt-5.4-mini') for p in self.pieces]
        chunks.append(NS(choices=[],usage=NS(prompt_tokens=7,completion_tokens=3,total_tokens=10),model='gpt-5.4-mini'))
        return iter(chunks)
    def __exit__(self,*a):pass


def _client(record,pieces=('Revenue ','rose.'),reject_reasoning=False):
    def create(**kw):
        record.append(kw)
        if reject_reasoning and 'reasoning_effort' in kw:
            raise RuntimeError("Unrecognized request argument supplied: reasoning_effort")
        if kw.get('stream'):return FakeStream(pieces)
        return NS(model='gpt-5.4-mini',usage=NS(prompt_tokens=7,completion_tokens=3,total_tokens=10),
                  choices=[NS(message=NS(content=''.join(pieces)))])
    return NS(chat=NS(completions=NS(create=create)))


@pytest.fixture
def llm(monkeypatch):
    from app.services import langfuse_service as telemetry
    from app.services.llm_service import llm_service
    from app.core.settings import settings
    monkeypatch.setattr(telemetry,'get_client',lambda:None)
    monkeypatch.setattr(settings,'azure_openai_llm_deployment','gpt-5.4-mini')
    monkeypatch.setattr(settings,'performance_streaming_measurement',False)
    return llm_service


def test_complete_streams_accumulated_text_with_requested_effort(llm,monkeypatch):
    from app.services.llm_service import LLMService
    monkeypatch.setattr(LLMService,'_rejected_efforts',set())
    calls=[];seen=[]
    monkeypatch.setattr(llm,'client',_client(calls))
    token=llm.begin_usage_tracking()
    try:
        result=llm.complete('System','User',0.1,on_text=seen.append,reasoning_effort='low')
        usage=llm.usage_snapshot()
    finally:llm.end_usage_tracking(token)
    assert result=='Revenue rose.' and seen==['Revenue ','Revenue rose.']
    assert calls[0]['stream'] is True and calls[0]['reasoning_effort']=='low'
    assert usage['total_tokens']==10, 'streamed calls keep token accounting'
    assert usage['model_invocations'][0]['reasoning_effort']=='low' and usage['model_invocations'][0]['streamed']


def test_existing_callers_are_unchanged(llm,monkeypatch):
    calls=[]
    monkeypatch.setattr(llm,'client',_client(calls))
    assert llm.complete('System','User')=='Revenue rose.'
    assert 'reasoning_effort' not in calls[0] and not calls[0].get('stream')


def test_rejected_reasoning_effort_retries_once_then_stops_sending_it(llm,monkeypatch):
    from app.services.llm_service import LLMService
    monkeypatch.setattr(LLMService,'_rejected_efforts',set())
    calls=[]
    monkeypatch.setattr(llm,'client',_client(calls,reject_reasoning=True))
    assert llm.complete('System','User',reasoning_effort='low')=='Revenue rose.'
    assert 'reasoning_effort' in calls[0] and 'reasoning_effort' not in calls[1]
    assert llm.complete('System','User',reasoning_effort='low')=='Revenue rose.'
    assert len(calls)==3 and 'reasoning_effort' not in calls[2], 'no failed call on later answers'


def test_rejected_minimal_effort_steps_down_to_low(llm,monkeypatch):
    from app.services.llm_service import LLMService
    monkeypatch.setattr(LLMService,'_rejected_efforts',set())
    calls=[]
    base=_client(calls)
    def create(**kw):
        if kw.get('reasoning_effort')=='minimal':
            calls.append(kw);raise RuntimeError("Unsupported value: 'minimal' for reasoning_effort")
        return base.chat.completions.create(**kw)
    monkeypatch.setattr(llm,'client',NS(chat=NS(completions=NS(create=create))))
    assert llm.complete('System','User',reasoning_effort='minimal')=='Revenue rose.'
    assert [c.get('reasoning_effort') for c in calls]==['minimal','low']
    llm.complete('System','User',reasoning_effort='minimal')
    assert calls[-1]['reasoning_effort']=='low', 'minimal is not retried after rejection'


def test_unrelated_model_errors_still_raise(llm,monkeypatch):
    def create(**kw):raise RuntimeError('fixture transport outage')
    monkeypatch.setattr(llm,'client',NS(chat=NS(completions=NS(create=create))))
    with pytest.raises(RuntimeError,match='transport outage'):llm.complete('System','User',reasoning_effort='low')


def test_failing_draft_callback_never_breaks_the_answer(llm,monkeypatch):
    calls=[]
    monkeypatch.setattr(llm,'client',_client(calls))
    def broken(_):raise ValueError('ui gone')
    assert llm.complete('System','User',on_text=broken)=='Revenue rose.'


# --- RAG evidence / judge --------------------------------------------------------

def test_rag_evidence_makes_no_model_call(monkeypatch):
    from app.services.rag_service import RAGService
    from app.services.llm_service import llm_service
    chunk=NS(source_filename='Northstar_2025.pdf',page_number=12,text='Revenue EUR 180mn',chunk_uid='c1',document_id='N')
    service=RAGService.__new__(RAGService)
    monkeypatch.setattr(service,'retrieve',lambda *a,**kw:[chunk],raising=False)
    monkeypatch.setattr(llm_service,'complete',lambda *a,**kw:pytest.fail('evidence() must not call the model'))
    found=service.evidence('FY2025 revenue',document_id='N',owner_sub='owner')
    assert found['citations'][0]['citation_id']=='S1' and found['citations'][0]['page_number']==12


def test_rag_answer_streams_with_chat_effort(monkeypatch):
    from app.services.rag_service import RAGService
    from app.services.llm_service import llm_service
    from app.core.settings import settings
    chunk=NS(source_filename='Northstar_2025.pdf',page_number=12,text='Revenue EUR 180mn',chunk_uid='c1',document_id='N')
    service=RAGService.__new__(RAGService)
    monkeypatch.setattr(service,'retrieve',lambda *a,**kw:[chunk],raising=False)
    monkeypatch.setattr(settings,'chat_reasoning_effort','low')
    seen={}
    def complete(system,user,temperature=0.1,**kw):seen.update(kw);return 'EUR 180mn [S1]'
    monkeypatch.setattr(llm_service,'complete',complete)
    sink=lambda text:None
    result=service.answer('FY2025 revenue',document_id='N',owner_sub='owner',on_text=sink)
    assert result['answer']=='EUR 180mn [S1]' and seen=={'on_text':sink,'reasoning_effort':'low'}


def test_background_judge_does_not_block_and_swallows_failures(monkeypatch):
    from app.services import orchestrator_service as module
    started=threading.Event();release=threading.Event()
    def slow_judge(*a):
        started.set();release.wait(2);raise RuntimeError('judge outage')
    monkeypatch.setattr(module,'evaluate_answer',slow_judge)
    async def scenario():
        module._spawn_background(module._background_judge('t'*32,'q','ctx','answer',{'verified':True},True))
        assert len(module._BACKGROUND_TASKS)==1   # returned immediately; judge still running
        await asyncio.to_thread(started.wait,2)
        release.set()
        await asyncio.gather(*list(module._BACKGROUND_TASKS))
        assert not module._BACKGROUND_TASKS
    asyncio.run(scenario())


def test_latency_defaults():
    from app.core.settings import Settings
    fields=Settings.model_fields
    assert fields['chat_reasoning_effort'].default=='low'
    assert fields['live_judge_mode'].default=='off'  # owner: no automatic paid judge campaigns
    assert fields['chat_draft_streaming'].default is True
    assert fields['retrieval_llm_rerank'].default is False
