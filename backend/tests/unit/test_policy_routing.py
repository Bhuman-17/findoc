"""P1 policy routing (live 2026-11-13): "What single-issuer exposure limits apply to ordinary and High Risk
portfolios?" answered "Explanation · no live data used" with invented 10%/25% while the seven FRIIS
policies were indexed. Offline: no model or database calls."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import chat_agent
from app.services import orchestrator_service as orch

POLICY_IDS = [f"capstone-policy-{i:02d}" for i in range(1, 8)]
SMOKE = json.loads((Path(__file__).resolve().parents[3] / "evaluation" / "datasets" / "policy_smoke.v1.json").read_text(encoding="utf-8"))


@pytest.fixture()
def pack(monkeypatch):
    rows = [SimpleNamespace(document_uid=u, vector_indexed=True, owner_sub="demo-public") for u in POLICY_IDS]
    rows.append(SimpleNamespace(document_uid="own-report", vector_indexed=True, owner_sub="auth0|a"))
    monkeypatch.setattr(orch, "_latest_document_records", lambda user_sub=None, allow_all=False: rows)


@pytest.mark.parametrize("case", SMOKE["items"], ids=lambda c: c["id"])
def test_every_policy_smoke_question_is_a_governance_question(case):
    assert orch.GOVERNANCE_Q.search(case["question"]), case["question"]


def test_smoke_set_has_fifteen_cases_with_pages():
    assert [c["id"] for c in SMOKE["items"]] == [f"P{i:02d}" for i in range(1, 16)]
    assert all(c["document"] in POLICY_IDS and c["page"] >= 1 and c["must_include_all"] for c in SMOKE["items"])


def test_unselected_governance_question_searches_the_indexed_policy_pack(pack):
    assert orch._governance_scope("What single-issuer exposure limits apply?", [], "auth0|a") == POLICY_IDS


def test_selected_policy_is_searched_with_the_rest_of_the_pack(pack):
    scope = orch._governance_scope("What single-issuer limits apply?", ["capstone-policy-07"], "auth0|a")
    assert scope[0] == "capstone-policy-07" and set(scope) == set(POLICY_IDS)
    assert orch._policy_selection("What single-issuer limits apply?", ["capstone-policy-07"])


def test_selected_own_report_stays_exactly_the_selection(pack):
    assert orch._governance_scope("What exposure limits does this report mention?", ["own-report"], "auth0|a") == ["own-report"]
    assert not orch._policy_selection("What exposure limits does this report mention?", ["own-report"])


def test_unindexed_policies_are_not_searched(monkeypatch):
    rows = [SimpleNamespace(document_uid=u, vector_indexed=(u == "capstone-policy-01"), owner_sub="demo-public") for u in POLICY_IDS]
    monkeypatch.setattr(orch, "_latest_document_records", lambda user_sub=None, allow_all=False: rows)
    assert orch._policy_documents("auth0|a") == ["capstone-policy-01"]


def test_ordinary_questions_are_not_governance():
    for q in ("What is Infosys trading at?", "Sensex chart for 6 months", "Calculate SIP of 5000 for 10 years at 12%"):
        assert not orch.GOVERNANCE_Q.search(q)


def test_writer_reads_the_whole_passage_not_the_ui_excerpt():
    """The single-issuer rule sits at character 1,942 of policy 01 p1; the UI excerpt is 700 characters."""
    rule = "Single Issuer Limit: Exposure to any single issuer must not exceed 10% of portfolio (5% for High Risk portfolios)."
    text = ("Diversification principles apply across all managed portfolios. " * 30) + rule
    data = {"citations": [{"citation_id": "S1", "title": "01_Investment_Strategy_Portfolio_Allocation_Guide.pdf",
                           "page_number": 1, "excerpt": text[:700], "source_ref": "c1", "document_id": "capstone-policy-01"}],
            "chunks": [{"chunk_uid": "c1", "text": text}]}
    call = chat_agent.PlanCall(tool="documents", query="single issuer")
    out = chat_agent.collect([call], [(call, data)])
    assert rule in out.sources[0]["excerpt"]
    assert rule in chat_agent.compose_prompt("What single-issuer limits apply?", out)


def test_no_source_answers_may_not_invent_policy_limits():
    prompt = chat_agent.compose_prompt("What single-issuer limits apply?", chat_agent.AgentResult())
    assert "Never give example limits" in prompt and "which policy document" in prompt


def test_policy_rule_lookups_are_not_investment_decisions():
    assert orch._rule_lookup("How much of the portfolio can go into alternatives like real estate, commodities and hedge funds combined?")
    for q in ("I want to invest ₹5 lakh, what limits should I follow?", "Should I increase my exposure to banks?",
              "What is Infosys trading at?"):
        assert not orch._rule_lookup(q), q


def test_t01_tax_rule_questions_get_a_dated_web_search():
    q = "How is long-term capital gains on Indian shares taxed?"
    calls = chat_agent.finalize_calls(q, [], [])
    assert calls and calls[0].tool == "web_search" and calls[0].recency == "year"
    # A calculation keeps its calculator and is not forced to search.
    calc = chat_agent.PlanCall(tool="calculator", query="cg", params={"kind": "capital_gains"})
    assert [c.tool for c in chat_agent.finalize_calls("Capital gains tax on shares bought for 5 lakh, sold for 9 lakh after 2 years", [calc], [])] == ["calculator"]
    assert not any(c.tool == "web_search" for c in chat_agent.finalize_calls("What is Infosys trading at?", [], []))


@pytest.mark.parametrize("q", ["How has Parag Parikh Flexi Cap Fund performed over 1, 3 and 5 years?",
                               "What is the expense ratio of Parag Parikh Flexi Cap Fund?",
                               "What did the RBI announce in its latest monetary policy?"])
def test_world_policy_and_fund_questions_are_not_policy_pack_questions(q):
    assert not orch.GOVERNANCE_Q.search(q)
