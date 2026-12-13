"""Release 11: sports/entertainment stay out of scope, and "yes" inherits the previous question's scope (offline)."""
import pytest

from app.services.guardrails.financial import financial_guardrails as g

BLOCK = ["What is score of india pakistan match?", "india vs pakistan match today", "Who won the IPL final?",
         "Live score of the T20 world cup", "Real Madrid vs Barcelona score", "Recommend a good Netflix movie",
         "what's my horoscope"]
KEEP = ["Compare HDFC Bank and ICICI Bank share prices", "Did Infosys results match estimates?",
        "How did IPL media rights affect Viacom18 revenue?", "HDFC vs ICICI which is better",
        "What is the final dividend of ITC?", "Explain credit score", "What is TCS share price today?",
        "Who won the Lok Sabha election and what does it mean for markets?"]


@pytest.mark.parametrize("q", BLOCK)
def test_off_topic_is_blocked_without_a_model_call(q):
    assert g.topic_blocked(q)
    assert not g.check_input(q).allowed


@pytest.mark.parametrize("q", KEEP)
def test_finance_with_sporty_words_is_not_blocked(q):
    assert not g.topic_blocked(q)


def test_yes_after_an_off_topic_question_is_blocked_with_a_clear_reply():
    r = g.check_input("yes", has_document_scope=True, previous_question="What is score of india pakistan match?")
    assert not r.allowed and "follow-up" in r.reason
    reply = g.blocked_answer(r.reason, "yes")
    assert "sports" in reply and "fetch" in reply
    assert "sports" in g.blocked_answer("OUT_OF_SCOPE: x", "What is score of india pakistan match?")


def test_yes_after_a_finance_question_is_not_blocked_by_the_follow_up_rule(monkeypatch):
    monkeypatch.setattr(type(g), "_scope_verdict", lambda self, text, has_document_scope=False: type(g.check_security("x"))(True))
    assert g.check_input("yes", has_document_scope=True, previous_question="What is Infosys trading at?").allowed


def test_combined_greetings_are_small_talk_not_out_of_scope():
    from app.services.chat_agent import is_small_talk
    from app.services.guardrails.financial import FinancialGuardrails
    from app.services.market_intents import casual_reply, is_casual_greeting

    guard = FinancialGuardrails()
    for text in ("Hi. How are you?", "hello there, good morning", "Hey Fin! how's it going", "ok cool thanks"):
        assert is_casual_greeting(text), text
        assert is_small_talk(text), text
        assert casual_reply(text), text
        assert guard.check_input(text).allowed, text
    for text in ("hi tell me cricket score", "Hi, what is Infosys trading at?", "how is TCS doing"):
        assert not is_casual_greeting(text), text
    assert not guard.check_input("hi tell me cricket score").allowed
