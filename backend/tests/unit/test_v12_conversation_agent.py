"""B-43 (offline): the Conversation agent (agent 13) writes greetings, small talk and off-topic declines from its
versioned prompt; the fixed reply is only the no-model fallback. The model is stubbed: no paid calls."""
import itertools

import pytest

from app.chat import conversation_agent
from app.services import llm_service as llm_module
from test_conversation_followups import chat_db, ask  # noqa: F401  (fixture re-export)

TEMPLATE = 'I can explain finance, check markets, compare companies and help with your reports.'


@pytest.mark.parametrize('message', ['How are you?', 'hi', 'thanks!', "What's going on?", 'what are you up to',
                                     'Are you a bot?', 'good morning fin'])
def test_casual_messages_go_to_the_agent(message):
    assert conversation_agent.handles(message)


@pytest.mark.parametrize('message', ["What's going on with Reliance shares?", 'How is the market today?',
                                     'Who won the cricket match?', 'What is SIP?'])
def test_finance_or_off_topic_questions_are_not_small_talk(message):
    assert not conversation_agent.handles(message)


def _stub(monkeypatch, replies):
    seen = []
    it = itertools.cycle(replies)

    def complete(system, user, temperature=0.1, **kwargs):
        seen.append({'system': system, 'user': user, 'temperature': temperature})
        return next(it)
    monkeypatch.setattr(llm_module.llm_service, 'complete', complete)
    return seen


def test_prompt_is_versioned_with_local_fallback_and_tone_only_examples():
    assert conversation_agent.PROMPT_NAME == 'findoc-conversation-agent' and conversation_agent.PROMPT_VERSION
    assert '1 to 3 short sentences' in conversation_agent.PROMPT and 'style only, do not copy' in conversation_agent.PROMPT


def test_how_are_you_three_times_gets_three_model_replies_with_memory(chat_db, monkeypatch):
    seen = _stub(monkeypatch, ['Doing great, thanks! Any fund on your mind?',
                               'All good here. Shall we check the Nifty?',
                               'Still cheerful! Want to look at gold prices?'])
    first = ask('How are you?')
    answers = [first.answer] + [ask('How are you?', cid=first.conversation_id).answer for _ in range(2)]
    assert len(set(answers)) == 3 and TEMPLATE not in ' '.join(answers)
    assert 'Doing great' in seen[-1]['user']            # earlier turns of this chat are in its context
    assert seen[-1]['temperature'] >= 0.7
    assert first.audit['agent']['name'] == 'conversation_agent'


def test_reply_is_trimmed_to_three_sentences(monkeypatch):
    _stub(monkeypatch, ['One. Two! Three? Four. Five.'])
    assert conversation_agent.reply('hi') == 'One. Two! Three?'


def test_model_unavailable_keeps_the_fixed_fallback(chat_db):
    # chat_db forbids every model call, so the agent falls back to the deterministic reply.
    result = ask('How are you?')
    assert result.ok and TEMPLATE in result.answer and result.audit.get('small_talk')


def test_off_topic_is_still_blocked_by_the_guardrail_and_declined_by_the_agent(chat_db, monkeypatch):
    seen = _stub(monkeypatch, ["Scores aren't my thing; I stick to money matters. Want to see how gold did this year?"])
    result = ask('Who won the cricket match?')
    assert result.route == 'GUARDRAIL'
    assert 'money matters' in result.answer
    assert 'OFF_TOPIC' in seen[-1]['user']
