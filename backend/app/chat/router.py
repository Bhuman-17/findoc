"""Front-door routing and planning in ONE LangChain tool-calling step.

GPT-5.4-mini sees two kinds of LangChain tools and calls whichever fit:
- route tools: answer_directly (general finance knowledge), use_my_documents
  (the tested document path), investment_board (a real investment decision);
- data tools: search_documents, document_metrics, market_data, fund_data,
  company_research, web_search (they become the research plan).

What it calls decides the route; application code then validates every call
(allowed tools, supported symbols, document availability, tool budget) and
adds deterministic rules (quarterly questions -> dated web search; fund
expense ratio / holdings -> factsheet search). The model never chooses URLs,
SQL, credentials or another user's documents.
"""
from __future__ import annotations
import re

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.core.settings import settings
from app.services.chat_agent import (AgentPlan, PlanCall, finalize_calls, is_small_talk, live_fallback_calls, portfolio_rule,
                                     with_followup_context)

logger = logging.getLogger(__name__)


# ---- LangChain tools (pydantic schemas: class name = tool name, docstring = description)

class small_talk(BaseModel):
    """Only greeting, thanks, goodbye or social small talk with no real financial question."""
    pass


class answer_directly(BaseModel):
    """General finance knowledge that needs no live data and no documents: definitions, concepts, how instruments or ratios work, investing basics, tax or product mechanics explained generally. Example: 'What is investment?', 'How does a SIP work?', 'Explain P/E ratio'."""
    topic: str = Field(description="The concept to explain, in a few words.")


class use_my_documents(BaseModel):
    """The question is only about the user's own uploaded reports or statements (their figures, risks, notes, pages) and needs nothing public. Example: 'What are the key risks in my report?'."""
    question: str = Field(description="The question to answer from the user's documents.")


class investment_board(BaseModel):
    """A real investment decision or strategy that needs the multi-agent Investment Board: whether/how much to buy, sell, hold or allocate, building or rebalancing a portfolio, a horizon- or risk-based plan. Example: 'Should I invest 10 lakh in banks or IT for 5 years?'. Not for plain facts, prices, comparisons, news, calculations such as SIP or EMI, or reviewing an existing portfolio against policies (use review_portfolio)."""
    objective: str = Field(description="The investment decision in one sentence.")


class search_documents(BaseModel):
    """Search the user's uploaded documents for passages (narrative, risks, notes). Use together with public tools when a question mixes the user's documents with public data."""
    query: str


class document_metrics(BaseModel):
    """Exact reported figures (revenue, profit, margins, ratios, growth) from the user's uploaded documents."""
    query: str


class market_data(BaseModel):
    """Live or latest value of ONE item: a share/stock/ETF price for any listed company (query 'share price of <company or ticker>'; names are resolved to the exchange listing), an FX pair ('USD to INR'), gold price, or a macro indicator ('inflation in India'). One call per security."""
    query: str


class fund_data(BaseModel):
    """An Indian mutual fund scheme's official latest NAV (AMFI) and 1/3/5-year returns computed from NAV history. Query = scheme name, e.g. 'Parag Parikh Flexi Cap Direct Growth'. One call per scheme."""
    query: str


class company_research(BaseModel):
    """Official statements, verified multi-year (annual) history and technicals for supported listed companies only (symbols listed in the instructions). Not for the latest quarter or news: add web_search for those."""
    query: str
    symbols: list[str] = Field(default_factory=list, max_length=4)


class web_search(BaseModel):
    """Current public information from the web: news, quarterly results, filings, fund factsheets (expense ratio, holdings, AUM), IPOs, sector or macro developments, any company. Write a focused search-engine query; recency day or week for news, month or year otherwise."""
    query: str
    recency: Literal["day", "week", "month", "year"] = "month"


class review_portfolio(BaseModel):
    """Check the user's OWN portfolio against the investment policies: single-company limits, sector mix, risk tiers, what needs human review and missing data. Covers uploaded holdings and the sample portfolios (Global Growth Fund, Balanced Income Fund, Emerging Markets Opportunity, Conservative Bond Strategy). Example: 'Evaluate the Global Growth Fund', 'What are the gaps in my portfolio?'."""
    portfolio: str = Field(default="all", description="Portfolio name or manager, 'my uploaded portfolio', or 'all'.")


class calculator(BaseModel):
    """Exact personal-finance maths done by code (never estimate these yourself): SIP (step-up via step_up_pct) maturity value, lump-sum growth, loan/home-loan EMI, CAGR, monthly SIP needed for a goal, inflation-adjusted value, FD and RD maturity (amount = deposit or monthly instalment), PPF maturity (amount = yearly deposit, rate_pct = the PPF rate), India capital gains tax (kind=capital_gains, amount = buy value, end_value = sale value, years or months held, asset = equity | property | gold). Convert Indian units first: 1 lakh = 100000, 1 crore = 10000000. Example: 'EMI on 50 lakh at 8.5% for 20 years' -> kind=emi, amount=5000000, rate_pct=8.5, years=20."""
    kind: Literal["sip", "lumpsum", "emi", "cagr", "goal_sip", "real_value", "fd", "rd", "ppf", "capital_gains", "xirr"]
    amount: Optional[float] = Field(default=None, description="Monthly SIP, one-time amount, loan principal, CAGR start value, or future amount for real_value.")
    rate_pct: Optional[float] = Field(default=None, description="Expected yearly return, loan interest or inflation, in percent.")
    years: Optional[float] = None
    target: Optional[float] = Field(default=None, description="Goal amount for goal_sip.")
    end_value: Optional[float] = Field(default=None, description="End value for cagr.")
    step_up_pct: Optional[float] = Field(default=None, description="Yearly SIP increase in percent.")
    months: Optional[float] = Field(default=None, description="Holding period in months for capital_gains.")
    asset: Optional[Literal["equity", "property", "gold"]] = Field(default=None, description="Asset type for capital_gains.")


ROUTE_TOOLS = (small_talk, answer_directly, use_my_documents, investment_board)
DATA_TOOLS = (search_documents, document_metrics, market_data, fund_data, company_research, web_search, calculator, review_portfolio)
_DATA_TO_AGENT = {"search_documents": "documents", "document_metrics": "document_metrics", "market_data": "market_data",
                  "fund_data": "fund_data", "company_research": "company_research", "web_search": "web_search",
                  "calculator": "calculator", "review_portfolio": "portfolio_review"}

SYSTEM = """You are the routing and planning step of FinDoc, a finance assistant like ChatGPT for finance (Indian and global markets).
Today is {today}. Call tools; do not answer in text.
- Pure greeting, thanks, goodbye or social small talk -> small_talk. Mixed greeting plus a real question uses the real question.
- Pure concepts or general finance knowledge -> answer_directly.
- Only about the user's uploaded documents -> use_my_documents.
- A real investment decision or strategy -> investment_board.
- Anything needing current or specific facts (prices, funds, companies, results, news, comparisons, macro) -> call the data tools needed, several at once (one per company, fund or topic). For comparisons call tools for each side.
- Mixed questions (user's documents + public data) -> search_documents / document_metrics plus the public tools.
- Any SIP, step-up SIP, EMI, home loan, lump-sum, FD, RD, PPF, CAGR, XIRR (monthly SIP amount, months, end_value), goal, inflation or capital gains tax calculation -> calculator (the code does the maths; amounts in ₹ unless the user names another currency).
- Evaluating, reviewing or finding gaps/risks in the user's own or a sample portfolio -> review_portfolio (not the board).
- Never put private document content into web_search; write it from the question only.
Supported company_research symbols: {symbols}.
User's documents: {documents}."""


@dataclass
class Decision:
    route: Literal["general", "documents", "board", "research"]
    plan: AgentPlan = field(default_factory=AgentPlan)
    reason: str = ""
    board_objective: str = ""
    tool_calls: list[dict] = field(default_factory=list)


def _messages(message: str, history: list[dict] | None, document_labels: list[str], user_profile=''):
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    from app.services.chat_agent import _supported_symbols
    system = SYSTEM.replace("{today}", date.today().isoformat()) \
        .replace("{symbols}", ", ".join(_supported_symbols()) or "none") \
        .replace("{documents}", ", ".join(document_labels[:12]) or "none uploaded")
    out = [SystemMessage(content=system)]
    if user_profile:out.append(HumanMessage(content=user_profile))
    # Last 6 turns, plus the chat's remembered subject/period/summary for follow-ups (chat memory).
    for turn in (history or [])[-6:]:
        text = str(turn.get("content") or "")[:600]
        if text:
            out.append(HumanMessage(content=text) if turn.get("role") == "user" else AIMessage(content=text))
    from app.chat import memory
    line = memory.context_line(message, memory.state_of(history))
    out.append(HumanMessage(content=message + "\n" + line if line else message))
    return out


def _calculator_decision(message: str, *, document_ids=None, active_document_scope=False) -> Optional[Decision]:
    from app.finance.calculators import from_text
    if document_ids or active_document_scope:
        return None
    calc = from_text(message)
    if calc:
        return Decision("research", plan=AgentPlan(calls=[PlanCall(tool="calculator", query=f"{calc['kind']} calculation", params=calc)],
                                                   reason="Calculation (rule)"), reason="Calculator (rule)")
    return None


def decide_from_calls(message: str, calls: list[dict], *, document_labels: list[str], document_ids=None, active_document_scope=False) -> Decision:
    """Turn the model's tool calls into a validated route + plan (pure; unit-tested)."""
    calculation = _calculator_decision(message, document_ids=document_ids, active_document_scope=active_document_scope)
    if calculation:
        calculation.tool_calls = calls
        return calculation
    from app.finance.calculators import document_question
    blocked = bool(document_ids or active_document_scope or document_question(message))
    if blocked:
        calls = [c for c in calls if c.get("name") != "calculator"]
    names = [c.get("name") for c in calls]
    if 'small_talk' in names and not any(name in _DATA_TO_AGENT for name in names) and not re.search(
            r'\b(?:sip|emi|invest|stock|fund|price|market|company|compare|report|document|tax|portfolio)\b',message,re.I):
        return Decision('general',reason='Small talk fallback',tool_calls=calls)
    has_docs = bool(document_labels)
    review = portfolio_rule(message)
    if review and "review_portfolio" not in names and not any(c.get("name") in _DATA_TO_AGENT for c in calls):
        # Reviewing an existing portfolio is a policy check, not a new investment decision.
        return Decision("research", plan=AgentPlan(calls=[review], reason="Portfolio review (rule)"),
                        reason="Portfolio review", tool_calls=calls)
    if "investment_board" in names:
        args = next(c.get("args") or {} for c in calls if c.get("name") == "investment_board")
        return Decision("board", reason="Investment decision: Investment Board", board_objective=str(args.get("objective") or message)[:400], tool_calls=calls)
    data = []
    for c in calls:
        tool = _DATA_TO_AGENT.get(c.get("name") or "")
        if not tool:
            continue
        args = c.get("args") or {}
        try:
            if tool == "portfolio_review":
                data.append(PlanCall(tool="portfolio_review", query=str(args.get("portfolio") or "all")[:200]))
                continue
            if tool == "calculator":
                params = {k: v for k, v in args.items() if v is not None}
                data.append(PlanCall(tool="calculator", query=f"{params.get('kind', '')} calculation", params=params))
                continue
            data.append(PlanCall(tool=tool, query=str(args.get("query") or "")[:300],
                                 symbols=[str(s) for s in (args.get("symbols") or [])][:4],
                                 recency=args.get("recency") if args.get("recency") in ("day", "week", "month", "year") else "month"))
        except Exception:
            continue
    data = finalize_calls(message, data, document_labels)
    if blocked:
        data = [c for c in data if c.tool != "calculator"]
    if data:
        plan = AgentPlan(calls=data, reason="Planned with LangChain tool calling")
        if not plan.needs_agent(has_docs):
            return Decision("documents", reason="Only the user's documents are needed", tool_calls=calls)
        return Decision("research", plan=plan, reason="Live and research tools", tool_calls=calls)
    if "use_my_documents" in names and has_docs:
        mixed = finalize_calls(message, [PlanCall(tool="documents", query=message.split("\n")[0][:300])], document_labels)
        if blocked:
            mixed = [c for c in mixed if c.tool != "calculator"]
        if any(c.tool not in ("documents", "document_metrics") for c in mixed):
            return Decision("research", plan=AgentPlan(calls=mixed, reason="Your documents + public company data (rule)"),
                            reason="Documents and public data (rule)", tool_calls=calls)
        return Decision("documents", reason="Question about the user's documents", tool_calls=calls)
    # Safety net: a named company with a performance/price/time cue, or news/"this quarter",
    # never gets a no-data answer (live run: "How is Reliance doing this quarter?").
    fallback = finalize_calls(message, live_fallback_calls(message), document_labels)
    if blocked:
        fallback = [c for c in fallback if c.tool != "calculator"]
    if fallback:
        return Decision("research", plan=AgentPlan(calls=fallback, reason="Live data needed (rule)"),
                        reason="Live and research tools (rule)", tool_calls=calls)
    return Decision("general", plan=AgentPlan(calls=[], reason="General finance knowledge"),
                    reason="General finance knowledge", tool_calls=calls)


def decide(message: str, *, history: list[dict] | None = None, document_labels: list[str] | None = None,
           allow_board: bool = True, document_ids=None, active_document_scope=False, user_profile='') -> Optional[Decision]:
    """One planning call. None means: fall back to the legacy router.

    allow_board=False when the Investment Board already declined this question,
    so it is answered as research instead of bouncing back to the Board.
    """
    from app.data.listing_status import investment_subject
    subject=investment_subject(message) if not document_ids and not active_document_scope else None
    if subject:
        from app.chat.memory import subjects_in
        stocks=[row['symbol'] for row in subjects_in(subject) if row.get('kind')=='stock']
        call=PlanCall(tool='company_research',query=message,symbols=stocks) if stocks else PlanCall(tool='web_search',query=subject+' company investment business fundamentals listing')
        return Decision('research',plan=AgentPlan(calls=[call],reason='Company investment research'),reason='Company investment research')
    deterministic = _calculator_decision(message, document_ids=document_ids, active_document_scope=active_document_scope)
    if deterministic:
        return deterministic
    from app.chat.conversation_context import resolve as resolve_context
    contextual=resolve_context(message,history)
    if contextual and not contextual.general:
        if document_labels and (document_ids or active_document_scope):
            return Decision('documents',plan=AgentPlan(calls=[],reason='Owned document follow-up'),reason='Owned document follow-up')
        from app.chat.memory import subjects_in
        subjects=subjects_in(contextual.query)
        funds=[s for s in subjects if s.get('kind')=='fund']
        if funds:
            calls=[PlanCall(tool='fund_data',query=s['label']) for s in funds]
            if re.search(r'\b(?:expense|holdings|sector|aum|risk)\b',contextual.query,re.I):
                calls.append(PlanCall(tool='web_search',query=contextual.query+' official AMC factsheet'))
            return Decision('research',plan=AgentPlan(calls=calls,reason='Remembered fund follow-up'),reason='Remembered fund follow-up')
        if subjects and re.search(r'\b(?:margins?|revenue|growth|debt|cash flow|financial disclosures)\b',contextual.query,re.I):
            calls=[PlanCall(tool='company_research',query=contextual.query,symbols=[s['symbol']]) for s in subjects if s.get('kind')=='stock']
            if calls:return Decision('research',plan=AgentPlan(calls=calls,reason='Remembered company follow-up'),reason='Remembered company follow-up')
    from app.chat import models
    document_labels = list(document_labels or [])
    if is_small_talk(message):
        # Greetings and thanks: no planning call (saves 2-4 s), friendly reply.
        return Decision("general", plan=AgentPlan(calls=[], reason="Small talk"), reason="Small talk")
    if not models.available():
        return None
    try:
        model = models.chat_model(settings.chat_agent_planner_effort or None)
        tools = [t for t in ROUTE_TOOLS if allow_board or t is not investment_board]
        tools += [t for t in DATA_TOOLS if has_docs_tool(t, document_labels)]
        # gpt-5.4-mini: function tools on Chat Completions need reasoning_effort "none" (model_provider.tool_call_options).
        from app.core.model_provider import tool_call_options
        bound = model.bind_tools(tools, **tool_call_options())
        reply = bound.invoke(_messages(message, history, document_labels,user_profile), config={"callbacks": models.callbacks(),
                                                                                  "run_name": "findoc-front-door"})
        models.record_usage(reply, "front_door_plan")
    except Exception as exc:
        from app.services.provider_health import unavailable
        error = unavailable(exc, 'front_door')
        if error is not None:raise error from None
        logger.info("Front-door planning unavailable (%s); legacy routing used", type(exc).__name__)
        return None
    calls = [{"name": c.get("name"), "args": c.get("args") or {}} for c in (getattr(reply, "tool_calls", None) or [])]
    # Follow-ups ("And what about ICICI?") are validated with the previous question attached.
    return decide_from_calls(with_followup_context(message, history), calls, document_labels=document_labels, document_ids=document_ids, active_document_scope=active_document_scope)


def has_docs_tool(tool, document_labels: list[str]) -> bool:
    return bool(document_labels) or tool not in (search_documents, document_metrics)
