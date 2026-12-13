"""Board v2 engine (P4.2): a LangGraph StateGraph whose waves fan out with Send and merge through reducers.

  plan -> wave 1 gather (Send per agent) -> wave 2 analyse (Send per agent) -> wave 3 compliance
       -> manager memo (+ critic, one targeted correction at most) -> done

State version 2. v1 runs keep their own engine and checkpoints (BOARD_V2=0 restores v1 for new runs).
Progress is written to the run row after every superstep, so the "while working" screen updates live.
"""
from __future__ import annotations

import operator
import time
from typing import Annotated, Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from app.investment.v2 import agents as A
from app.investment.v2 import memo as M
from app.investment.v2 import plan as P

STATE_VERSION = 2


def merge(a: dict | None, b: dict | None) -> dict:
    return {**(a or {}), **(b or {})}


class V2State(TypedDict, total=False):
    engine: str
    state_version: int
    plan: dict
    findings: Annotated[dict, merge]
    progress: Annotated[dict, merge]
    timeline: Annotated[list, operator.add]
    memo: dict
    critique: dict
    status: str
    started: float


class AgentTask(TypedDict):
    agent: str
    findings: dict


def build(ctx: A.Ctx, *, on_event: Callable[..., None] = lambda *a, **k: None, stop: Callable[[], bool] = lambda: False):
    def run_agent(name: str, fn, findings: dict | None):
        on_event(name, "started")
        t0 = time.time()
        try:
            out = fn(ctx) if findings is None else fn(ctx, findings)
        except Exception as exc:                       # an agent failure is a limit line, never a stopped run
            out = A.finding(name, status="failed", summary="This specialist could not finish.",
                            limits=[f"{name}: {type(exc).__name__} — its part of the memo is marked unavailable."],
                            started=time.perf_counter())
        on_event(name, out["status"], elapsed_ms=out["elapsed_ms"], model_calls=out["model_calls"])
        return {"findings": {name: out}, "progress": {name: {"status": out["status"], "elapsed_ms": out["elapsed_ms"], "at": t0}},
                "timeline": [{"agent": name, "status": out["status"], "elapsed_ms": out["elapsed_ms"]}]}

    def plan_node(state: V2State):
        on_event("manager", "planning")
        plan = P.build(ctx.request)
        on_event("manager", "planned", agents=plan["agents"])
        return {"engine": "v2", "state_version": STATE_VERSION, "plan": plan, "status": "running",
                "progress": {"manager": {"status": "planned"}, **{a: {"status": "not_needed"} for a in plan["not_needed"]},
                             **{a: {"status": "waiting"} for a in plan["agents"] if a != "manager"}}}

    def fan(wave: str, target: str):
        def route(state: V2State):
            if stop():
                return "stopped"
            names = next(w["agents"] for w in state["plan"]["waves"] if w["id"] == wave)
            sends = [Send(target, {"agent": n, "findings": state.get("findings") or {}}) for n in names if n != "critic"]
            return sends or [Send(target, {"agent": "_none", "findings": {}})]
        return route

    def gather(task: AgentTask):
        if task["agent"] == "_none":
            return {}
        return run_agent(task["agent"], A.GATHER[task["agent"]], None)

    def analyse(task: AgentTask):
        if task["agent"] == "_none":
            return {}
        return run_agent(task["agent"], A.ANALYSE[task["agent"]], task["findings"])

    def check(task: AgentTask):
        if task["agent"] == "_none":
            return {}
        return run_agent(task["agent"], A.CHECK[task["agent"]], task["findings"])

    def join(state: V2State):
        return {}

    def memo_node(state: V2State):
        from app.skills import governed
        findings = state.get("findings") or {}
        on_event("manager", "writing")
        memo = M.assemble(state["plan"], ctx, findings, governed.ledger())
        on_event("critic", "started")
        remembered=ctx.request.get('_user_profile','')
        memo, review = M.write(memo, findings,**({'user_profile':remembered} if remembered else {}))
        on_event("critic", "approved" if review.get("approved") is not False else "corrected", issues=review.get("issues"))
        # Compliance re-checks the final wording (advice language) deterministically.
        if "compliance" in findings and review.get("advice_language"):
            memo["checks"] = memo["checks"] + [{"rule": "Research view only: no buy/sell instruction or guarantee",
                                                "value": ", ".join(review["advice_language"]), "passed": False, "detail": "Removed from the memo"}]
        status = "completed" if not memo["limits"] else "limited"
        return {"memo": memo, "critique": review, "status": status,
                "progress": {"manager": {"status": "done"}, "critic": {"status": "done", "model_calls": review.get("model_calls")}}}

    def stopped(state: V2State):
        return {"status": "cancelled"}

    g = StateGraph(V2State)
    g.add_node("plan", plan_node)
    g.add_node("gather", gather)
    g.add_node("join1", join)
    g.add_node("analyse", analyse)
    g.add_node("join2", join)
    g.add_node("check", check)
    g.add_node("join3", join)
    g.add_node("memo", memo_node)
    g.add_node("stopped", stopped)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", fan("gather", "gather"), ["gather", "stopped"])
    g.add_edge("gather", "join1")
    g.add_conditional_edges("join1", fan("analyse", "analyse"), ["analyse", "stopped"])
    g.add_edge("analyse", "join2")
    g.add_conditional_edges("join2", fan("check", "check"), ["check", "stopped"])
    g.add_edge("check", "join3")
    g.add_edge("join3", "memo")
    g.add_edge("memo", END)
    g.add_edge("stopped", END)
    return g.compile()


def context(owner: str, run_id: str, request: dict) -> A.Ctx:
    from app.investment.universe import UNIVERSE
    plan = P.build(request)
    u = plan["understood"]
    symbols = u["symbols"]
    return A.Ctx(owner=owner, run_id=run_id, request=request, symbols=symbols,
                 names={s: UNIVERSE[s]["name"] if s in UNIVERSE else s for s in symbols},
                 sectors={s: UNIVERSE[s].get("sector", "Unknown") if s in UNIVERSE else "Unknown" for s in symbols},
                 amount=u["amount"], months=u["months"], risk=u["risk"], documents=u["documents"], funds=u["funds"],
                 monthly=u["monthly"])


def run(owner: str, run_id: str, request: dict, *, on_event=lambda *a, **k: None, on_state=lambda s: None,
        stop=lambda: False) -> dict:
    """Execute one v2 run; returns the final state. on_state(state) is called after every superstep."""
    from app.skills import governed
    token = governed.start_ledger()
    try:
        ctx = context(owner, run_id, request)
        graph = build(ctx, on_event=on_event, stop=stop)
        state: dict[str, Any] = {"started": time.time()}
        for values in graph.stream(state, stream_mode="values", config={"run_name": "findoc-board-v2", "max_concurrency": 6}):
            state = dict(values)
            on_state(public_state(state))
        return public_state(state)
    finally:
        governed.stop_ledger(token)


def public_state(state: dict) -> dict:
    """What the API stores and shows: internal snapshots (full price histories) are dropped."""
    out = dict(state)
    findings = {}
    for name, f in (state.get("findings") or {}).items():
        data = {k: v for k, v in (f.get("data") or {}).items() if not k.startswith("_") and k != "quotes"}
        findings[name] = {**f, "data": data}
    out["findings"] = findings
    out["engine"] = "v2"
    out["state_version"] = STATE_VERSION
    return out
