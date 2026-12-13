"""MASTER RUN 4, 2.6: first text within a second — a restatement draft is sent before routing and retrieval.
Offline: synthetic market series, every model call refused."""
import asyncio
import time
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.chat import restate, series


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    from app.services.llm_service import llm_service
    def refuse(*a, **k):
        raise AssertionError("model call in an offline test")
    for name in ("json", "complete"):
        monkeypatch.setattr(llm_service, name, refuse)


@pytest.fixture()
def orch(monkeypatch):
    from app.db.base import Base
    from app.db.models import Conversation, DocumentRecord, Message, QueryAudit
    from app.services import conversation_service as cs, orchestrator_service as o
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (Conversation, Message, DocumentRecord, QueryAudit)])
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(cs, "SessionLocal", sessions)
    monkeypatch.setattr(o, "SessionLocal", sessions)
    today = date.today()
    pts = [{"date": (today - timedelta(days=30 - i)).isoformat(), "close": 80000 + i * 10} for i in range(30)]
    monkeypatch.setattr(series, "fetch", lambda subject, days: {"available": True, "symbol": subject["symbol"], "label": subject.get("label"),
                                                                 "points": pts, "source": "synthetic", "currency": "points"})
    return o.FinDocOrchestrator()


def test_restatement_text_is_plain_and_bounded():
    assert restate.restatement("Hi, can you rank the segments by revenue?", ["Acme FY26"]) == \
        "Looking into: “rank the segments by revenue” — using Acme FY26."
    assert restate.restatement("x " * 200, [], policy_scope=True).endswith("— using the policy documents.")
    assert len(restate.restatement("word " * 200, [])) < 200
    assert restate.restatement("   ", []) == ""


def test_restatement_is_the_first_text_and_arrives_before_the_answer(orch):
    asyncio.run(orch.analyze(message="What is SIP?", user_sub="auth0|alice", conversation_id=None, company_name=None,
                             fiscal_year=None, scope_mode="AUTO", route_override="AUTO"))   # warm imports, as the server's warm-up does
    events, started = [], time.perf_counter()
    def progress(stage, message, **meta):
        events.append((stage, meta, time.perf_counter() - started))
    asyncio.run(orch.analyze(message="Give me Sensex progress chart", user_sub="auth0|alice", conversation_id=None,
                             company_name=None, fiscal_year=None, scope_mode="AUTO", route_override="AUTO", progress=progress))
    drafts = [e for e in events if e[0] == "draft"]
    assert drafts and drafts[0][1].get("restate") is True and "Sensex progress chart" in drafts[0][1]["text"]
    stages = [e[0] for e in events]
    assert stages.index("draft") < stages.index("complete")
    assert drafts[0][2] < 1.0                                      # within a second, offline


def test_no_restatement_without_a_stream(orch):
    r = asyncio.run(orch.analyze(message="Give me Sensex progress chart", user_sub="auth0|alice", conversation_id=None,
                                 company_name=None, fiscal_year=None, scope_mode="AUTO", route_override="AUTO"))
    assert "Looking into" not in r.answer
