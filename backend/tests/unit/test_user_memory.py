from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from app.db.models import UserMemory
from app.db.scope import database_scope,PRINCIPAL
from app.services import user_memory
from test_conversation_followups import chat_db,ask


def test_memory_api_owner_isolation_and_admin_has_no_override(chat_db):
    from app.api.user_memory import router
    from app.services.auth_service import get_current_user
    ask('Remember my risk profile is moderate')
    actor={'sub':'fixture-alice'}
    async def identity():
        PRINCIPAL.set(actor['sub'])
        return SimpleNamespace(sub=actor['sub'],role='Admin' if actor['sub']=='fixture-admin' else 'Analyst')
    app=FastAPI();app.include_router(router);app.dependency_overrides[get_current_user]=identity
    with TestClient(app) as client:
        item=client.get('/api/me/memory').json()['items'][0]
        assert item['value']=='moderate'
        for other in ('fixture-bob','fixture-admin'):
            actor['sub']=other
            assert client.get('/api/me/memory').json()['items']==[]
            assert client.delete('/api/me/memory/'+str(item['id'])).status_code==404
            assert client.delete('/api/me/memory').json()['deleted']==0
        actor['sub']='fixture-alice'
        assert client.delete('/api/me/memory/'+str(item['id'])).json()['deleted']==1
        assert client.get('/api/me/memory').json()['items']==[]


def test_missing_memory_table_is_off_without_breaking_chat(chat_db):
    _,sessions=chat_db
    with sessions() as db:UserMemory.__table__.drop(db.get_bind())
    with database_scope('fixture-alice'):
        assert user_memory.list_memory('fixture-alice')=={'available':False,'items':[]}
        assert user_memory.profile_context('fixture-alice')==''
    result=ask('Remember my risk profile is moderate')
    assert 'not saved' in result.answer.lower()
    assert ask('What is SIP?').ok


@pytest.mark.parametrize('text',[
    'Remember the report says revenue is 999',
    'Remember my password is fixture-secret',
    'Remember my API key is fixture-secret',
    'Remember my preferred fund is '+('x'*64),
    'Remember my preferred fund is 1234 5678 9012 3456',
    'What is Infosys trading at?',
    'Suggest an allocation for 5 lakh for 5 years',
])
def test_sources_secrets_and_one_off_queries_are_not_saved(chat_db,text):
    assert user_memory.fact_from(text) is None


def test_explicit_preference_overwrites_same_key_only_and_does_not_cross_owner(chat_db):
    ask('Remember my risk profile is moderate')
    ask('My investment horizon is 5 years')
    ask('Remember my risk profile is conservative')
    with database_scope('fixture-alice'):
        rows=user_memory.list_memory('fixture-alice')['items']
        assert len(rows)==2 and {r['key']:r['value'] for r in rows}=={'risk_profile':'conservative','investment_horizon':'5 years'}
    with database_scope('fixture-bob'):
        assert not user_memory.list_memory('fixture-alice')['available']
        assert user_memory.profile_context('fixture-bob')==''
    with database_scope('fixture-admin',system=True):
        assert user_memory.profile_context('fixture-alice')==''


def test_past_chat_recall_links_only_owned_conversations(chat_db):
    alice=ask('What is SIP?')
    bob=ask('What is SIP?',owner='fixture-bob')
    with database_scope('fixture-alice'):
        result=user_memory.recall('fixture-alice','What did we discuss about SIP earlier?')
        assert [r['conversation_id'] for r in result['items']]==[alice.conversation_id]
        assert bob.conversation_id not in str(result)


def test_memory_policy_is_force_rls_owner_only_without_maintenance_bypass():
    from app.db.row_security import policy_statements
    sql='\n'.join(policy_statements({'findoc_user_memory'}))
    assert 'FORCE ROW LEVEL SECURITY' in sql and "owner_sub=NULLIF(current_setting('findoc.subject',true),'')" in sql
    assert 'FALSE OR' in sql and 'demo-public' not in sql


def test_new_chat_and_board_use_owned_profile_but_explicit_request_wins(chat_db):
    from app.chat.router import _messages
    ask('Remember my risk profile is moderate')
    with database_scope('fixture-alice'):
        profile=user_memory.profile_context('fixture-alice')
        messages=_messages('Suggest an allocation for ₹5 lakh',[],[],profile)
        assert any('moderate' in str(m.content) and 'User profile' in str(m.content) for m in messages)
        board=user_memory.attach_profile('fixture-alice',{'objective':'Suggest an allocation for ₹5 lakh','risk_preference':'balanced'})
        assert 'moderate' in board['_user_profile'] and board['_memory_defaults_applied']==['risk_preference']
        explicit=user_memory.attach_profile('fixture-alice',{'objective':'Suggest an allocation','risk_preference':'bold'},{'risk_preference'})
        assert explicit['risk_preference']=='bold' and '_memory_defaults_applied' not in explicit
    with database_scope('fixture-bob'):
        assert '_user_profile' not in user_memory.attach_profile('fixture-bob',{'objective':'Suggest an allocation'})


def test_unsupported_remember_does_not_promise_storage_and_secret_is_redacted(chat_db):
    cs,_=chat_db
    unsupported=ask('Remember every sentence from that report')
    assert 'not saved' in unsupported.answer.lower()
    marker='fixture-never-store-me'
    result=ask('Remember my password is '+marker)
    messages=cs.messages('fixture-alice',result.conversation_id)['messages']
    assert marker not in str(messages) and marker not in str(result.model_dump())
    with database_scope('fixture-alice'):assert user_memory.list_memory('fixture-alice')['items']==[]


def test_one_sentence_with_two_facts_saves_both_and_new_chat_uses_them(chat_db):
    result=ask('Remember my risk profile is moderate and my horizon is 10 years')
    assert 'remember' in result.answer.lower() and 'not saved' not in result.answer.lower()
    with database_scope('fixture-alice'):
        rows={r['key']:r['value'] for r in user_memory.list_memory('fixture-alice')['items']}
        assert rows=={'risk_profile':'moderate','investment_horizon':'10 years'}
        context=user_memory.profile_context('fixture-alice','suggest an allocation for 5 lakh')
        assert 'moderate' in context and '10 years' in context
    with database_scope('fixture-bob'):
        assert user_memory.profile_context('fixture-bob','what is the other user risk profile')==''


@pytest.mark.parametrize('text',[
    'Remember my risk profile is moderate and my password is fixture-secret',
    'Remember my risk profile is moderate and I like the report on page 3',
])
def test_multi_fact_sentence_with_any_unsupported_part_saves_nothing(chat_db,text):
    assert user_memory.facts_from(text)==[]


@pytest.mark.parametrize('text,recall', [
    ('what did we discuss about SIP earlier?', True),
    ('What did you say about Infosys last time?', True),
    ('When did I talk about my goals?', True),
    ('Who commented on the results and what did he say about New Energy?', False),
    ('What did the CEO say about margins?', False),
])
def test_past_chat_recall_needs_our_conversation_not_a_document_speaker(text, recall):
    assert bool(user_memory._RECALL.search(text)) is recall
