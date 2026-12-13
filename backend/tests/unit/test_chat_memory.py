"""Chat memory + data requests (step 1, offline). Live bug 2026-11-12: "Give me Sensex progress chart"
answered "history isn't available" with made-up numbers, then "Daily closing figures since past 6 months"
asked for the ticker. Gold cases index-1 and memory-1/2/3 are replayed here against synthetic series."""
import asyncio
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.chat import memory, series
from app.data import instruments


@pytest.fixture(autouse=True)
def _no_model_calls(monkeypatch):
    """Every path here is deterministic: any model call fails the test instead of costing money."""
    from app.services.llm_service import llm_service

    def refuse(*a, **k):
        raise AssertionError("model call in an offline test")
    for name in ("json", "complete"):
        monkeypatch.setattr(llm_service, name, refuse)


@pytest.mark.parametrize("text,expected", [
    ("Daily closing figures since past 6 months", ("6M", 183)),
    ("and the last 1 year?", ("1Y", 365)),
    ("show the last year", ("1Y", 366)),
    ("3y chart", ("3Y", 1096)),
    ("over the past two weeks", ("2W", 14)),
    ("this quarter", ("3M", 92)),
])
def test_periods(text, expected):
    p = memory.parse_period(text)
    assert (p["id"], p["days"]) == expected


def test_no_period_in_plain_text():
    assert memory.parse_period("Give me Sensex progress chart") is None


@pytest.mark.parametrize("text,symbols", [
    ("Give me Sensex progress chart", ["^BSESN"]),
    ("Bank Nifty trend", ["^NSEBANK"]),
    ("Nifty 50 vs Nifty IT", ["^NSEI", "^CNXIT"]),
    ("India VIX today", ["^INDIAVIX"]),
    ("S&P 500 and Nasdaq chart", ["^GSPC", "^IXIC"]),
    ("Dow Jones history", ["^DJI"]),
    ("gold price trend", ["GC=F"]),
    ("USD-INR trend over 1 year", ["INR=X"]),
    ("crude oil chart", ["CL=F"]),
])
def test_index_and_commodity_names(text, symbols):
    assert instruments.resolve(text) == symbols


def test_indices_are_points_not_rupees():
    for sym in ("^BSESN", "^NSEI", "^NSEBANK", "^INDIAVIX", "^CNXIT", "^GSPC", "^IXIC", "^DJI"):
        assert instruments.describe(sym)["unit"] == "points"
    assert instruments.describe("GC=F")["unit"] == "USD per troy ounce"


def _replay(questions):
    """Resolve each question against the state the previous answer saved (as the orchestrator does)."""
    state, out = {}, []
    for q in questions:
        r = memory.resolve(q, state)
        out.append(r)
        payload = ({"audit": {"memory": {"subjects": r["subjects"], "period": r["period"] or series.DEFAULT_PERIOD,
                                         "tool": "series"}}} if r["series"] else {})
        state = memory.next_state(state, q, payload, "MCP" if r["series"] else "CHAT")
    return out, state


def test_gold_cases_index1_and_memory_123():
    (index1, mem1, mem2, mem3), state = _replay([
        "Give me Sensex progress chart",                      # index-1
        "Daily closing figures since past 6 months",          # memory-1: keeps Sensex
        "What about Nifty?",                                  # memory-2: switches subject, keeps 6M
        "and the last 1 year?",                               # memory-3: Nifty 1Y
    ])
    assert index1["series"] and [s["symbol"] for s in index1["subjects"]] == ["^BSESN"] and index1["period"] is None
    assert mem1["series"] and mem1["inherited_subject"] and [s["symbol"] for s in mem1["subjects"]] == ["^BSESN"]
    assert mem1["period"]["id"] == "6M"
    assert mem2["series"] and [s["symbol"] for s in mem2["subjects"]] == ["^NSEI"] and mem2["period"]["id"] == "6M"
    assert mem3["series"] and [s["symbol"] for s in mem3["subjects"]] == ["^NSEI"] and mem3["period"]["id"] == "1Y"
    assert state["turns"] == 4 and "Sensex" in state["summary"]


def test_compare_it_with_keeps_the_earlier_subject():
    (_, cmp), _ = _replay(["Sensex chart for 6 months", "compare it with Bank Nifty"])
    assert [s["symbol"] for s in cmp["subjects"]] == ["^BSESN", "^NSEBANK"] and cmp["series"]


def test_explanations_inherit_the_subject_but_are_not_data_answers():
    (_, why), state = _replay(["Sensex chart", "Why did it move like this?"])
    assert not why["series"] and why["inherited_subject"]
    assert "Sensex (^BSESN)" in memory.context_line("Why did it move like this?", state)


def test_unknown_subject_is_not_guessed():
    r = memory.resolve("Daily closing figures since past 6 months", {})
    assert not r["series"] and r["subjects"] == []


def test_non_market_questions_never_become_charts():
    for q in ("What is SIP?", "Calculate EMI for 50 lakh at 8.5% for 20 years", "Explain capital gains tax"):
        assert not memory.resolve(q, {})["series"]


def _synthetic(symbol, days, start=100.0):
    today = date.today()
    pts = [{"date": (today - timedelta(days=days - i)).isoformat(), "close": round(start + i * 0.5, 2)} for i in range(0, days, 1)]
    return {"available": True, "series": pts, "source": "Synthetic test series", "url": "", "unit": "points",
            "kind": "index", "interval": "daily", "as_of": pts[-1]["date"]}


def test_answer_has_numbers_only_from_the_series(monkeypatch):
    monkeypatch.setattr(series, "fetch", lambda subject, days: _synthetic(subject["symbol"], 10))
    out = series.build([{"kind": "index", "symbol": "^BSESN", "label": "Sensex"}], {"id": "1M", "days": 31})
    assert out["ok"] and "104.50 points" in out["answer"] and "₹" not in out["answer"] and "[M1]" in out["answer"]
    card = out["cards"][0]
    assert card["type"] == "series" and card["items"][0]["unit"] == "points" and len(card["items"][0]["points"]) == 10
    assert out["citations"][0]["citation_id"] == "M1"


def test_failed_source_shows_no_chart_and_no_numbers(monkeypatch):
    monkeypatch.setattr(series, "fetch", lambda subject, days: {"available": False, "reason": "Source down."})
    out = series.build([{"kind": "index", "symbol": "^BSESN", "label": "Sensex"}], None)
    assert not out["ok"] and out["cards"] == [] and out["citations"] == [] and not any(c.isdigit() for c in out["answer"])


# ---- persistence, reload and owner isolation (SQLite, real ConversationService) -----------------

@pytest.fixture()
def db(monkeypatch):
    from app.db.base import Base
    from app.db.models import Conversation, DocumentRecord, Message, QueryAudit
    from app.services import conversation_service as cs, orchestrator_service as orch
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (Conversation, Message, DocumentRecord, QueryAudit)])
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(cs, "SessionLocal", sessions)
    monkeypatch.setattr(orch, "SessionLocal", sessions)
    return cs.conversation_service


def test_state_is_saved_reloaded_and_owner_scoped(db):
    conv = db.create("auth0|alice")
    db.add_message(conv.conversation_uid, "user", "Give me Sensex progress chart")
    db.add_message(conv.conversation_uid, "assistant", "…", "MCP",
                   {"audit": {"memory": {"subjects": [{"kind": "index", "symbol": "^BSESN", "label": "Sensex"}],
                                         "period": {"id": "1M", "days": 31}, "tool": "series"}}})
    db.add_message(conv.conversation_uid, "user", "What is SIP?")
    db.add_message(conv.conversation_uid, "assistant", "SIP means…", "CHAT", {})
    # Reopen later (fresh read from the database): the subject survives a non-market answer.
    state = memory.state_of(db.messages("auth0|alice", conv.conversation_uid)["messages"])
    assert [s["symbol"] for s in state["subjects"]] == ["^BSESN"] and state["turns"] == 2
    assert memory.resolve("and the last 1 year?", state)["subjects"][0]["symbol"] == "^BSESN"
    # Another user cannot read this chat, so no state leaks across accounts.
    assert db.messages("auth0|bob", conv.conversation_uid) is None


def test_orchestrator_answers_the_live_bug_sequence_with_data(db, monkeypatch):
    from app.services import orchestrator_service as orch
    calls = []
    monkeypatch.setattr(series, "fetch", lambda subject, days: calls.append((subject["symbol"], days)) or _synthetic(subject["symbol"], 30))
    o = orch.FinDocOrchestrator()

    def ask(text, conversation_id=None):
        return asyncio.run(o.analyze(message=text, user_sub="auth0|alice", conversation_id=conversation_id,
                                     company_name=None, fiscal_year=None, scope_mode="AUTO", route_override="AUTO"))
    first = ask("Give me Sensex progress chart")
    cid = first.conversation_id
    assert first.route == "MCP" and first.cards[0]["type"] == "series" and first.citations
    assert "ticker" not in first.answer.lower() and "isn't available" not in first.answer
    second = ask("Daily closing figures since past 6 months", cid)
    assert second.cards and second.cards[0]["items"][0]["symbol"] == "^BSESN"
    third = ask("What about Nifty?", cid)
    fourth = ask("and the last 1 year?", cid)          # a new request object = reopened chat
    assert calls == [("^BSESN", 31), ("^BSESN", 183), ("^NSEI", 183), ("^NSEI", 365)]
    assert fourth.audit["memory"]["inherited_subject"] and fourth.cards[0]["period"]["id"] == "1Y"
    # Bob cannot continue Alice's chat: his request starts a new conversation with no memory.
    bob = asyncio.run(o.analyze(message="and the last 1 year?", user_sub="auth0|bob", conversation_id=cid,
                                company_name=None, fiscal_year=None, scope_mode="AUTO", route_override="AUTO"))
    assert bob.conversation_id != cid and not bob.cards


def test_clarify_1_unknown_subject_gets_chips_not_a_guess():
    chips = memory.clarify_choices("Daily closing figures since past 6 months", {})
    assert chips[0] == "Sensex daily closes for the last 6 months" and len(chips) == 4
    for chip in chips:                                        # each chip is itself a complete data request
        assert memory.resolve(chip, {})["series"]
    # Known or remembered subjects, document questions and explanations never ask.
    assert memory.clarify_choices("Sensex closing figures", {}) is None
    assert memory.clarify_choices("Chart revenue in my report", {}) is None
    assert memory.clarify_choices("What is a closing price?", {}) is None
    remembered = {"subjects": [{"kind": "index", "symbol": "^NSEI", "label": "Nifty 50"}], "tool": "series"}
    assert memory.clarify_choices("Daily closing figures since past 6 months", remembered) is None


def test_how_did_it_do_follow_up_gets_the_inherited_stock_chart():
    # golden-50 M02 (live, 2026-11-13): "and how did it do over the last 1 year?" after an Infosys quote.
    state = memory.next_state({}, "What is Infosys trading at?", {}, "HYBRID")
    r = memory.resolve("and how did it do over the last 1 year?", state)
    assert r["series"] and r["subjects"][0]["symbol"] == "INFY" and r["period"]["id"] == "1Y"
    assert not memory.resolve("How did you do that?", {})["series"]
