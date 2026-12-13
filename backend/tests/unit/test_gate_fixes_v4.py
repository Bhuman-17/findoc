"""MASTER RUN 4, Phase 2 gate run 2 findings: (1) the demo company default never filters a user's document search;
(2) every answer path returns only the document sources it cites; (3) governance questions are in scope. Offline."""
from __future__ import annotations

import inspect

import pytest

from app.schemas.api import Citation
from app.services import orchestrator_service as orch


@pytest.fixture(autouse=True)
def _no_model(monkeypatch):
    from app.services.llm_service import llm_service
    def refuse(*a, **k):
        raise AssertionError("model call in an offline test")
    for name in ("json", "complete"):
        monkeypatch.setattr(llm_service, name, refuse)


def test_retrieval_uses_the_named_company_only():
    src = inspect.getsource(orch.FinDocOrchestrator.analyze)
    assert "company_filter = company_name or None" in src
    assert "else company," not in src and "else company_filter" in src


def _c(cid, kind="DOCUMENT"):
    return Citation(citation_id=cid, source_type=kind, title=cid, page_number=1)


def test_only_cited_document_sources_are_returned():
    cites = [_c("S1"), _c("S2"), _c("S13"), _c("W1", "WEB")]
    assert [c.citation_id for c in orch._cited_only("Weekly, Risk Manager [S13].", cites)] == ["S13", "W1"]
    assert [c.citation_id for c in orch._cited_only("No labels.", cites)] == ["S1", "S2", "S13", "W1"]
    assert [c.citation_id for c in orch._cited_only("Unknown [S99].", cites)] == ["S1", "S2", "S13", "W1"]


@pytest.mark.parametrize("q", ["How often is the System Integrity Review of AI query routing carried out, and by whom?",
                               "How long must AML/KYC screening logs be retained?", "Who approves a Tier 4 investment?",
                               "What does the escalation matrix say about LCR breaches?"])
def test_governance_questions_are_in_scope_without_a_model_call(q):
    from app.services.guardrails import financial_guardrails as g
    assert g.check_input(q).allowed


@pytest.mark.parametrize("q", ["Who won the cricket match yesterday?", "Give me a recipe for biryani"])
def test_off_topic_is_still_refused(q):
    from app.services.guardrails import financial_guardrails as g
    assert not g.check_input(q).allowed


def test_excerpt_shows_the_supporting_line_on_every_path():
    page = ("Regulatory disclosure obligations and reporting overview. " * 30) + \
           "AML/KYC Screening Log Ongoing / flagged events Compliance Officer System Log 5 years (FATF). " + ("Other text. " * 40)
    cite = Citation(citation_id="S1", source_type="DOCUMENT", title="Policy 03", page_number=2, excerpt=page[:700], source_ref="c-1")
    out = orch._cited_only("AML/KYC screening logs are kept for 5 years [S1].", [cite], [{"chunk_uid": "c-1", "text": page}])
    assert "5 years (FATF)" in out[0].excerpt and "5 years (FATF)" not in cite.excerpt
