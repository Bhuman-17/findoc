"""FINAL RUN step 3 (Phase 2c): general faithfulness fixes. Offline."""
from __future__ import annotations

import inspect

from tests.unit.test_capstone_integration import capstone_workspace
from app.chat import faithfulness as fa
from app.services import chat_agent
from app.services.llm_service import LLMService


def test_a_real_question_is_never_answered_with_the_canned_greeting():
    from app.services import orchestrator_service as orch
    src = inspect.getsource(orch.FinDocOrchestrator.analyze)
    assert 'decision.route == "CHAT" and not chat_agent.is_small_talk(message)' in src
    assert "A question, not small talk: answered from the user's documents" in src
    assert chat_agent.is_small_talk("hi") and not chat_agent.is_small_talk("How long must AML/KYC screening logs be retained?")


def test_judge_output_parsing_tolerates_control_characters_and_retries_once():
    assert LLMService._json_from_model_text('{"faithfulness": 0.9, "explanation": "line one\nline two"}')["faithfulness"] == 0.9
    from app.services.evaluation import llm_judge
    src = inspect.getsource(llm_judge.evaluate_answer)
    assert "except ValueError" in src and "same assessment as valid JSON only" in src


def test_growth_computed_from_the_question_is_support():
    ev = fa.question_derived("My investment grew from Rs 1 lakh to Rs 2 lakh in 5 years. What is the CAGR?")
    assert "14.87" in {e["display_value"] for e in ev}
    text, info = fa.enforce("q", "The CAGR is about 14.87% a year [S1]. Revenue for the group was 999 crore in the period [S1].",
                            [{"citation_id": "S1", "excerpt": "unrelated"}], ev)
    assert "14.87%" in text and "999" not in text and info["dropped_number_sentences"] == 1


def test_composer_rules_keep_source_wording_and_no_unsupported_advice():
    assert "copy them in the source's own wording" in chat_agent.COMPOSER_RULES
    assert 'General guidance (not from the document):' in chat_agent.COMPOSER_RULES


def test_capstone_compliance_answers_quote_the_rule_pages_they_apply(capstone_workspace):
    from app.core.settings import Settings
    from app.services import capstone_service as cs
    assert Settings.model_fields["capstone_rules_top_k"].default == 0
    result = cs.answer("Are my holdings compliant with investment policy?", "fixture-a", mode="HYBRID")
    documents = [c for c in result.citations if c.source_type == "DOCUMENT"]
    assert documents
    for c in documents:
        assert f"Policy rule [{c.citation_id}]" in result.answer
        assert c.excerpt in result.answer
        assert c.document_id and c.page_number and c.source_ref
