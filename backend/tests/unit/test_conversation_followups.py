import asyncio
from collections import Counter
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db.base import Base
from app.db.models import Conversation,Message,DocumentRecord,QueryAudit,UserMemory
from app.db.scope import database_scope


@pytest.fixture
def chat_db(monkeypatch):
    from app.services import conversation_service as cs,orchestrator_service as orch,user_memory,provider_health
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine,tables=[m.__table__ for m in (Conversation,Message,DocumentRecord,QueryAudit,UserMemory)])
    sessions=sessionmaker(bind=engine,expire_on_commit=False)
    for module in (cs,orch,user_memory):monkeypatch.setattr(module,'SessionLocal',sessions)
    monkeypatch.setattr(provider_health,'_COUNTS',Counter());monkeypatch.setattr(provider_health,'_LAST',None)
    def forbidden(*args,**kwargs):raise AssertionError('No paid model/provider calls in offline tests')
    monkeypatch.setattr(orch.llm_service,'complete',forbidden);monkeypatch.setattr(orch.llm_service,'json',forbidden)
    yield cs.conversation_service,sessions
    engine.dispose()


def ask(text,cid=None,owner='fixture-alice'):
    from app.services.orchestrator_service import FinDocOrchestrator
    with database_scope(owner):
        return asyncio.run(FinDocOrchestrator().analyze(message=text,user_sub=owner,conversation_id=cid,
            company_name=None,fiscal_year=None,scope_mode='AUTO',route_override='AUTO'))


def test_concept_elaborate_example_reload_and_greeting_keep_topic(chat_db,monkeypatch):
    from app.services import chat_agent
    seen=[]
    def compose(query,**kwargs):
        seen.append(query)
        return 'A longer explanation of the same financial concept, with an illustrative example. '*6
    monkeypatch.setattr(chat_agent,'compose_conversation',compose)
    first=ask('What is SIP?');cid=first.conversation_id
    second=ask('Please elaborate',cid)
    assert second.ok and second.route=='CHAT' and second.audit['conversation_context']['subject']=='What is SIP?'
    assert len(second.answer)>len(first.answer)
    ask('Hi',cid)
    third=ask('Give an example',cid)  # fresh orchestrator/request simulates a page reload
    assert third.audit['conversation_context']['subject']=='What is SIP?'
    assert all('(Context: What is SIP?)' in q for q in seen)
    cs,_=chat_db
    assert len(cs.messages('fixture-alice',cid)['messages'])==8
    bob=ask('Please elaborate',cid,'fixture-bob')
    assert bob.conversation_id!=cid and 'SIP' not in bob.answer


@pytest.mark.parametrize('followup',['tell me more','explain more simply','why?','please ellaborate','Could you please elaborate?','elaborate the meaning of SIP','Give an example with ₹5,000'])
def test_followups_bypass_model_router_and_document_search(chat_db,monkeypatch,followup):
    from app.services import chat_agent
    from app.chat import graph
    async def forbidden(*a,**k):raise AssertionError('Explanation follow-up must not enter model planner')
    monkeypatch.setattr(graph,'front_door',forbidden)
    monkeypatch.setattr(chat_agent,'compose_conversation',lambda query,**kw:'Continued financial explanation.')
    first=ask('What is SIP?')
    result=ask(followup,first.conversation_id)
    assert result.ok and result.route=='CHAT' and not result.citations
    assert result.audit['conversation_context']['general'] is True


@pytest.mark.parametrize('status',[401,429,503,None])
def test_provider_failures_are_honest_and_counted(chat_db,monkeypatch,status):
    from app.services import chat_agent,provider_health
    class Failure(Exception):pass
    def fail(*a,**k):
        if status is None:raise TimeoutError('private provider details must never be echoed')
        error=Failure('private provider details must never be echoed');error.status_code=status;raise error
    first=ask('What is SIP?')
    monkeypatch.setattr(chat_agent,'compose_conversation',fail)
    result=ask('Please elaborate',first.conversation_id)
    assert result.ok is False and result.answer==provider_health.MESSAGE
    assert 'outside' not in result.answer.lower() and 'evidence' not in result.answer.lower()
    assert 'private provider' not in str(result.model_dump())
    assert provider_health.metrics()['total']==1
    assert result.audit['conversation_context']['subject']=='What is SIP?'


def test_explicit_memory_new_chat_and_owned_recall(chat_db,monkeypatch):
    from app.services import user_memory,chat_agent
    first=ask('What is SIP?')
    saved=ask('Remember my risk profile is moderate')
    assert 'remember' in saved.answer.lower()
    with database_scope('fixture-alice'):
        assert 'moderate' in user_memory.profile_context('fixture-alice')
    with database_scope('fixture-bob'):
        assert not user_memory.profile_context('fixture-alice')
        assert not user_memory.list_memory('fixture-bob')['items']
    recalled=ask('What did we discuss about SIP earlier?')
    assert '#conversation='+first.conversation_id in recalled.answer
    assert '#conversation='+saved.conversation_id not in recalled.answer


def test_provider_error_metrics_are_admin_only(chat_db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.admin_v1 import router
    from app.services.auth_service import get_current_user
    from app.services.provider_health import unavailable
    role={'value':'Analyst'}
    app=FastAPI();app.include_router(router)
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(sub='fixture-user',roles=(role['value'],))
    unavailable(TimeoutError('sensitive marker'),'fixture')
    with TestClient(app) as client:
        assert client.get('/api/admin/provider-health').status_code==403
        role['value']='Admin'
        result=client.get('/api/admin/provider-health')
        assert result.status_code==200 and result.json()['total']==1
        assert 'sensitive marker' not in result.text
