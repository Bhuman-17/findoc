import asyncio
from unittest.mock import Mock
import pytest
from app.finance import calculators as calc
from app.chat import router, graph

CASES = [
    ("An investment grew from \u20b91 lakh to \u20b92 lakh in 5 years. What is the CAGR?", "cagr", 14.8698355),
    ("Calculate from Rs 1 lac to INR 2 lakh in 5 years", "cagr", 14.8698355),
    ("Compute investment rose from 100k to 200 thousand over 5 years", "cagr", 14.8698355),
    ("Calculate investment went from 0.01 crore to 0.02 cr over 5 years", "cagr", 14.8698355),
    ("What is the CAGR? 0.1 million became 200,000 in 5 years", "cagr", 14.8698355),
    ("Calculate CAGR: investment doubled in 5 years", "cagr", 14.8698355),
    ("Calculate annual growth rate from 100 to 150", "cagr", 50),
    ("growth rate from 100 to 150", "cagr", 50),
    ("return on 100 that is now 120", "cagr", 20),
    ("EMI on \u20b9100000 loan at 12% for 1 year", "emi", 8884.878868),
    ("EMI on INR 100000 loan at 12% for 12 months", "emi", 8884.878868),
    ("\u20b91000 per month SIP at 12% for 1 year", "sip", 12809.328043),
    ("FD of \u20b9100000 at 8% for 1 year compounding quarterly", "fd", 108243.216),
    ("FD of Rs 100000 at 8% for 1 year", "fd", 108243.216),
]

@pytest.mark.parametrize("question,kind,value", CASES)
def test_parser(question, kind, value):
    params = calc.from_text(question)
    assert params["kind"] == kind
    assert calc.run(params)["value"] == pytest.approx(value, rel=1e-7)

@pytest.mark.parametrize("question,kind,value", CASES)
def test_route_precedes_planner(question, kind, value, monkeypatch):
    from app.chat import models
    planner = Mock(side_effect=AssertionError("planner must not run"))
    monkeypatch.setattr(models, "chat_model", planner)
    decision = router.decide(question)
    assert [c.tool for c in decision.plan.calls] == ["calculator"]
    forced = router.decide_from_calls(question, [{"name": "use_my_documents"}, {"name": "investment_board"}], document_labels=["report"])
    assert [c.tool for c in forced.plan.calls] == ["calculator"]
    planner.assert_not_called()

@pytest.mark.parametrize("question", [
    "revenue grew from 10 to 12 cr in FY24 ? why?",
    "Calculate CAGR from 10 to 12 in 5 years in the uploaded company report",
    "An investment went from 100 to 200 in 5 years",
])
def test_negative(question):
    assert calc.from_text(question) is None
    assert all(c.tool != "calculator" for c in router.decide_from_calls(question, [], document_labels=[]).plan.calls)


def test_answer_has_no_left_out_note():
    question = CASES[0][0]
    decision = router.decide(question)
    result, answer = asyncio.run(graph.research(question, decision.plan, None))
    assert "14.87%" in answer
    assert "left out" not in answer
    assert result.evidence[0]["formula"]


@pytest.mark.parametrize("cue", ["PDF", "attached", "uploaded", "document", "report", "filing", "annual report", "page", "the company's", "according to"])
def test_document_cues_block_calculator(cue):
    question = f"How much did EBITDA grow from 100 to 120 in 5 years {cue}?"
    assert calc.from_text(question) is None
    decision = router.decide_from_calls(question, [{"name": "calculator", "args": {"kind": "cagr"}}], document_labels=["report"])
    assert all(c.tool != "calculator" for c in decision.plan.calls)

@pytest.mark.parametrize("scope", [{"document_ids": ["selected"]}, {"active_document_scope": True}])
def test_document_scope_blocks_calculator(scope, monkeypatch):
    from app.chat import models
    monkeypatch.setattr(models, "available", lambda: False)
    question = "Calculate growth rate from 100 to 120 in 5 years"
    assert router.decide(question, **scope) is None
    decision = router.decide_from_calls(question, [{"name": "calculator", "args": {"kind": "cagr"}}], document_labels=["report"], **scope)
    assert all(c.tool != "calculator" for c in decision.plan.calls)
