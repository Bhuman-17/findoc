"""B-32/B-34/B-37/B-38 (offline): one question, one lane; "it" takes the previous subject; vague follow-ups continue
from the last answer. No model or provider calls."""
import pytest

from app.chat import turn_intent
from test_conversation_followups import chat_db, ask  # noqa: F401  (fixture re-export)

GOLD = 'Shall I invest in gold looking at the current scenario?'


@pytest.mark.parametrize('question', [GOLD, 'Should I buy Reliance shares?', 'Should I invest 5 lakh in TCS?',
                                      'Is it a good time to invest in silver?', 'Is gold worth investing in now?'])
def test_invest_decisions_are_board(question):
    assert turn_intent.invest_decision(question)


@pytest.mark.parametrize('question', ['Should I invest 5000 a month in a SIP?', 'What is the gold price?',
                                      'Should we increase allocation to emerging markets?',
                                      'PPF maturity if I invest 1.5 lakh a year for 15 years at 7.1%'])
def test_non_decisions_are_not_board(question):
    assert not turn_intent.invest_decision(question)


HISTORY = [{'role': 'user', 'content': GOLD}, {'role': 'assistant', 'content': '**Gold as part of your portfolio** ...'}]


@pytest.mark.parametrize('question,resolved', [
    ('So shall I invest in it?', 'So shall I invest in gold?'),
    ('What is its current rate?', "What is gold's current rate?"),
    ('Will it go up or down?', 'Will gold go up or down?'),
])
def test_pronoun_takes_previous_subject(question, resolved):
    assert turn_intent.resolve_reference(question, HISTORY) == resolved


def test_pronoun_without_history_or_with_own_subject_is_unchanged():
    assert turn_intent.resolve_reference('So shall I invest in it?', []) is None
    assert turn_intent.resolve_reference('Is it a good time to buy TCS?', HISTORY) is None
    assert turn_intent.resolve_reference('Summarise this report', HISTORY) is None


@pytest.mark.parametrize('question', ['What do I do now?', 'so what should i do next', 'Now what?', "What's next?"])
def test_vague_followups(question):
    assert turn_intent.vague_followup(question)
    assert not turn_intent.invest_decision(question)


def _no_planner(monkeypatch):
    from app.services import chat_agent
    from app.chat import graph

    async def forbidden(*a, **k):
        raise AssertionError('The planner must not decide an investment decision')
    monkeypatch.setattr(chat_agent, 'front_door_ready', lambda *a, **k: True)
    monkeypatch.setattr(graph, 'front_door', forbidden)


def test_same_gold_question_always_hands_to_board_with_resolved_objective(chat_db, monkeypatch):
    _no_planner(monkeypatch)
    lanes = set()
    for _ in range(3):
        result = ask(GOLD)
        lanes.add((result.route, result.audit.get('next_action')))
    assert lanes == {('CHAT', 'investment_board')}
    first = ask(GOLD)
    follow = ask('So shall I invest in it?', cid=first.conversation_id)
    assert follow.audit.get('next_action') == 'investment_board'
    assert follow.audit.get('board_objective') == 'So shall I invest in gold?'


def test_vague_followup_continues_last_answer_not_board(chat_db, monkeypatch):
    from app.services import chat_agent
    seen = []

    def compose(query, **kwargs):
        seen.append(query)
        return 'Next steps: decide how much of your portfolio gold should be, compare gold ETFs and review it yearly.'
    monkeypatch.setattr(chat_agent, 'compose_conversation', compose)
    _no_planner(monkeypatch)
    first = ask(GOLD)
    result = ask('What do I do now?', cid=first.conversation_id)
    assert result.audit.get('next_action') != 'investment_board'
    assert seen and 'gold' in seen[-1] and '<prior_answer_context>' in seen[-1]
    assert 'Next steps' in result.answer


def test_vague_followup_in_new_chat_asks_one_short_question(chat_db, monkeypatch):
    _no_planner(monkeypatch)
    result = ask('What do I do now?')
    assert result.answer.count('?') == 1 and result.audit.get('next_action') != 'investment_board'


@pytest.mark.parametrize('question,metal', [('Will gold go up or down?', 'gold'), ('Will silver prices rise next year?', 'silver'),
                                            ('Gold price prediction for 2027', 'gold'), ('What is the gold price?', None),
                                            ('Will Reliance go up?', None)])
def test_forecast_questions_on_commodities(question, metal):
    assert turn_intent.forecast_question(question) == metal


def test_forecast_answer_gives_trend_drivers_and_no_prediction(chat_db, monkeypatch):
    from app.data import instruments
    monkeypatch.setattr(instruments, 'history', lambda s, d=366: {
        'available': True, 'source': 'Yahoo Finance', 'unit': 'USD per troy ounce',
        'series': [{'date': '2025-11-27', 'close': 2000.0}, {'date': '2026-11-26', 'close': 2500.0}]})
    _no_planner(monkeypatch)
    first = ask(GOLD)
    result = ask('Will it go up or down?', cid=first.conversation_id)
    assert result.audit.get('next_action') != 'investment_board'
    assert 'Nobody can reliably predict whether gold' in result.answer and '+25.0%' in result.answer
    assert 'What usually moves gold' in result.answer and 'not personalised investment advice' in result.answer


@pytest.mark.parametrize('question', ['Will gold go up or down?', 'Fetch top 5 news on gold', 'Is silver worth buying?'])
def test_commodity_questions_are_in_scope_without_a_classifier(question, monkeypatch):
    from app.services import llm_service as llm
    from app.services.guardrails import financial_guardrails

    def forbidden(*a, **k):
        raise AssertionError('no classifier call for a commodity question')
    monkeypatch.setattr(llm.llm_service, 'json', forbidden)
    assert financial_guardrails.check_input(question, has_document_scope=False, previous_question='').allowed


def test_gold_medal_is_still_out_of_scope_signal_free():
    from app.investment.commodity import commodity_subject
    assert commodity_subject('Who won the gold medal in the Olympics?') is None


def test_report_followup_keeps_report_scope_but_live_question_is_resolved():
    report = [{'role': 'user', 'content': 'What was Reliance Industries net margin?'},
              {'role': 'assistant', 'content': 'Reliance Industries net margin was 7.2% [S1].',
               'payload': {'audit': {'document_scope': ['doc-ril']}}}]
    assert turn_intent.resolve_reference('What is its revenue growth?', report) is None
    assert turn_intent.resolve_reference('What is its current rate?', report) == "What is Reliance Industries's current rate?"
