"""v1.2 fix 6 (controlled try): fewer composer passages for a simple single-fact question; everything else unchanged."""
from app.core.settings import settings
from app.services import rag_service as rs


def test_simple_single_fact_questions_are_detected_by_wording():
    for q in ("How long must AML/KYC screening logs be retained?", "What capital conservation buffer does Basel III require?",
              "Who is the MD & CEO of Tata Consumer Products?", "What was the EBITDA margin in FY2025?"):
        assert rs.is_simple_fact(q), q


def test_multi_part_comparative_and_explanatory_questions_are_not_simple():
    for q in ("What Emerging Markets allocation limit, risk flag score and monitoring frequency are specified?",
              "Who must approve investment decisions between $10M and $50M, and within what SLA?",
              "Compare portfolio holdings with the single-issuer limits in the investment policy.",
              "Explain the conflicting single-issuer and single-asset portfolio policy limits.",
              "Why did net profit fall?", "Summarise the risks in this report.",
              "What is the revenue? What is the profit?", ""):
        assert not rs.is_simple_fact(q), q


def test_passage_count_and_off_switch(monkeypatch):
    monkeypatch.setattr(settings, "retrieval_simple_fact_top_k", 3)
    monkeypatch.setattr(settings, "retrieval_answer_top_k", 6)
    assert rs.answer_top_k("How long must AML/KYC screening logs be retained?") == 3
    assert rs.answer_top_k("Explain the conflicting single-issuer and single-asset limits.") == 6
    monkeypatch.setattr(settings, "retrieval_simple_fact_top_k", 0)          # revert switch
    assert rs.answer_top_k("How long must AML/KYC screening logs be retained?") == 6


def test_explicit_top_k_callers_unchanged(monkeypatch):
    seen = {}
    class Fake:
        def retrieve(self, query, top_k=None, **kw):
            seen["k"] = top_k
            return []
    svc = rs.RAGService.__new__(rs.RAGService)
    svc.retriever = Fake()
    monkeypatch.setattr(settings, "retrieval_simple_fact_top_k", 3)
    svc.retrieve("How long must AML/KYC screening logs be retained?", top_k=5)
    assert seen["k"] == 5
    svc.retrieve("How long must AML/KYC screening logs be retained?")
    assert seen["k"] == 3
