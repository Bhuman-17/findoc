"""LangGraph flows for Ask FinDoc.

front_door:  START -> plan -> {general | research | documents | board} -> END
    plan      one LangChain tool-calling step (router.decide) picks the route
              and, for research, the data tools.
research:    START -> dispatch -> [specialist agents in parallel] -> collect
                    -> compose -> critic -> (revise) -> END
    dispatch  the supervisor: hands each planned tool call to its specialist
              (LangGraph Send fan-out): market, fund, company, news, documents,
              calculator. Specialists run authorized callables from the
              orchestrator; failures become limitations.
    collect   labels sources/evidence in plan order ([S1], [W1], [M1], ...).
    compose   the cited answer, streamed as a draft.
    critic    deterministic review (labels exist, numbers grounded, plain
              language); ONE revision call only when it finds a problem.
    The orchestrator's verification, sanitization and escalation still run after.

Both graphs are compiled once. State holds plain values plus the request's
authorized tool callables (no checkpointer, so nothing is persisted here).
"""
from __future__ import annotations

import asyncio
import operator
import time
from typing import Annotated, Any, Optional, TypedDict

from app.services import chat_agent
from app.services.chat_agent import AgentContext, AgentPlan, AgentResult


class FrontDoorState(TypedDict, total=False):
    message: str
    history: list
    document_labels: list
    allow_board: bool
    document_ids: list
    active_document_scope: bool
    user_profile: str
    decision: Any
    route: str


class ResearchState(TypedDict, total=False):
    question: str
    plan: AgentPlan
    ctx: AgentContext
    on_text: Any
    revise: bool
    started: float                               # perf_counter at research start (revise time budget)
    outcomes: Annotated[list, operator.add]     # (index, raw result) from specialists
    result: AgentResult
    answer: str
    review: dict
    work: list


class SpecialistTask(TypedDict, total=False):
    work: list            # [(plan index, PlanCall)]
    ctx: Any


# Specialist agents and the tools each one owns.
SPECIALISTS = {
    "market_agent": ("market_data",),
    "fund_agent": ("fund_data",),
    "company_agent": ("company_research",),
    "news_agent": ("web_search",),
    "document_agent": ("documents", "document_metrics"),
    "calculator_agent": ("calculator",),
    "portfolio_agent": ("portfolio_review",),
}
_OWNER = {tool: agent for agent, tools in SPECIALISTS.items() for tool in tools}


def _plan(state: FrontDoorState) -> FrontDoorState:
    from app.chat.router import decide
    decision = decide(state["message"], history=state.get("history"), document_labels=state.get("document_labels") or [],
                      allow_board=state.get("allow_board", True), document_ids=state.get("document_ids"),
                      active_document_scope=state.get("active_document_scope", False),
                      **({'user_profile':state['user_profile']} if state.get('user_profile') else {}))
    return {"decision": decision, "route": decision.route if decision else "legacy"}


def _route(state: FrontDoorState) -> str:
    return state.get("route") or "legacy"


def _mark(name: str):
    def node(state: FrontDoorState) -> FrontDoorState:
        return {"route": name}
    return node


def _dispatch(state: ResearchState) -> ResearchState:
    calls = state["plan"].calls
    if calls:
        state["ctx"].emit("searching", " · ".join(dict.fromkeys(chat_agent._STATUS.get(c.tool, "Working") for c in calls)))
    return {}


def _assign(state: ResearchState):
    """Supervisor routing: one Send per specialist that has work."""
    from langgraph.types import Send
    groups: dict[str, list] = {}
    for i, call in enumerate(state["plan"].calls):
        groups.setdefault(_OWNER.get(call.tool, "news_agent"), []).append((i, call))
    if not groups:
        return "collect"
    return [Send(agent, {"work": work, "ctx": state["ctx"]}) for agent, work in groups.items()]


def _specialist(name: str):
    async def node(task: SpecialistTask) -> ResearchState:
        work = task["work"]
        results = await chat_agent.run_calls([c for _, c in work], task["ctx"])
        return {"outcomes": [(i, r) for (i, _), r in zip(work, results)]}
    node.__name__ = name
    return node


def _collect(state: ResearchState) -> ResearchState:
    calls = state["plan"].calls
    by_index = dict(state.get("outcomes") or [])
    results = [by_index.get(i, RuntimeError("specialist did not report")) for i in range(len(calls))]
    return {"result": chat_agent.collect(calls, results)}


async def _compose(state: ResearchState) -> ResearchState:
    state["ctx"].emit("thinking", "Writing the answer from the retrieved sources")
    answer = await asyncio.to_thread(chat_agent.compose, state["question"], state["result"], on_text=state.get("on_text"))
    return {"answer": answer}


def _critic(state: ResearchState) -> ResearchState:
    from app.chat import critic
    result = state["result"]
    answer = state["answer"]
    if not result.sources and not result.evidence:
        found = {"ok": True, "issues": [], "skipped": "conversational answer, no sources"}
    else:
        from app.chat import faithfulness
        remapped = critic.cite_uncited_figures(critic.remap_evidence_labels(answer, result), result)
        remapped = faithfulness.fix_attribution(state["question"], remapped, result)      # 2.4: number -> its source
        if remapped != answer:
            answer = remapped
        found = critic.review(state["question"], answer, result)
        if found.get("unknown_labels"):
            # Fixed by code, no model call: drop citation tokens that point at no source.
            stripped = critic.strip_unknown_labels(answer, found["unknown_labels"])
            again = critic.review(state["question"], stripped, result)
            found = {**again, "stripped_labels": found["unknown_labels"]}
            answer = stripped
    result.review = {**found, "revised": False}
    return {"review": found, "answer": answer}


def _after_critic(state: ResearchState) -> str:
    if not state.get("revise", True) or (state.get("review") or {}).get("ok", True):
        return "done"
    from app.core.settings import settings
    elapsed = time.perf_counter() - state.get("started", time.perf_counter())
    if not (state.get("review") or {}).get("ungrounded"):
        return "done"          # only invented numbers justify a model rewrite; labels are fixed in code above
    if elapsed > settings.chat_critic_revise_budget_s:
        # Too slow already (live eval: rewrites pushed news answers past 25 s): keep the draft,
        # record the findings; the orchestrator's verification still runs.
        state["result"].review = {**state["result"].review, "revise_skipped": f"time budget ({elapsed:.1f} s)"}
        return "done"
    return "revise"


async def _revise(state: ResearchState) -> ResearchState:
    from app.chat import critic
    state["ctx"].emit("checking", "Critic found issues; revising the answer")
    issues = (state.get("review") or {}).get("issues") or []
    answer = await asyncio.to_thread(critic.revise, state["question"], state["answer"], state["result"], issues)
    after = critic.review(state["question"], answer, state["result"])
    state["result"].review = {**state["result"].review, "revised": answer != state["answer"], "after_revision": after}
    return {"answer": answer}


_FRONT = None
_RESEARCH = None


def front_door_graph():
    global _FRONT
    if _FRONT is None:
        from langgraph.graph import END, START, StateGraph
        g = StateGraph(FrontDoorState)
        g.add_node("plan", _plan)
        for name in ("general", "research", "documents", "board", "legacy"):
            g.add_node(name, _mark(name))
            g.add_edge(name, END)
        g.add_edge(START, "plan")
        g.add_conditional_edges("plan", _route, {n: n for n in ("general", "research", "documents", "board", "legacy")})
        _FRONT = g.compile()
    return _FRONT


def research_graph():
    global _RESEARCH
    if _RESEARCH is None:
        from langgraph.graph import END, START, StateGraph
        g = StateGraph(ResearchState)
        g.add_node("dispatch", _dispatch)
        for name in SPECIALISTS:
            g.add_node(name, _specialist(name))
            g.add_edge(name, "collect")
        g.add_node("collect", _collect)
        g.add_node("compose", _compose)
        g.add_node("critic", _critic)
        g.add_node("revise", _revise)
        g.add_edge(START, "dispatch")
        g.add_conditional_edges("dispatch", _assign, [*SPECIALISTS, "collect"])
        g.add_edge("collect", "compose")
        g.add_edge("compose", "critic")
        g.add_conditional_edges("critic", _after_critic, {"revise": "revise", "done": END})
        g.add_edge("revise", END)
        _RESEARCH = g.compile()
    return _RESEARCH


async def front_door(message: str, *, history: Optional[list] = None, document_labels: Optional[list] = None,
                     allow_board: bool = True, document_ids=None, active_document_scope=False, user_profile=''):
    """Route one question. Returns router.Decision, or None for the legacy path."""
    out = await front_door_graph().ainvoke({"message": message, "history": history or [], "document_labels": document_labels or [],
                                            "allow_board": allow_board, "document_ids": document_ids or [],
                                            "active_document_scope": active_document_scope,"user_profile":user_profile}, config={"run_name": "findoc-front-door"})
    return out.get("decision") if out.get("route") != "legacy" else None


async def research(question: str, plan: AgentPlan, ctx: AgentContext, *, on_text=None,
                   revise: Optional[bool] = None) -> tuple[AgentResult, str]:
    if plan.calls and all(c.tool == "calculator" for c in plan.calls):
        from app.finance import calculators
        values = [calculators.run(c.params) for c in plan.calls]
        result = chat_agent.collect(plan.calls, list(zip(plan.calls, values)))
        answer = "\n\n".join(s["excerpt"] + f" [{s['citation_id']}]" for s in result.sources)
        if not answer:
            answer = " ".join(result.notes)
        if on_text:
            on_text(answer)
        return result, answer
    from app.core.settings import settings
    allow = settings.chat_critic_revise if revise is None else revise
    out = await research_graph().ainvoke({"question": question, "plan": plan, "ctx": ctx, "on_text": on_text,
                                          "revise": bool(allow), "outcomes": [], "started": time.perf_counter()},
                                         config={"run_name": "findoc-research"})
    result, answer = out["result"], out["answer"]
    if result.sources or result.evidence:
        # 2.4: after the one revision (or when it was skipped for time), a sentence whose number is in no source is
        # left out with a plain note, so an invented figure never reaches the user.
        from app.chat import faithfulness
        kept, dropped = faithfulness.drop_ungrounded(question, answer, result)
        if dropped:
            answer = kept
            result.review = {**(getattr(result, "review", None) or {}), "dropped_sentences": dropped}
    return result, answer
