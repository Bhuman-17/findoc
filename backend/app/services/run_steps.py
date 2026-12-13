"""How an answer was worked out (v1.1, mentor M-05 / M-07 / M-09), built ONLY from the real run state.

`steps(audit, ...)` turns the request's audit (route decision, plan, retrieval, specialists, critic, verification,
company boundary, memory) into an ordered list of steps; `guardrails(...)` lists every input/output guardrail decision
with pass/block and the reason. No reasoning text is generated: every line comes from a recorded value.

`to_langfuse(trace, ...)` writes them under the request's trace as nested observations (guardrails as `guardrail`
observations, retrieval as `retriever`, specialists as `agent`/`tool`) and one score per guardrail
(`guardrail:<name>` = 1 pass / 0 blocked or corrected). It also sets the trace's session id (= conversation id) and a
hashed user id. Telemetry never blocks or changes the answer.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

INPUT_GUARDS = ("prompt_injection", "pii_input", "scope", "rate_limit", "upload_validation")
OUTPUT_GUARDS = ("number_grounding", "citation_check", "unsupported_sentences", "pii_output", "company_boundary", "disclaimer")


def _pages(citations: list) -> list[str]:
    out = []
    for c in citations or []:
        get = c.get if isinstance(c, dict) else (lambda k, d=None, _c=c: getattr(_c, k, d))
        if get("source_type") == "DOCUMENT":
            label = f"{(get('title') or 'document')[:40]} p{get('page_number') or '?'}"
            if label not in out:
                out.append(label)
    return out[:6]


def guardrails(audit: dict, *, guard: Any = None, answer: str = "") -> list[dict]:
    """Input and output guardrail decisions recorded for this answer."""
    out: list[dict] = []
    if guard is not None:
        allowed, sanitized = bool(getattr(guard, "allowed", True)), bool(getattr(guard, "sanitized", False))
        reason = str(getattr(guard, "reason", "") or "")
        injection = "inject" in reason.lower() or "instruction" in reason.lower() or "system prompt" in reason.lower()
        out.append({"stage": "input", "name": "prompt_injection", "passed": not (injection and not allowed),
                    "reason": reason if injection else "no instruction override found"})
        out.append({"stage": "input", "name": "scope", "passed": allowed or injection,
                    "reason": reason if not allowed and not injection else "finance question in scope"})
        if sanitized:
            out.append({"stage": "input", "name": "pii_input", "passed": False, "reason": "sensitive details removed before use"})
    num = audit.get("numeric_verification") or {}
    if num:
        bad = num.get("unsupported_numbers") or []
        out.append({"stage": "output", "name": "number_grounding", "passed": not bad,
                    "reason": f"unsupported numbers {bad[:5]}" if bad else f"{len(num.get('checked_numbers') or [])} numbers found in sources"})
    cit = audit.get("citation_verification") or {}
    if cit:
        out.append({"stage": "output", "name": "citation_check", "passed": bool(cit.get("verified", True)),
                    "reason": f"cited {', '.join(cit.get('used') or []) or 'no document labels needed'}"})
    review = ((audit.get("agent") or {}).get("critic") or {})
    def _count(v) -> int:                 # the research graph stores a count, other paths a list (Codex review #1)
        if isinstance(v, (list, tuple, set)):
            return len(v)
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0
    sc = audit.get("sentence_check") or {}
    dropped = _count(review.get("dropped_sentences")) + _count(sc.get("dropped_number_sentences")) \
        + _count(sc.get("dropped_unsupported_sentences"))
    if review or audit.get("sentence_check"):
        out.append({"stage": "output", "name": "unsupported_sentences", "passed": dropped == 0,
                    "reason": f"{dropped} unsupported sentence(s) removed" if dropped else "every sentence supported"})
    pii = audit.get("pii_notes") or []
    out.append({"stage": "output", "name": "pii_output", "passed": not pii, "reason": "; ".join(map(str, pii))[:200] or "no personal data in the answer"})
    cb = audit.get("company_boundary")
    if cb:
        out.append({"stage": "output", "name": "company_boundary", "passed": bool(cb.get("passed", True)),
                    "reason": (f"replaced {', '.join(cb.get('replaced') or [])} with {cb.get('company')}" if cb.get("replaced")
                               else f"only {cb.get('company')} named")})
    if audit.get("handoff_triggered"):
        out.append({"stage": "output", "name": "human_review", "passed": False, "reason": "escalated for human review"})
    return out


def steps(audit: dict, *, citations: Optional[list] = None, guard_list: Optional[list] = None) -> list[dict]:
    """Ordered steps of this run (plan -> sources -> specialists -> compose -> checks -> memory)."""
    out: list[dict] = []
    mem = audit.get("memory") or {}
    if mem.get("source") and mem.get("source") != "none":
        out.append({"kind": "memory", "title": "Loaded this chat's memory",
                    "detail": f"{mem.get('buffer_turns', 0)} recent turns from the {mem['source']}"
                              + (", short reply executed the earlier offer" if mem.get("offer_accepted") else "")})
    front = audit.get("front_door") or {}
    out.append({"kind": "plan", "title": "Chose how to answer",
                "detail": f"{audit.get('route_reason') or front.get('reason') or 'routed'}"
                          + (f" · tools: {', '.join(t for t in front.get('tools') or [] if t)}" if front.get("tools") else "")})
    scope = audit.get("scope_labels") or []
    if scope:
        out.append({"kind": "scope", "title": "Used your report" + ("s" if len(scope) > 1 else ""), "detail": ", ".join(scope[:4])})
    pages = _pages(citations or [])
    if pages:
        out.append({"kind": "retrieval", "title": "Read the most relevant pages", "detail": ", ".join(pages)})
    agent = audit.get("agent") or {}
    if agent.get("specialists"):
        out.append({"kind": "agents", "title": "Specialists worked in parallel", "detail": ", ".join(agent["specialists"])})
    if audit.get("financial_context", {}).get("metric_ids"):
        out.append({"kind": "calc", "title": "Calculated in code", "detail": ", ".join(audit["financial_context"]["metric_ids"])})
    critic = agent.get("critic") or {}
    if critic:
        out.append({"kind": "critic", "title": "Critic reviewed the draft",
                    "detail": ("revised once" if critic.get("revised") else "no rewrite needed")
                              + (f" · {len(critic.get('issues') or [])} issue(s) found" if critic.get("issues") else "")})
    checks = guard_list if guard_list is not None else guardrails(audit)
    passed = [g["name"].replace("_", " ") for g in checks if g["passed"]]
    flagged = [f"{g['name'].replace('_', ' ')} ({g['reason']})" for g in checks if not g["passed"]]
    out.append({"kind": "checks", "title": f"Checks passed: {len(passed)} of {len(checks)}",
                "detail": ("; ".join(flagged) if flagged else ", ".join(passed))[:400]})
    return out


def _user_key(sub: Optional[str]) -> str:
    return "user-" + hashlib.sha256((sub or "").encode()).hexdigest()[:12]


def to_langfuse(trace: Any, *, step_list: list[dict], guard_list: list[dict], conversation_id: Optional[str],
                user_sub: Optional[str]) -> None:
    span = getattr(trace, "span", None)
    if span is None:
        return
    try:
        if hasattr(span, "update_trace"):
            span.update_trace(session_id=conversation_id or None, user_id=_user_key(user_sub), tags=["findoc", "v1.1"])
    except Exception as exc:
        logger.debug("trace attributes skipped: %s", exc)
    kinds = {"retrieval": "retriever", "agents": "agent", "calc": "tool", "critic": "evaluator", "plan": "chain",
             "memory": "span", "scope": "span", "checks": "span"}
    for step in step_list:
        try:
            child = span.start_observation(name=f"step:{step['kind']}", as_type=kinds.get(step["kind"], "span"),
                                           input={"title": step["title"]}, output={"detail": step["detail"]})
            child.end()
        except Exception:
            try:
                child = span.start_observation(name=f"step:{step['kind']}", as_type="span", output=step)
                child.end()
            except Exception as exc:
                logger.debug("step span skipped: %s", exc)
    from app.services.langfuse_service import score_trace
    for g in guard_list:
        try:
            child = span.start_observation(name=f"guardrail:{g['name']}", as_type="guardrail",
                                           input={"stage": g["stage"]}, output={"passed": g["passed"], "reason": g["reason"]},
                                           level="DEFAULT" if g["passed"] else "WARNING")
            child.end()
        except Exception:
            pass
        score_trace(trace.trace_id, f"guardrail:{g['name']}", 1.0 if g["passed"] else 0.0, g["reason"][:300])
