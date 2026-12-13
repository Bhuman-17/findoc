"""Five multi-turn chains use saved state and route without a model planner."""
import pytest
from app.chat import memory
from app.chat.conversation_context import resolve


def turn(history,question,route='HYBRID',docs=()):
    state=memory.state_of(history)
    contextual=resolve(question,history)
    audit={'document_scope':list(docs)}
    if contextual:audit['conversation_context']={'subject':contextual.subject,'general':contextual.general}
    payload={'audit':audit}
    payload['chat_state']=memory.next_state(state,question,payload,route)
    return history+[{'role':'user','content':question},{'role':'assistant','content':'Fixture financial answer.',
                    'route':route,'payload':payload}]


def test_company_margins_compare_chain_bypasses_failed_planner(monkeypatch):
    from app.chat import router,models
    monkeypatch.setattr(models,'chat_model',lambda *a:(_ for _ in ()).throw(AssertionError('No planner call')))
    history=turn([],'How is Infosys doing?')
    first=resolve('its margins',history)
    assert 'Infosys' in first.query and 'margins' in first.query
    decision=router.decide('its margins',history=history)
    assert decision.route=='research' and decision.plan.calls[0].symbols==['INFY']
    history=turn(history,'its margins')
    second=resolve('compare with TCS',history)
    assert {s['symbol'] for s in memory.subjects_in(second.query)}=={'INFY','TCS'} and 'margins' in second.query
    decision=router.decide('compare with TCS',history=history)
    assert {s for call in decision.plan.calls for s in call.symbols}=={'INFY','TCS'}


def test_quote_period_chain_resolves_to_a_chart_without_repeating_subject():
    history=turn([],'What is Infosys trading at?','MCP')
    followup=resolve('over 1 year?',history)
    result=memory.resolve(followup.query,memory.state_of(history))
    assert result['series'] and result['subjects'][0]['symbol']=='INFY' and result['period']['id']=='1Y'


@pytest.mark.parametrize('question,followup',[
    ('What is the single issuer limit?','what about sector limit?'),
    ('Show the limits in my document','rank them'),
])
def test_policy_and_document_chains_preserve_authorized_sources_without_planner(monkeypatch,question,followup):
    from app.chat import router,models
    monkeypatch.setattr(models,'chat_model',lambda *a:(_ for _ in ()).throw(AssertionError('No planner call')))
    history=turn([],question,'RAG',('fixture-document',))
    contextual=resolve(followup,history)
    assert contextual.documents==('fixture-document',) and question in contextual.query
    decision=router.decide(followup,history=history,document_labels=['Fixture report'],document_ids=['fixture-document'],active_document_scope=True)
    assert decision.route=='documents'


def test_same_for_changes_company_but_retains_last_metric():
    history=turn([],'What are Infosys margins?')
    result=resolve('same for TCS',history)
    assert [s['symbol'] for s in memory.subjects_in(result.query)]==['TCS'] and 'margins' in result.query


def test_provider_notice_never_scores_as_a_successful_general_answer():
    from app.services.evaluation import chat_eval
    record=chat_eval.record_from_payload('outage',{'ok':False,'route':'CHAT','answer':'Temporarily unavailable'},latency_s=.1)
    assert not chat_eval.score_case({'id':'outage','route':'general'},record)['passed']


def test_greetings_keep_financial_subject_and_metric_after_history_window_rolls():
    history=turn([],'What are Infosys margins?')
    for _ in range(24):history=turn(history,'Hi','CHAT')
    contextual=resolve('same for TCS',history[-6:])
    assert [s['symbol'] for s in memory.subjects_in(contextual.query)]==['TCS']
    assert 'margins' in contextual.query


def test_company_change_does_not_inherit_another_companys_numbers():
    first=memory.next_state({},'Infosys share price',{'cards':[{'type':'quote','name':'Infosys','price':100,'unit':'INR','as_of':'fixture'}]},'MCP')
    second=memory.next_state(first,'TCS share price',{'ok':False},'CHAT')
    assert first['numbers'] and second['subjects'][0]['symbol']=='TCS' and not second['numbers']
