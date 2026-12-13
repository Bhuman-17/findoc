from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.langfuse_service import score_trace
from app.services.llm_service import llm_service
from app.services.prompts import validator_prompt


@dataclass
class JudgeResult:
    faithfulness: float
    answer_relevance: float
    numeric_confidence: float
    explanation: str = ""
    available: bool = True


def _clamp(value: Any, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def evaluate_numeric_confidence(trace_id: str, deterministic_check: dict[str, Any], has_evidence: bool) -> float:
    if not has_evidence:
        score = 1.0
    else:
        score = 1.0 if deterministic_check.get("verified") else 0.0
    score_trace(trace_id, "numeric_confidence", score, str(deterministic_check))
    return score


def evaluate_answer(
    trace_id: str,
    query: str,
    context: str,
    answer: str,
    deterministic_numeric_check: dict[str, Any],
    has_numeric_evidence: bool,
) -> JudgeResult:
    """Course S9 LLM-as-a-Judge using a structured Langfuse-managed validator prompt.

    JSON output avoids fragile score parsing. If the judge itself is unavailable, FinDoc
    records that fact but does not automatically escalate an otherwise evidenced answer.
    """
    numeric = evaluate_numeric_confidence(trace_id, deterministic_numeric_check, has_numeric_evidence)
    user = (
        f"Question:\n{query}\n\n"
        f"Evidence:\n{context or 'No evidence'}\n\n"
        f"Answer:\n{answer}\n\n"
        "Return ONLY JSON: {\"faithfulness\":0..1,\"relevance\":0..1,"
        "\"numeric_confidence\":0..1,\"unsupported_claims\":[...],\"explanation\":\"...\"}."
    )
    try:
        try:
            obj = llm_service.json(validator_prompt(), user)
        except ValueError:                       # json.JSONDecodeError: the reply was not valid JSON (not a verdict)
            obj = llm_service.json(validator_prompt(), user + "\n\nYour previous reply was not valid JSON. Reply again with "
                                   "the same assessment as valid JSON only (escape quotes inside strings).")
        faith = _clamp(obj.get("faithfulness"))
        relevance = _clamp(obj.get("relevance", obj.get("answer_relevance")))
        note = str(obj.get("explanation") or obj.get("unsupported_claims") or "Structured financial judge")
        score_trace(trace_id, "faithfulness", faith, note)
        score_trace(trace_id, "answer_relevance", relevance, note)
        return JudgeResult(
            faithfulness=faith,
            answer_relevance=relevance,
            numeric_confidence=numeric,
            explanation=note,
            available=True,
        )
    except Exception as exc:
        return JudgeResult(
            faithfulness=0.0,
            answer_relevance=0.0,
            numeric_confidence=numeric,
            explanation=f"LLM judge unavailable: {exc}",
            available=False,
        )
