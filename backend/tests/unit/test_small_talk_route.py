import pytest
from app.chat.small_talk import kind,reply,PROMPTS
from test_conversation_followups import chat_db,ask

PURE=['hi','hello','hey','sup','wassup','yo','good morning','namaste','how are you','who are you',
      'what can you do','thanks','ok','bye','HI','Hiiii','helloooo','HEYYY','\U0001f44b','hi \U0001f642',
      'kaise ho','kya haal hai','shukriya','dhanyavaad','namaskar','thank you so much','thanks bro',
      'Hi. How are you?','good afternoon','good evening','good night','thx','ty','see you','hello FinDoc']


@pytest.mark.parametrize('text',PURE)
def test_whole_message_small_talk_is_free(text):
    assert kind(text) is not None
    value=reply(text,'Riya')
    assert len(value['answer'].splitlines())==2 and value['followups']==list(PROMPTS)
    assert 'Riya' in value['answer']


@pytest.mark.parametrize('text',['hi, what is SIP?','hey compare TCS and Infosys','thanks, why did margins fall?',
 'ok explain more','namaste what is the sector limit?','yo invest 5 lakh','hello my password is fixture',
 'how are TCS shares doing?','give an example','please elaborate','???','5000',''])
def test_mixed_or_real_question_is_never_swallowed(text):assert kind(text) is None


def test_greeting_ignores_document_scope_and_every_model_stage(chat_db,monkeypatch):
    from app.services import orchestrator_service as orch
    from app.chat import graph
    def forbidden(*a,**k):raise AssertionError('Small talk cannot query sources or models')
    for name in ('_resolve_document_scope','_workspace_reference_scope','_policy_documents'):
        monkeypatch.setattr(orch,name,forbidden)
    monkeypatch.setattr(graph,'front_door',forbidden)
    value=ask('Hiiii \U0001f44b')
    assert value.ok and value.route=='CHAT' and not value.citations and not value.evidence
    assert value.audit['small_talk'] and value.audit['document_scope']==[] and value.followups==list(PROMPTS)
    cs,_=chat_db
    assert cs.messages('fixture-alice',value.conversation_id)['messages'][-1]['payload']['followups']==list(PROMPTS)


def test_thanks_preserves_previous_finance_subject(chat_db,monkeypatch):
    from app.services import chat_agent
    first=ask('What is SIP?');ask('thanks!',first.conversation_id)
    monkeypatch.setattr(chat_agent,'compose_conversation',lambda query,**kw:'A longer SIP explanation.')
    continued=ask('Please elaborate',first.conversation_id)
    assert continued.audit['conversation_context']['subject']=='What is SIP?'


def test_router_fallback_is_an_intent_not_an_agent():
    from app.chat.router import decide_from_calls
    decision=decide_from_calls('how goes it',[{'name':'small_talk'}],document_labels=[])
    assert decision.route=='general' and decision.reason=='Small talk fallback'
    mixed=decide_from_calls('hi what is SIP',[{'name':'small_talk'}],document_labels=[])
    assert mixed.reason!='Small talk fallback'
