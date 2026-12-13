"""Release 9: customer-facing answers (offline)."""
from app.services import chat_agent
from app.services.chat_agent import AgentResult, PlanCall


def test_follow_up_examples_keep_the_topic():
    h = [{'role': 'user', 'content': 'What do you mean by SIP'}, {'role': 'assistant', 'content': 'A SIP is...'}]
    q = chat_agent.with_followup_context('Can you give me a simple example?', h)
    assert 'What do you mean by SIP' in q and '(Context:' in q


def test_new_subject_does_not_inherit_the_previous_company():
    msg = 'Also tell something about adani Power shares\n(Context: the earlier question was "Give some news about Jio Platforms stock")'
    assert chat_agent.subject_companies(msg) == []
    ctx = 'And what about ICICI?\n(Context: the earlier question was "Compare HDFC Bank and ICICI Bank share prices")'
    assert chat_agent.subject_companies(ctx) == ['ICICI Bank']
    vague = 'How did it do last year?\n(Context: the earlier question was "What is Infosys trading at?")'
    assert chat_agent.subject_companies(vague) == ['Infosys']


def test_greetings_and_explanations_use_different_rules(monkeypatch):
    from app.services import llm_service as llm_mod, prompt_contracts
    seen = []
    monkeypatch.setattr(prompt_contracts, 'resolve', lambda name, fallback: name)
    monkeypatch.setattr(llm_mod.llm_service, 'complete', lambda system, user, t, **kw: seen.append(system) or 'ok')
    chat_agent.compose_conversation('Hii')
    chat_agent.compose_conversation('Can you give me a simple example?\n(Context: the earlier question was "What is a SIP")')
    assert seen == ['findoc-greeting-rules', 'findoc-conversation-rules']


def test_quote_cards_have_clean_numbers_and_units():
    data = {'available': True, 'source': 'Alpha Vantage', 'answer': 'x', 'resolved_listing': {'name': 'HDFC Bank', 'quote_symbol': 'HDFCBANK.BSE', 'exchange': 'BSE'},
            'evidence': [{'metric': 'price', 'display_value': '796.1000', 'raw_value': 796.1, 'unit': 'market currency', 'period': '2026-11-11T15:58:51+05:30'}]}
    call = PlanCall(tool='market_data', query='share price of HDFC Bank')
    card = chat_agent.collect([call], [(call, data)]).sources[0]['card']
    assert card['display'] == '796.10' and card['unit'] == 'INR' and card['as_of'] == '2026-11-11 15:58'


def test_answer_prompt_has_no_audit_headings():
    from app.services.prompts import ANSWER_FALLBACK
    assert 'never add a "Sources" list' in ANSWER_FALLBACK and '→ Sources' not in ANSWER_FALLBACK
    assert 'No section' in chat_agent.COMPOSER_RULES and 'answer ONLY the new question' in chat_agent.COMPOSER_RULES
