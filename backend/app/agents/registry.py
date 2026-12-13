"""One registry of FinDoc's 12 agents, shared by chat and the Investment Board (P6.1).

Each agent lists its implementation file, the tools it calls, the governed skills it may invoke
(app.skills.governed) and whether it makes a model call. Chat's specialist names map onto these agents.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    role: str
    file: str
    tools: tuple[str, ...]
    skills: tuple[str, ...]
    model_call: bool
    wave: int                 # Board v2: 0 plan, 1 gather, 2 analyse, 3 check, 4 memo


AGENTS: tuple[Agent, ...] = (
    Agent("manager", "Portfolio Manager", "Plans the work (deterministic) and writes the memo",
          "backend/app/investment/v2/memo.py", ("plan", "write_memo"), ("lumpsum",), True, 0),
    Agent("market", "Market & Technical Analyst", "Prices, rebased performance, momentum, drawdown",
          "backend/app/investment/v2/agents.py", ("live_quote", "weekly_history"), ("weekly-technicals", "historical-tail-risk"), True, 1),
    Agent("fundamental", "Fundamental Analyst", "Growth, margins, debt, valuation from company filings",
          "backend/app/investment/v2/agents.py", ("fundamentals_fast", "report_metrics"), ("statement-ratios", "earnings-quality", "cagr"), True, 1),
    Agent("research", "Financial Research Analyst", "Dated issuer news from trusted publishers",
          "backend/app/investment/v2/news.py", ("web_research",), ("news-intelligence",), True, 1),
    Agent("macro", "Macro & Fixed Income Analyst", "Policy rate, inflation, 10-year G-sec, market backdrop",
          "backend/app/investment/v2/macro.py", ("web_search", "instrument_history"), ("macro-backdrop",), False, 1),
    Agent("mutual_fund", "Mutual Fund & ETF Analyst", "Official NAV and point-to-point returns for named schemes",
          "backend/app/investment/v2/agents.py", ("amfi_nav",), ("fund-nav-returns", "sip"), False, 1),
    Agent("document_quality", "Document Intelligence & Data Quality Analyst", "Reads uploaded reports; checks coverage and units",
          "backend/app/investment/v2/checks.py", ("report_metrics", "report_risks"), ("data-quality-check",), False, 1),
    Agent("risk", "Risk & Stress Analyst", "Volatility, worst fall, correlation, concentration",
          "backend/app/investment/v2/agents.py", ("risk_observation",), ("portfolio-tail-risk", "historical-tail-risk"), True, 2),
    Agent("portfolio", "Portfolio & Allocation Analyst", "Suggested mix under the risk profile's caps",
          "backend/app/investment/v2/agents.py", ("allocations",), ("portfolio-tail-risk",), True, 2),
    Agent("planning", "Financial Planning Analyst", "Outcome range for the amount and horizon; SIP view",
          "backend/app/investment/v2/agents.py", (), ("lumpsum", "sip", "goal_sip", "real_value"), False, 2),
    Agent("compliance", "Compliance & Policy Analyst", "Issuer caps, cash, sector concentration, advice language",
          "backend/app/investment/v2/checks.py", (), ("policy-compliance",), False, 3),
    Agent("critic", "Critic / Quality Reviewer", "Checks every number and claim against the evidence ledger",
          "backend/app/investment/v2/memo.py", ("verify_numbers",), (), True, 3),
)
BY_ID = {a.id: a for a in AGENTS}
assert len(AGENTS) == 12

# Chat's specialists (app.chat.graph.SPECIALISTS) are these agents.
CHAT_SPECIALISTS = {"market_agent": "market", "fund_agent": "mutual_fund", "company_agent": "fundamental",
                    "news_agent": "research", "document_agent": "document_quality", "calculator_agent": "planning",
                    "portfolio_agent": "compliance"}

DETERMINISTIC = tuple(a.id for a in AGENTS if not a.model_call)


def catalog() -> list[dict]:
    return [{"id": a.id, "name": a.name, "role": a.role, "file": a.file, "tools": list(a.tools), "skills": list(a.skills),
             "model_call": a.model_call, "wave": a.wave} for a in AGENTS]


def label(agent_id: str) -> str:
    return BY_ID[agent_id].name if agent_id in BY_ID else agent_id
