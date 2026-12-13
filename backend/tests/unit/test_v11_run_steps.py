"""v1.1 M-05/M-07/M-09: guardrail decisions and run steps come from recorded values and reach Langfuse as nested
observations + scores. No network: a fake span records what would be sent."""
from types import SimpleNamespace

from app.services import run_steps

AUDIT = {
    "route_reason": "Manager agent: documents", "front_door": {"route": "research", "tools": ["search_documents"]},
    "scope_labels": ["Banyan Consumer Limited Results FY25"],
    "agent": {"specialists": ["document_agent"], "critic": {"ok": True, "revised": False, "issues": [], "dropped_sentences": ["x"]}},
    "numeric_verification": {"verified": False, "checked_numbers": [368, 431, 999], "unsupported_numbers": [999]},
    "citation_verification": {"verified": True, "used": ["S1"]},
    "pii_notes": [], "company_boundary": {"company": "Banyan Consumer Limited", "replaced": ["Aster Foods Limited"], "passed": False},
    "memory": {"source": "checkpoint", "buffer_turns": 3, "offer_accepted": True},
    "financial_context": {"metric_ids": ["net_income"]},
}
CITES = [{"source_type": "DOCUMENT", "title": "Banyan_Consumer_FY2025_Results.pdf", "page_number": 1}]


class Span:
    def __init__(self, log):
        self.log = log

    def start_observation(self, **kw):
        self.log.append(kw)
        return SimpleNamespace(end=lambda: None)

    def update_trace(self, **kw):
        self.log.append({"trace": kw})


def test_guardrails_report_each_input_and_output_decision():
    guard = SimpleNamespace(allowed=True, sanitized=False, reason="")
    g = {x["name"]: x for x in run_steps.guardrails(AUDIT, guard=guard)}
    assert g["prompt_injection"]["passed"] and g["scope"]["passed"] and g["citation_check"]["passed"]
    assert not g["number_grounding"]["passed"] and "999" in g["number_grounding"]["reason"]
    assert not g["company_boundary"]["passed"] and "Aster Foods Limited" in g["company_boundary"]["reason"]
    assert not g["unsupported_sentences"]["passed"] and g["pii_output"]["passed"]


def test_blocked_injection_is_a_failed_injection_guardrail():
    guard = SimpleNamespace(allowed=False, sanitized=False, reason="Prompt injection: instruction override")
    g = {x["name"]: x for x in run_steps.guardrails({}, guard=guard)}
    assert not g["prompt_injection"]["passed"]


def test_steps_come_from_recorded_values_only():
    s = run_steps.steps(AUDIT, citations=CITES)
    kinds = [x["kind"] for x in s]
    assert kinds == ["memory", "plan", "scope", "retrieval", "agents", "calc", "critic", "checks"]
    assert "Banyan_Consumer_FY2025_Results.pdf p1" in s[3]["detail"] and "document_agent" in s[4]["detail"]
    assert "short reply executed the earlier offer" in s[0]["detail"]
    assert s[-1]["title"].startswith("Checks passed:")


def test_langfuse_gets_nested_steps_guardrails_scores_session_and_hashed_user(monkeypatch):
    log, scores = [], []
    from app.services import langfuse_service
    monkeypatch.setattr(langfuse_service, "score_trace", lambda tid, name, value, comment=None: scores.append((name, value)))
    trace = SimpleNamespace(span=Span(log), trace_id="t1")
    guard_list = run_steps.guardrails(AUDIT, guard=SimpleNamespace(allowed=True, sanitized=False, reason=""))
    run_steps.to_langfuse(trace, step_list=run_steps.steps(AUDIT, citations=CITES), guard_list=guard_list,
                          conversation_id="conv-9", user_sub="auth0|alice")
    meta = next(x["trace"] for x in log if "trace" in x)
    assert meta["session_id"] == "conv-9" and meta["user_id"].startswith("user-") and "alice" not in meta["user_id"]
    names = [x.get("name") for x in log if "name" in x]
    assert "step:retrieval" in names and "guardrail:company_boundary" in names
    assert next(x for x in log if x.get("name") == "step:retrieval")["as_type"] == "retriever"
    assert next(x for x in log if x.get("name") == "guardrail:number_grounding")["as_type"] == "guardrail"
    assert ("guardrail:company_boundary", 0.0) in scores and ("guardrail:citation_check", 1.0) in scores


def test_no_span_means_no_telemetry_and_no_error():
    run_steps.to_langfuse(SimpleNamespace(span=None, trace_id="x"), step_list=[], guard_list=[], conversation_id=None, user_sub=None)
