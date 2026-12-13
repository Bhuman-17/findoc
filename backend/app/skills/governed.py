"""The 21 governed financial skills (P6.2): 6 reviewed analytics skills plus 15 registered in release 12.

Agents call skills for all arithmetic, through `invoke`, which validates inputs, records the call in the
current run's ledger (skills_used) and returns the exact output with its formula. No skill calls a model.

  Existing (app.skills.registry): weekly-technicals, historical-tail-risk, statement-ratios,
      earnings-quality, assumption-dcf, portfolio-tail-risk
  New calculators (app.finance.calculators): sip, lumpsum, emi, cagr, goal_sip, real_value, fd, rd, ppf,
      capital_gains
  New analysis skills: policy-compliance, fund-nav-returns, macro-backdrop, data-quality-check,
      news-intelligence
"""
from __future__ import annotations

import hashlib
import json
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Callable

VERSION = "1.0.0"
_LEDGER: ContextVar[list | None] = ContextVar("findoc_skill_ledger", default=None)


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    kind: str                     # reviewed | calculator | analysis
    agents: tuple[str, ...]
    description: str
    run: Callable[..., dict] | None = field(default=None, compare=False)


def _calc(kind: str):
    def run(**params) -> dict:
        from app.finance import calculators
        return calculators.run({"kind": kind, **params})
    return run


def _policy(**inputs) -> dict:
    from app.investment.v2 import checks
    return checks.policy_compliance(**inputs)


def _fund(**inputs) -> dict:
    from app.data.mutual_funds import fund_data
    return fund_data(inputs["query"])


def _macro(**inputs) -> dict:
    from app.investment.v2 import macro
    return macro.backdrop()


def _dq(**inputs) -> dict:
    from app.investment.v2 import checks
    return checks.data_quality(**inputs)


def _news(**inputs) -> dict:
    from app.investment.v2 import news
    return news.collect(inputs["symbols"], fresh=inputs.get("fresh", False))


_REVIEWED = {
    "weekly-technicals": ("Weekly technical analysis", ("market", "risk")),
    "historical-tail-risk": ("Historical weekly tail risk", ("market", "risk")),
    "statement-ratios": ("Evidence-backed statement ratios", ("fundamental",)),
    "earnings-quality": ("Cash-backed earnings observations", ("fundamental",)),
    "assumption-dcf": ("Explicit-assumption FCFF valuation", ("fundamental", "planning")),
    "portfolio-tail-risk": ("Aligned historical portfolio risk", ("risk", "portfolio")),
}
_CALCS = {
    "sip": "Monthly SIP future value", "lumpsum": "Lump-sum growth", "emi": "Loan EMI", "cagr": "Compound annual growth rate",
    "goal_sip": "Monthly SIP needed for a goal", "real_value": "Inflation-adjusted value", "fd": "Fixed deposit maturity",
    "rd": "Recurring deposit maturity", "ppf": "PPF maturity", "capital_gains": "India capital-gains tax",
}

SKILLS: dict[str, Skill] = {}
for _id, (_name, _agents) in _REVIEWED.items():
    SKILLS[_id] = Skill(_id, _name, "reviewed", _agents, "Reviewed analytics skill (app.skills.registry).")
for _id, _name in _CALCS.items():
    SKILLS[_id] = Skill(_id, _name, "calculator", ("planning", "fundamental", "mutual_fund"), "Deterministic calculator (app.finance.calculators).", _calc(_id))
SKILLS["policy-compliance"] = Skill("policy-compliance", "Policy compliance check", "analysis", ("compliance",),
                                    "Issuer caps, cash target, sector concentration and advice-language checks.", _policy)
SKILLS["fund-nav-returns"] = Skill("fund-nav-returns", "Mutual fund NAV and returns", "analysis", ("mutual_fund",),
                                   "Official AMFI NAV with point-to-point 1/3/5-year returns.", _fund)
SKILLS["macro-backdrop"] = Skill("macro-backdrop", "Macro backdrop", "analysis", ("macro",),
                                 "Dated policy rate, inflation, bond yield and market indicators.", _macro)
SKILLS["data-quality-check"] = Skill("data-quality-check", "Data quality check", "analysis", ("document_quality",),
                                     "Source coverage, missing figures and unit/scope consistency.", _dq)
SKILLS["news-intelligence"] = Skill("news-intelligence", "News intelligence", "analysis", ("research",),
                                    "Dated issuer news from trusted publishers, deduplicated.", _news)
def _chart(**inputs) -> dict:
    from app.skills import chart_builder
    return chart_builder.skill(**inputs)


SKILLS["chart-builder"] = Skill("chart-builder", "Chart builder", "analysis", ("document_quality", "fundamental"),
                                "Chart spec from the report's stored table rows; values copied, never estimated (3.1).", _chart)
assert len(SKILLS) == 22


def catalog() -> list[dict]:
    return [{"id": s.id, "name": s.name, "kind": s.kind, "agents": list(s.agents), "description": s.description,
             "version": VERSION} for s in SKILLS.values()]


def start_ledger() -> object:
    return _LEDGER.set([])


def ledger() -> list[dict]:
    return list(_LEDGER.get() or [])


def stop_ledger(token) -> None:
    _LEDGER.reset(token)


def record(skill_id: str, agent: str, *, ok: bool, elapsed_ms: float, fingerprint: str = "") -> None:
    rows = _LEDGER.get()
    if rows is not None:
        rows.append({"skill": skill_id, "agent": agent, "ok": ok, "elapsed_ms": round(elapsed_ms, 1), "input": fingerprint})


def invoke(skill_id: str, *, agent: str, **inputs: Any) -> dict:
    """Run one governed skill for an agent. Unknown skills and agents outside the skill's roles are refused."""
    skill = SKILLS.get(skill_id)
    if skill is None or skill.run is None:
        raise ValueError(f"Unknown or non-invocable skill: {skill_id}")
    if agent not in skill.agents and agent not in ("manager", "critic"):
        raise PermissionError(f"Agent {agent} may not call {skill_id}")
    fingerprint = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()[:16]
    started = time.perf_counter()
    try:
        out = skill.run(**inputs)
    except Exception:
        record(skill_id, agent, ok=False, elapsed_ms=(time.perf_counter() - started) * 1000, fingerprint=fingerprint)
        raise
    ok = bool(out.get("available", True)) if isinstance(out, dict) else False
    record(skill_id, agent, ok=ok, elapsed_ms=(time.perf_counter() - started) * 1000, fingerprint=fingerprint)
    return {**(out if isinstance(out, dict) else {"value": out}), "skill_id": skill_id, "skill_version": VERSION}


def note_reviewed(skill_id: str, agent: str) -> None:
    """Reviewed skills run inside existing tools (market history, statements); record that they were used."""
    if skill_id in SKILLS:
        record(skill_id, agent, ok=True, elapsed_ms=0.0)
