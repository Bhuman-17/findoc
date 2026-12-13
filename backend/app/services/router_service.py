from __future__ import annotations

import re
import json
from dataclasses import dataclass
from typing import Optional

from app.services.market_intents import is_gold_quote_request, is_casual_greeting, financial_education_answer
from app.core.settings import settings
from app.services.llm_service import llm_service
from app.services.prompts import router_prompt
from app.services.prompt_contracts import RouterOutput


@dataclass
class RouteDecision:
    route: str
    confidence: float
    reason: str
    metric: Optional[str] = None
    years: list[int] = None
    by_model: bool = False   # True when the LLM classifier, not a deterministic rule, chose the route


class QueryRouter:
    numeric_terms = {
        "revenue", "income", "profit", "margin", "ratio", "assets", "liabilities", "equity",
        "cash", "eps", "earnings per share", "growth", "quarter", "segment", "amount", "how much",
        "percentage", "percent", "trend", "compare", "comparison", "debt", "capex", "expenditure",
        "ebitda", "free cash flow", "current ratio", "rank", "ranking", "stronger",
    }
    narrative_terms = {
        "risk", "risks", "explain", "why", "outlook", "management", "discussion", "summary", "summarize",
        "strategy", "drivers", "reason", "factors", "footnote", "disclosure", "cybersecurity", "competition",
        "regulatory", "uncertainty", "forward-looking", "maturity", "maturities", "matures",
        "customer concentration", "sensitivity", "scenario", "sustainability",
        # Cause-and-effect questions need the report text, not only the metric table
        # (live run: "How did IPL media rights affect Viacom18 revenue?" went SQL-only).
        "affect", "impact", "effect on", "effect of", "influence", "driven by", "contributed",
    }
    external_terms = {
        "current market", "live market", "stock price", "share price", "market price", "market quote", "market cap",
        "current fx", "fx rate", "exchange rate", "macro", "inflation rate", "gdp growth", "unemployment rate",
        "world bank", "sec company facts", "sec facts", "company facts", "xbrl facts", "gold price", "gold rate", "price of gold", "bullion", "financial news", "market news",
    }
    currency_terms = {"usd", "inr", "sgd", "eur", "gbp", "jpy", "cad", "aud", "chf", "aed", "cny", "hkd", "sar", "rupee", "rupees", "euro", "euros", "yen", "pound", "pounds", "singapore dollar", "singaporean dollar", "dirham", "yuan", "riyal"}
    handoff_terms = {"human review", "expert review", "speak to analyst", "escalate", "human analyst", "human expert"}
    smalltalk_exact = {
        "hi", "hii", "hiii", "hello", "hey", "hiya", "good morning", "good afternoon", "good evening",
        "thanks", "thank you", "thankyou", "who are you", "what can you do", "help", "help me",
    }

    def route(self, query: str) -> RouteDecision:
        q = query.lower().strip()
        years = sorted({int(x) for x in re.findall(r"\b(?:fy\s*)?(20\d{2})\b", q)})
        normalized = re.sub(r"[^a-z0-9 ]+", "", q).strip()
        if financial_education_answer(query):
            return RouteDecision('CHAT', 0.99, 'General financial education; company evidence not requested', years=years)
        # Utility conversation is intentionally routed outside the financial analysis pipeline.
        # A greeting must never retrieve arbitrary chunks, generate financial claims, or trigger handoff.
        if normalized in self.smalltalk_exact or is_casual_greeting(query):
            return RouteDecision("CHAT", 0.99, "Conversational greeting/help request; financial retrieval not required", years=years)
        asks_about_review = bool(re.search(
            r"\b(?:whether|why|when|if|is)\b.{0,60}\b(?:human|expert) review\b", q))
        explicit_review = bool(re.search(r"\b(?:escalate|request|send|refer|speak to)\b.{0,40}\b(?:human|expert|analyst|review)\b", q))
        if any(t in q for t in self.handoff_terms) and (explicit_review or not asks_about_review):
            return RouteDecision("HANDOFF", 0.99, "Explicit expert-review request", years=years)
        # Gold and precious-metal requests outrank FX, even when INR/USD conversion
        # is also requested. Only the gold tool can supply a metal-price observation.
        if is_gold_quote_request(query):
            return RouteDecision("MCP", 0.99, "Live gold metal quote with optional FX conversion", years=years)
        currency_hits = sum(1 for t in self.currency_terms if t in q)
        fx_language = any(x in q for x in ("exchange", "convert", "conversion", "how many rupee", "how much rupee", " in rupee", " to rupee", " to inr", " to eur", " to usd", " to sgd", " to euro"))
        if currency_hits >= 2 or (currency_hits >= 1 and fx_language):
            return RouteDecision("MCP", 0.98, "Question requests a live foreign-exchange conversion", years=years)
        has_num = any(t in q for t in self.numeric_terms) or bool(years)
        # Chart requests must be served from time-series financial evidence, not
        # accidentally answered as a single unrelated ratio.
        if re.search(r"\b(graph|plot|visuali[sz]e|line chart|bar chart|trend chart)\b", q):
            return RouteDecision("HYBRID", 0.97, "Chart intent: retrieve period-aligned financial time series", years=years)
        has_narr = any(t in q for t in self.narrative_terms)
        has_external = any(t in q for t in self.external_terms)
        # "latest" and "today" are deliberately not standalone MCP triggers. In a selected
        # report, "latest revenue" means the most recent disclosure in that report, not the web.
        if has_external:
            doc_comparison = any(x in q for x in ("uploaded", "document", "report", "filing", "compare", "versus", " vs ", "relative to"))
            if has_narr or (has_num and doc_comparison):
                return RouteDecision("HYBRID", 0.95, "Question combines external financial data with document/financial interpretation", years=years)
            return RouteDecision("MCP", 0.95, "Question requires current external financial data", years=years)
        if has_num and has_narr:
            return RouteDecision("HYBRID", 0.94, "Question needs exact metrics plus narrative interpretation", years=years)
        if has_narr:
            return RouteDecision("RAG", 0.93, "Narrative financial disclosure/explanation question", years=years)
        if has_num:
            return RouteDecision("SQL", 0.93, "Deterministic financial metric/time-series question", years=years)

        # Ambiguous finance questions are refined by the LLM router, with a safe RAG default.
        try:
            system=router_prompt()+'\nOutput schema: '+json.dumps(RouterOutput.model_json_schema())
            # A short route classification: fast effort (minimal steps down to low if rejected).
            with llm_service.scoped_effort(settings.chat_agent_planner_effort):
                obj = RouterOutput.model_validate(llm_service.json(system,json.dumps({'user_question':query,'known_years':years})))
            return RouteDecision(obj.route,obj.confidence,obj.reason,obj.metric,obj.years or years,by_model=True)
        except Exception as exc:
            from app.services.provider_health import unavailable
            error = unavailable(exc, 'route_classifier')
            if error is not None:raise error from None
            return RouteDecision("RAG", 0.70, "Safe default for ambiguous financial question", years=years)


query_router = QueryRouter()
