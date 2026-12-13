"""v1.1 M-01: persistent LangGraph checkpoint + windowed conversation buffer, offers (B-18) and XIRR (B-19).
SQLite fixture, no model or provider calls."""
from __future__ import annotations

import pytest

from app.chat import checkpoint
from app.db.models import ChatCheckpoint
from app.db.scope import database_scope
from test_conversation_followups import ask, chat_db  # noqa: F401  (fixture)

OFFER = "SIP means investing a fixed amount every month. Would you like me to calculate an example with ₹5,000 a month?"


@pytest.fixture
def memory_db(chat_db, monkeypatch):
    cs, sessions = chat_db
    with sessions() as db:
        ChatCheckpoint.__table__.create(db.get_bind(), checkfirst=True)
    monkeypatch.setattr(checkpoint, "SessionLocal", sessions)
    checkpoint._AVAILABLE.clear(); checkpoint._MISSED.clear()
    checkpoint._CACHE.clear()
    yield cs, sessions
    checkpoint._AVAILABLE.clear(); checkpoint._MISSED.clear()


def _restart():
    """Simulate logout/login on another worker or a server restart: no in-process state survives."""
    checkpoint._CACHE.clear()
    checkpoint._GRAPH = None


def test_checkpoint_survives_restart_and_is_the_source_of_memory(memory_db):
    with database_scope("fixture-alice"):
        assert checkpoint.record_turn("fixture-alice", "conv-1", "What is SIP?", OFFER, route="CHAT")["saved"]
        _restart()
        state = checkpoint.load("fixture-alice", "conv-1", [])
    assert state["source"] == "checkpoint" and state["turns"] == 1
    assert state["subject"] == "What is SIP?"
    assert state["pending_offer"].startswith("Calculate an example with ₹5,000 a month")


def test_buffer_keeps_last_six_turns_and_summarises_older_ones(memory_db):
    with database_scope("fixture-alice"):
        for i in range(9):
            checkpoint.record_turn("fixture-alice", "conv-2", f"Question {i} about SIP", f"Answer {i}. More text.")
        _restart()
        state = checkpoint.load("fixture-alice", "conv-2", [])
    assert len(state["buffer"]) == checkpoint.BUFFER_TURNS == 6
    assert state["buffer"][0]["user"] == "Question 3 about SIP" and state["buffer"][-1]["user"] == "Question 8 about SIP"
    assert "Question 0 about SIP" in state["summary"] and "Question 2 about SIP" in state["summary"]
    assert state["turns"] == 9


def test_checkpoints_are_owner_scoped_threads(memory_db):
    with database_scope("fixture-alice"):
        checkpoint.record_turn("fixture-alice", "conv-3", "What is SIP?", OFFER)
    with database_scope("fixture-bob"):
        bob = checkpoint.load("fixture-bob", "conv-3", [])
    assert bob["source"] == "none" and "pending_offer" not in bob


def test_rolling_checkpoint_history_is_bounded(memory_db):
    _, sessions = memory_db
    with database_scope("fixture-alice"):
        for i in range(30):
            checkpoint.record_turn("fixture-alice", "conv-4", f"q{i}", f"a{i}")
    with sessions() as db:
        assert db.query(ChatCheckpoint).filter_by(conversation_uid="conv-4").count() <= checkpoint.KEEP_CHECKPOINTS


def test_missing_table_is_safe_off_and_rebuilds_from_messages(chat_db, monkeypatch):
    _, sessions = chat_db
    monkeypatch.setattr(checkpoint, "SessionLocal", sessions)
    checkpoint._AVAILABLE.clear(); checkpoint._MISSED.clear()
    assert checkpoint.record_turn("fixture-alice", "conv-5", "What is SIP?", OFFER) == {"saved": False, "reason": "table missing"}
    rebuilt = checkpoint.load("fixture-alice", "conv-5", [{"role": "user", "content": "What is SIP?"},
                                                          {"role": "assistant", "content": OFFER, "payload": {}}])
    assert rebuilt["source"] == "messages" and rebuilt["pending_offer"].startswith("Calculate an example")


@pytest.mark.parametrize("answer,offer", [
    ("XIRR is the yearly return of dated cash flows. Would you like me to calculate an XIRR example?", "Calculate an XIRR example"),
    ("EMI is a fixed monthly payment. I can also calculate the EMI for a ₹50 lakh loan if you like.", "Calculate the EMI for a ₹50 lakh loan"),
    ("Here is the answer. Thanks for asking.", ""),
])
def test_offer_detection(answer, offer):
    assert checkpoint.offer_in(answer) == offer


@pytest.mark.parametrize("reply", ["yes", "Yes please", "ok", "sure", "go ahead", "do it", "Okay!", "yes, thanks"])
def test_short_acceptance_executes_the_saved_offer(reply):
    memory = {"pending_offer": "Calculate an XIRR example", "subject": "What is XIRR?"}
    out = checkpoint.accepted_offer(reply, memory)
    assert out.startswith("Yes, please go ahead: Calculate an XIRR example.") and "What is XIRR?" in out


def test_acceptance_without_offer_or_long_message_is_unchanged():
    assert checkpoint.accepted_offer("yes", {"pending_offer": ""}) is None
    assert checkpoint.accepted_offer("yes but explain the tax side first", {"pending_offer": "Calculate"}) is None


def test_b18_logout_login_yes_continues_the_offer_in_the_same_chat(memory_db, monkeypatch):
    """What is SIP? -> (logout/login/restart) -> 'please elaborate' -> 'yes' executes the offer; topic stays SIP."""
    from app.services import chat_agent
    seen = []

    def compose(query, **kwargs):
        seen.append(query)
        return OFFER
    monkeypatch.setattr(chat_agent, "compose_conversation", compose)
    first = ask("What is SIP?")
    cid = first.conversation_id
    _restart()
    second = ask("Please elaborate", cid)
    assert second.audit["conversation_context"]["subject"] == "What is SIP?"
    _restart()
    with database_scope("fixture-alice"):
        state = checkpoint.load("fixture-alice", cid, [])
    assert state["source"] == "checkpoint" and state["turns"] >= 2 and state["pending_offer"]
    third = ask("yes", cid)
    cs, _ = memory_db
    stored = [m for m in cs.messages("fixture-alice", cid)["messages"] if m["role"] == "user"]
    assert stored[-1]["content"].startswith("Yes, please go ahead: Calculate an example with ₹5,000 a month")
    assert "outside" not in third.answer.lower()


def test_b19_xirr_is_calculated_in_rupees_not_refused():
    from app.finance import calculators
    params = calculators.from_text("Yes, please go ahead: Calculate an XIRR example.\n(Context: What is XIRR?)")
    assert params["kind"] == "xirr" and params["example"]
    result = calculators.run(params)
    assert result["available"] and 13.0 < result["value"] < 14.0
    text = calculators.summary(result)
    assert "₹5,000" in text and "Illustrative example" in text and "$" not in text


def test_b19_xirr_with_user_numbers():
    from app.finance import calculators
    params = calculators.from_text("Calculate XIRR of Rs 10,000 a month for 24 months now worth ₹2.7 lakh")
    assert params == {"kind": "xirr", "amount": 10000.0, "months": 24.0, "end_value": pytest.approx(270000.0)}
    assert calculators.run(params)["value"] > 0


def test_stale_checkpoint_is_not_used_when_a_newer_answer_exists(memory_db):
    with database_scope("fixture-alice"):
        checkpoint.record_turn("fixture-alice", "conv-6", "What is SIP?", OFFER)
        _restart()
        newer = [{"role": "user", "content": "What is SIP?"}, {"role": "assistant", "content": OFFER, "payload": {}},
                 {"role": "user", "content": "thanks"}, {"role": "assistant", "content": "You're welcome. Anything else?", "payload": {}}]
        state = checkpoint.load("fixture-alice", "conv-6", newer)
    assert state["source"] == "messages" and not state["pending_offer"]


def test_b19_every_calculator_kind_renders_a_card_and_summary():
    """Live 23:47: 'yes' -> XIRR returned HTTP 500 because the UI card had no XIRR branch. Cover every kind."""
    from app.finance import calculators
    samples = {"sip": {"amount": 5000, "rate_pct": 12, "years": 10}, "lumpsum": {"amount": 1e5, "rate_pct": 10, "years": 5},
               "emi": {"amount": 5e6, "rate_pct": 8.5, "years": 20}, "cagr": {"amount": 100, "end_value": 200, "years": 5},
               "goal_sip": {"target": 1e7, "rate_pct": 12, "years": 15}, "real_value": {"amount": 1e6, "rate_pct": 6, "years": 10},
               "fd": {"amount": 1e5, "rate_pct": 7, "years": 3}, "rd": {"amount": 5000, "rate_pct": 7, "years": 3},
               "ppf": {"amount": 150000, "rate_pct": 7.1, "years": 15},
               "capital_gains": {"amount": 5e5, "end_value": 9e5, "months": 24},
               "xirr": {**calculators.XIRR_EXAMPLE, "example": True}}
    assert set(samples) == set(calculators.KINDS)
    for kind, params in samples.items():
        result = calculators.run({"kind": kind, **params})
        assert result["available"], (kind, result)
        assert calculators.summary(result) and calculators.card(result, "C1")["title"]
