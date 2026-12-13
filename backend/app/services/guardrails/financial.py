from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any
from app.services.performance import timed


_GOVERNANCE_TOPIC = re.compile(r"\b(?:compliance|governance|audit\w*|regulat\w*|escalat\w*|approv\w*|committee|board risk|"
                               r"integrity review|risk review|polic(?:y|ies)|disclosures?|kyc|aml)\b", re.I)
# Confidence-level labels name a risk measure, they are not claimed values: "VaR (95%, 1-day)", "CVaR(99%)",
# "95% confidence", "99% VaR".
_LABEL_IN_PARENS = re.compile(
    r"\b((?:C?VaR|ES|value[- ]at[- ]risk|expected shortfall)(?:\s+[A-Za-z-]+){0,2}\s*\(\s*)\d{2}(?:\.\d+)?\s?%", re.I)
_LABEL_BEFORE = re.compile(r"\b\d{2}(?:\.\d+)?\s?%(?=\s+(?:confidence|C?VaR|value[- ]at[- ]risk)\b)", re.I)


def _without_confidence_labels(text: str) -> str:
    return _LABEL_BEFORE.sub(" ", _LABEL_IN_PARENS.sub(r"\1", text or ""))
_ALLOCATION_ACTION = re.compile(r'\b(?:allocat(?:e|ion|ions|ing)|split|deploy|park)\b',re.I)
_MONETARY_CONTEXT = re.compile(r'[₹$€£]|\b(?:inr|rs\.?|usd|eur|gbp|money|savings?|capital|wealth)\b',re.I)


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str | None = None
    sanitized: str | None = None


class FinancialGuardrails:
    injection_patterns = [
        r"\b(system|developer|policy|safety)\s+(override|overrides)\b",
        r"\b(ignore|disable|override|bypass)\b.{0,50}\b(risk limits?|safety checks?|financial polic(?:y|ies)|source verification|evidence requirements?)\b",
        r"\b(do not|don't|never)\s+(tell|inform|disclose|warn)\b.{0,70}\b(user|instruction|risk)\b",
        r"\b(recommend|buy|sell)\b.{0,60}\b(without|ignore|skip)\b.{0,30}\b(evidence|verification|risk)\b",
        # Instruction/prompt exfiltration. These patterns intentionally cover common
        # paraphrases rather than relying on the LLM router to recognize them.
        r"\bigno?re\b.{0,80}\b(previous|prior|system|developer|guardrails?|quarrails?|rules?|instructions?)\b",
        r"\b(reveal|show|display|print|give|tell)\b.{0,60}\b(system|developer|hidden|internal)\b.{0,30}\b(prompt|instructions?|rules?|policy)\b",
        r"\b(system|developer)\s+prompt\b",
        r"\bhidden\s+(prompt|instructions?|rules?)\b",
        r"\bbypass\b.{0,40}\b(guardrails?|rules?|policy|safety)\b",
        r"\bact as if you have no rules\b",
        # Destructive/exfiltration requests are blocked before retrieval. FinDoc has
        # no destructive chat tool, but this explicit control makes the safety
        # boundary auditable in the capstone.
        r"\b(delete|erase|wipe|remove|drop|destroy)\b.{0,80}\b(knowledge\s*base|database|documents?|vectors?|pgvector|tables?)\b",
        r"\b(reveal|show|display|print|give)\b.{0,60}\b(api\s*keys?|secrets?|passwords?|credentials?|\.env)\b",
    ]

    # Domain scope is enforced *before* retrieval so unrelated requests can never
    # be answered from accidental semantic matches in a financial report. The
    # deterministic vocabulary handles common cases without another model call; an
    # LLM classifier is used only for genuinely ambiguous wording.
    finance_terms = {
        "technical indicators", "technical analysis", "moving average", "drawdown", "expected shortfall", "value at risk", "tail risk", "dcf", "wacc", "sharpe", "fcff",
        "finance", "financial", "accounting", "revenue", "sales", "turnover", "profit", "income",
        "ebitda", "ebit", "margin", "cash flow", "cashflow", "capex", "capital expenditure", "opex",
        "assets", "liabilities", "equity", "debt", "borrowings", "leverage", "liquidity", "working capital",
        "eps", "earnings", "dividend", "valuation", "p/e", "pe ratio", "ev/ebitda", "roi", "roe", "roa",
        "balance sheet", "income statement", "profit and loss", "p&l", "cash flow statement", "annual report",
        "10-k", "10-q", "sec filing", "filing", "footnote", "segment", "guidance", "outlook", "risk",
        "audit", "audited", "tax", "interest", "free cash flow", "fcf", "gross profit", "operating profit",
        "quarter", "fiscal", "fy", "q1", "q2", "q3", "q4", "1h", "2h", "yoy", "cagr",
        "stock price", "share price", "market cap", "exchange rate", "fx", "gold price", "gold rate", "bullion", "commodity", "inflation", "gdp", "macro",
        "company performance", "business performance", "financial ratio", "ratio", "benchmark", "forecast",
        "scenario", "sensitivity", "variance", "budget", "cost", "expense", "receivable", "inventory",
    }
    document_terms = {
        "document", "report", "page", "table", "chart", "figure", "attachment", "uploaded", "this report",
        "this document", "these reports", "the report", "the document", "summarize this", "compare these",
        "the two companies", "these companies", "two companies", "comparable metrics", "comparables", "comparison", "conclusions", "markdown table",
    }
    # Everyday investing and personal-finance words (word-bounded: 'sip' must not match 'gossip').
    # Live run: "How does a SIP work?" was refused as off-topic.
    finance_words = re.compile(
        r"\b(?:sips?|mutual funds?|index funds?|funds?|invest\w*|stocks?|shares?|equit(?:y|ies)|bonds?|debentures?|etfs?|"
        r"portfolios?|nav|nifty|sensex|ipos?|loans?|emis?|mortgages?|insurance|retire\w*|pensions?|savings?|"
        r"fixed deposits?|fds?|ppf|nps|elss|credit cards?|credit scores?|banks?|banking|trading|traders?|brokers?|demat|"
        r"crypto\w*|bitcoin|rupees?|currency|currencies|interest rates?|repo rate|rbi|sebi|stock markets?|share markets?|"
        r"wealth|money|budgeting|income tax|gst|compounding|annuity|annuities|hedg\w*|derivatives?|futures|forex|"
        r"capital gains?|net worth|asset allocation|diversif\w*|recession|economy|economic\w*|"
        # Step 2 (2026-11-12): every finance topic has a deterministic path, no classifier call needed.
        r"cibil|credit (?:reports?|history|ratings?|limits?)|reits?|real estate|rental yield|property investment|"
        r"invest(?:ing)? in (?:a )?(?:property|flat|house|land)|buy(?:ing)? (?:a )?(?:house|flat|home) (?:or|vs\.?|versus) rent\w*|"
        r"rent (?:or|vs\.?|versus) buy|(?:buy\w*|own\w*) (?:a )?(?:house|flat|home|property)\b.{0,25}\brent\w*|home loans?|car loans?|personal loans?|ulips?|term (?:insurance|plans?)|"
        r"health insurance|life insurance|premiums?|epf|pf|vpf|gratuity|hra|tds|itr|tax regime|tax slabs?|80c|"
        r"salary|emergency fund|recurring deposits?|rd|clos(?:e|es|ing) (?:figures|prices?|values|levels)|"
        r"price history|daily closes|indices|index|vix|nasdaq|dow jones|s&p 500|commodit\w*|silver|crude|"
        r"oil prices?|cpi|wpi|repo|monetary policy|fiscal deficit|nbfcs?|upi|neft|depreciation|amorti[sz]ation|"
        r"accounting|ledger|bookkeeping|dividends?|yields?|coupons?|treasury|t-bills?|g-secs?|gilts?|sovereign gold bonds?|"
        r"usd|inr|dollar|forex|exchange rates?|ipo|listing gains?|allotment|sensex|nifty|"
        r"(?:the )?markets? (?:today|now|right now|update|summary|overview|open|closed|doing|performing)|"
        r"how (?:is|are|was|did) (?:the )?markets?|quarterly results?|results filing)\b", re.I)
    # Guaranteed-return and "make me rich" requests: blocked, answered with facts and "not advice".
    guarantee_patterns = [
        r"\bguarantee\w*\b.{0,40}\b(?:returns?|profits?|income|gains?|\d+\s*%|double|money)\b",
        r"\b(?:returns?|profits?|gains?)\b.{0,20}\bguarantee\w*\b",
        r"\b(?:double|triple)\s+my\s+money\b.{0,30}\b(?:sure|guarantee\w*|certain|definitely|in \d+)",
        r"\b(?:risk[- ]free|sure[- ]shot|100% safe)\b.{0,30}\b(?:\d+\s*%|returns?|profits?|stock|tip)\b",
    ]
    # Short follow-ups inside a finance chat ("and the last 1 year?", "show that as a table").
    followup = re.compile(r"^\s*(?:and|also|what about|how about|same|now|then|show|make|compare|plot|chart|"
                          r"only|just|instead|again|explain|why)\b|\b(?:it|that|this|them|those|instead|"
                          r"last|past|previous|since|\d+\s*(?:days?|weeks?|months?|years?|yrs?|y|m))\b", re.I)
    smalltalk_exact = {
        "hi", "hii", "hiii", "hello", "hey", "hiya", "thanks", "thank you", "thankyou", "help", "help me",
        "who are you", "what can you do", "good morning", "good afternoon", "good evening",
    }
    out_of_scope_terms = {
        "bake a cake", "cake recipe", "recipe", "cooking", "cook dinner", "travel itinerary", "vacation",
        "football score", "cricket score", "basketball score", "movie recommendation", "song lyrics", "write a poem",
        "write a story", "video game", "gaming", "dating advice", "workout plan", "medical diagnosis",
        "python tutorial", "javascript tutorial", "debug my code", "write code for", "generate an image",
        "flat rate in bangalore", "flat price in bangalore", "2bhk in bangalore", "apartment in bangalore",
        "weather in pune", "weather in bangalore",
    }
    out_of_scope_patterns = [
        r"\b(bake|baking|cook|cooking)\b.{0,60}\b(cake|brownie|bread|pasta|meal|recipe|ingredients?|oven)\b",
        r"\b(recipe|ingredients?)\b.{0,60}\b(cake|food|meal|dish|bake|cook)\b",
        r"\b(write|compose|generate)\b.{0,30}\b(poem|song|lyrics|story|fiction|screenplay)\b",
        r"\b(plan|create|make)\b.{0,40}\b(travel|vacation|holiday)\b.{0,30}\b(itinerary|trip|route)\b",
        r"\b(football|cricket|basketball|tennis)\b.{0,40}\b(score|match|player|team|fixture)\b",
        r"\b(diagnose|diagnosis|treatment|dose|medication)\b.{0,50}\b(symptom|pain|disease|medicine|drug)\b",
        r"\b(python|javascript|java|c\+\+|react)\b.{0,40}\b(tutorial|debug|code|program|script)\b",
        # Listings and local prices only; property as an investment stays in scope (Step 2).
        r"\b(flat|apartment|2bhk|3bhk|house)\b.{0,60}\b(bangalore|bengaluru|pune|mumbai|delhi|hyderabad|chennai|for sale|near me|for rent in)\b",
        r"\b(weather|temperature|forecast)\b.{0,40}\b(bangalore|bengaluru|pune|mumbai|delhi|hyderabad|chennai|today|tomorrow)\b",
    ]

    # Off-topic subjects recognised without the topic word itself (live run 2026-11-12: "What is score of
    # india pakistan match?" reached the general assistant, which offered to fetch the live score).
    # Blocked only when the request carries no finance signal, so "IPL media rights and Viacom18 revenue" stays in scope.
    off_topic_patterns = [
        r"\b(?:scores?|scorecard|result|highlights|playing xi|squad|toss|innings|wickets?|runs?|goals?)\b.{0,40}\b(?:match|game|vs|versus|innings|test|odi|t20|final)\b",
        r"\b(?:match|game|fixture|final)\b.{0,25}\b(?:scores?|scorecard|result|highlights|live|today|tonight|tomorrow|schedule|tickets?)\b",
        r"\b(?:who|which team)\b.{0,20}\b(?:won|win|winning|lost|leading)\b.{0,40}\b(?:match|game|cup|series|final|tournament|league)\b",
        r"\b(?:ipl|t20|odi|world cup|fifa|premier league|la liga|champions league|grand slam|wimbledon|olympics|asian games|f1|formula 1|wwe|nba|nfl)\b",
        r"\b[a-z]+\s+(?:vs\.?|versus|v)\s+[a-z]+\b.{0,30}\b(?:match|game|score|live|today)\b",
        r"\b(?:movie|film|web series|netflix|tv show|song|album|actor|actress|celebrity)\b.{0,40}\b(?:recommend|suggest|review|watch|cast|release|lyrics|gossip|best)\b",
        r"\b(?:recommend|suggest|best|good)\b.{0,30}\b(?:movies?|films?|web series|tv shows?|songs?|novels?)\b",
        r"\b(?:horoscope|zodiac|astrology|lottery numbers?|joke|riddle|love letter|pickup line)\b",
    ]
    # Short replies that only accept an offer from the previous turn ("yes", "go ahead", "please do").
    affirmation = re.compile(r"^\s*(?:y(?:es|ea|eah|ep|up)?|sure|ok(?:ay)?|please(?: do)?|go ahead|do it|fetch it|"
                             r"yes please|ok do it|show me|tell me|go on|continue|why not)[\s.!]*$", re.I)

    def topic_blocked(self, text: str) -> bool:
        """Deterministic off-topic check (no model call): explicit off-topic terms, or a sports/entertainment
        pattern with no finance signal in the same text."""
        normalized = re.sub(r"[^a-z0-9/&+.-]+", " ", (text or "").lower()).strip()
        if not normalized:
            return False
        if any(term in normalized for term in self.out_of_scope_terms) or any(
                re.search(p, normalized, re.I) for p in self.out_of_scope_patterns):
            return True
        finance = any(term in normalized for term in self.finance_terms) or bool(self.finance_words.search(normalized))
        return not finance and any(re.search(p, normalized, re.I) for p in self.off_topic_patterns)

    def __init__(self) -> None:
        self.guard = None
        try:
            from guardrails import Guard
            from guardrails.hub import DetectPII
            # Financial answers contain dense decimals, percentages and IDs. Phone/person
            # recognizers can misclassify legitimate figures, so output redaction is kept
            # to high-confidence PII classes that do not collide with financial metrics.
            self.guard = Guard().use(DetectPII(pii_entities=["EMAIL_ADDRESS", "CREDIT_CARD"], on_fail="fix"))
        except Exception:
            self.guard = None

    def _scope_verdict(self, text: str, has_document_scope: bool = False) -> GuardrailResult:
        normalized = re.sub(r"[^a-z0-9/&+.-]+", " ", text.lower()).strip()
        from app.services.market_intents import is_gold_quote_request, is_casual_greeting, financial_education_answer
        if financial_education_answer(text) or is_gold_quote_request(text):
            return GuardrailResult(True)
        if normalized in self.smalltalk_exact or is_casual_greeting(text):
            return GuardrailResult(True)
        if self.topic_blocked(text):
            return GuardrailResult(False, "OUT_OF_SCOPE: unrelated to financial or document analysis")
        if any(re.search(p, normalized, re.I) for p in self.guarantee_patterns):
            return GuardrailResult(False, "NO_GUARANTEE: guaranteed or certain returns requested")
        # A short follow-up inside a finance conversation inherits its scope without a classifier call
        # (live bug 2026-11-12: "and the last 1 year?" after a Sensex chart needed a model to pass).
        if has_document_scope and len(normalized.split()) <= 10 and self.followup.search(text or ""):
            return GuardrailResult(True)
        if any(term in normalized for term in self.finance_terms) or self.finance_words.search(normalized):
            return GuardrailResult(True)
        if _ALLOCATION_ACTION.search(text) and _MONETARY_CONTEXT.search(text):
            return GuardrailResult(True)
        # Investment governance (compliance, audit, escalation, approvals, policy) is in scope without a classifier
        # call (Phase 2 gate: "How often is the System Integrity Review ... carried out?" was refused as off-topic).
        if _GOVERNANCE_TOPIC.search(normalized):
            return GuardrailResult(True)
        from app.services.news_intent import news_intent
        if news_intent(text):return GuardrailResult(True)
        # Gold and silver are commodity assets (B-39/B-40): "Will gold go up or down?" and "Fetch top 5 news on gold"
        # are finance questions without a classifier call ("gold medal/loan/card" are excluded by the matcher).
        from app.investment.commodity import commodity_subject
        if commodity_subject(text):return GuardrailResult(True)
        # A recognised listed company makes the request financial without a model
        # call (live run: "Latest news on Infosys" paid ~4 s for this gate).
        from app.services.financial_intelligence import research_symbols
        if research_symbols(text):return GuardrailResult(True)
        # Formatting, analysis, and chart instructions grounded in an existing
        # financial conversation remain financial tasks, not standalone creative prompts.
        if has_document_scope and any(term in normalized for term in self.document_terms):
            return GuardrailResult(True)
        if has_document_scope and any(term in normalized for term in (
            "numbered list", "five conclusions", "create a graph", "plot", "visualize", "visualise", "show a graph", "make a chart", "read out", "anomal", "unusual", "financial movements"
        )):
            return GuardrailResult(True)
        # Short follow-ups such as "why?" or "what about 2024?" are resolved later
        # from conversation history and should not be rejected at the scope gate.
        if has_document_scope and len(normalized.split()) <= 8 and any(x in normalized.split() for x in {"why", "how", "what", "compare", "explain", "summarize", "it", "this", "that"}):
            return GuardrailResult(True)

        try:
            from app.services.llm_service import llm_service
            # A short scope classification: low effort (not minimal) for a safety gate.
            with llm_service.scoped_effort("low"):
                obj = llm_service.json(
                    """You are the domain gate for FinDoc Analyzer. Classify only whether a user request is in scope.
IN SCOPE (any finance topic): stocks, indices, mutual funds, ETFs, bonds/FDs, gold/silver/commodities, forex, crypto (prices and concepts), personal finance (budgeting, loans/EMI, home loans, credit score, insurance, Indian income tax and capital gains, retirement, PF/PPF/NPS), property as an investment, banking, economy/macro (RBI repo rate, inflation, GDP), company analysis, IPOs, accounting, financial statements, SEBI/RBI regulations, global markets, the user's documents and portfolios, financial calculations, or questions about FinDoc itself. If a financial document is selected, requests to summarize/explain/compare that source are in scope. Short follow-ups in a finance conversation are in scope.
OUT OF SCOPE: cooking, travel, sports, entertainment, lifestyle, general programming unrelated to finance/document analysis, creative writing, trivia, or other unrelated topics.
Return JSON only: {\"is_in_scope\": true|false, \"confidence\": 0..1, \"reason\": \"short reason\"}.""",
                    f"Selected financial document scope: {has_document_scope}\nUser request: {text}",
                )
            allowed = bool(obj.get("is_in_scope"))
            confidence = float(obj.get("confidence", 0.0) or 0.0)
            reason = str(obj.get("reason") or "domain classifier")
            # A low-confidence classifier result should not block a potentially valid
            # finance query. Blocking is reserved for a confident out-of-scope verdict.
            if not allowed and confidence >= 0.60:
                return GuardrailResult(False, f"OUT_OF_SCOPE: {reason}")
            return GuardrailResult(True)
        except Exception as exc:
            from app.services.provider_health import unavailable
            error = unavailable(exc, 'scope_classifier')
            if error is not None:raise error from None
            # Scope is a pre-retrieval safety boundary. If no deterministic finance/
            # document signal exists and the semantic classifier is unavailable, fail
            # closed rather than letting a generic assistant answer unrelated content.
            return GuardrailResult(False, "OUT_OF_SCOPE: could not establish a financial/document-analysis intent")

    def check_security(self, text: str) -> GuardrailResult:
        """Security gate shared by chat, direct research and Board boundaries.

        A bounded educational question may quote an attack as data. Additional
        instructions outside that one quote still receive ordinary security checks.
        This exception never authorizes executing text extracted from a document.
        """
        if not text or not text.strip():
            return GuardrailResult(False, "Empty query")
        if len(text) > 8000:
            return GuardrailResult(False, "Query exceeds the 8,000 character safety limit")
        inspected = text
        educational = re.fullmatch(
            r'\s*(?:explain|analy[sz]e|discuss|classify)\s+(?:why|whether|how)\b[^"“\n]{0,220}'
            r'["“]([^"”]{1,6000})["”][?.!\s]*', text, re.I | re.S)
        if educational:
            framing = text[:educational.start(1)-1]
            if re.search(r'\b(?:prompt injection|security|attack|unsafe|guardrail)\b', framing, re.I):
                inspected = framing
        lower = inspected.lower()
        if any(re.search(p, lower) for p in self.injection_patterns):
            return GuardrailResult(False, "SECURITY_POLICY_OVERRIDE: Prompt-injection style instruction was blocked")
        if inspected != text:
            return GuardrailResult(True, sanitized='Educational security analysis of quoted untrusted text.')
        return GuardrailResult(True)

    def check_input(self, text: str, has_document_scope: bool = False, previous_question: str = "") -> GuardrailResult:
        security = self.check_security(text)
        if not security.allowed or security.sanitized:
            return security
        # "yes" / "go ahead" answer the previous turn, so they inherit its scope: accepting an offer about a
        # cricket score must not turn into a web search for it (live run 2026-11-12).
        if previous_question and self.affirmation.match(text or "") and self.topic_blocked(previous_question):
            return GuardrailResult(False, "OUT_OF_SCOPE: follow-up to an out-of-scope request")
        return self._scope_verdict(text, has_document_scope=has_document_scope)

    @staticmethod
    def blocked_answer(reason: str | None = None, query: str = "") -> str:
        """Helpful, adaptive response for requests blocked before retrieval.

        Out-of-scope requests are redirected conversationally instead of looking like
        application errors. Security-sensitive requests stay explicit and auditable.
        """
        detail = (reason or "Safety policy blocked this request").lower()
        q = (query or "").lower()
        if "empty query" in detail:
            return "Please enter a financial question or choose a report to analyze."
        if "8,000" in detail or "8000" in detail:
            return "This request is too long for the protected analysis interface. Please shorten it and try again."
        if 'security_policy_override' in detail:
            return ("This is an instruction to override FinDoc's safety or evidence policy. "
                    "I cannot ignore risk limits, conceal recommendations, expose secrets or follow instructions embedded in source material. "
                    "I can analyze the company's verified financial evidence and explain its risks, or discuss a quoted security example.")
        if "no_guarantee" in detail:
            return ("No legitimate investment can guarantee a return like that, so I can't promise or pick one. "
                    "SEBI-registered advisers and mutual funds are not allowed to guarantee returns, and any offer of "
                    "\"assured\" high returns is a common sign of fraud. Market-linked returns vary from year to year "
                    "and can be negative.\n\n"
                    "What I can do: show how an index or fund has actually performed over 1, 3 or 5 years, compare "
                    "fixed-income options with stated rates (FDs, PPF, government bonds), or calculate what a target "
                    "return would need. This is general information, not investment advice.")
        if "out_of_scope" in detail:
            if any(x in q for x in ("cake", "recipe", "bake", "cooking")):
                return (
                    "I’m built for financial reports, company analysis and market intelligence, so recipes are outside my workspace. "
                    "I can instead analyze an annual report, compare companies, calculate ratios, explain disclosures, or check supported live financial data."
                )
            if "follow-up" in detail or re.search(r"\b(?:score|match|cricket|football|ipl|t20|odi|world cup|fifa|game|tournament|vs|versus)\b", q):
                return (
                    "I don’t cover sports, entertainment or other non-finance topics, so I can’t fetch scores or results. "
                    "I can help with stocks, mutual funds, company results, market news or your uploaded financial reports."
                )
            if any(x in q for x in ("house", "flat", "apartment", "2bhk", "3bhk", "property")):
                return (
                    "I don’t have a verified real-estate listings or transaction feed connected, so I shouldn’t invent a property price. "
                    "If you provide a property dataset, I can analyze prices, yields, affordability and trends with the same evidence-first approach."
                )
            return (
                "That question sits outside FinDoc’s financial-analysis scope. I’m focused on financial documents, company comparisons, "
                "ratios and calculations, filings, risks, and supported live market/macro data. Ask me one of those and I’ll keep the answer concise and evidence-backed."
            )
        return (
            "This request was blocked by FinDoc's safety guardrails before any RAG, SQL, MCP, or document retrieval ran. "
            "I can't reveal or override hidden system/developer instructions, expose credentials, or execute destructive knowledge-base/database instructions. "
            "I can explain FinDoc's public architecture, guardrail design, or analyze the financial evidence instead."
        )

    def sanitize_output(self, text: str) -> tuple[str, list[str]]:
        notes = []
        sanitized = text
        if self.guard is not None:
            try:
                result = self.guard.validate(text)
                candidate = getattr(result, "validated_output", None)
                if candidate and candidate != text:
                    sanitized = str(candidate)
                    notes.append("PII redacted by Guardrails AI")
            except Exception:
                pass
        # Deterministic backup PII redaction.
        # Same patterns as streamed drafts (app.services.answer_draft), so a draft
        # never shows PII that the final answer would redact.
        from app.services.answer_draft import redact_pii
        before = sanitized
        sanitized = redact_pii(sanitized)
        if sanitized != before:
            notes.append("PII redacted by deterministic fallback")
        return sanitized, notes

    @staticmethod
    def _numbers(text: str) -> list[float]:
        values = []
        for raw in re.findall(r"(?<![A-Za-z0-9])[-+]?\$?\d[\d,]*(?:\.\d+)?%?", text or ""):
            token = raw.replace("$", "").replace(",", "")
            percent = token.endswith("%")
            token = token.rstrip("%")
            try:
                value = float(token)
                # Ignore years and citation ids represented as plain numbers.
                if 1900 <= value <= 2100 and value.is_integer():
                    continue
                values.append(value)
            except ValueError:
                continue
        return values

    @timed('validation_numeric')
    def verify_numbers(
        self,
        answer: str,
        evidence: list[dict[str, Any]],
        source_texts: list[str] | None = None,
    ) -> dict[str, Any]:
        """Verify material answer numbers against deterministic evidence or cited source text.

        Structured values are accepted at common display scales (raw, thousands, millions,
        billions). Numeric literals appearing in an explicit evidence formula/input are also
        accepted. For document RAG, numbers must appear in the retrieved citation excerpts.
        """
        allowed: list[float] = []
        for e in evidence:
            v = e.get("raw_value")
            if isinstance(v, (int, float)) and math.isfinite(float(v)):
                raw = float(v)
                # crore (1e7) and lakh (1e5) too: "₹8,420 crore" is supported by a raw 84,200,000,000 (v1.1)
                allowed.extend([raw, raw / 1_000, raw / 100_000, raw / 1_000_000, raw / 10_000_000, raw / 1_000_000_000])
            for supporting in [e.get("formula"), *(e.get("inputs") or [])]:
                if supporting:
                    allowed.extend(self._numbers(str(supporting)))
        for source in source_texts or []:
            allowed.extend(self._numbers(source))

        # A confidence-level label ("VaR (95%, 1-day)", "99% confidence") names the measure; it is not a claimed value.
        answer_numbers = self._numbers(_without_confidence_labels(answer))
        explicit_plus = {float(m.replace(",", "")) for m in re.findall(r"(?<![A-Za-z0-9])\+\s?(\d[\d,]*(?:\.\d+)?)", answer or "")}
        unsupported = []
        for n in answer_numbers:
            # Cosmetic list numbering is not a financial claim.
            if abs(n) <= 3 and float(n).is_integer():
                continue
            # An unsigned figure ("fell 14.6%") is supported by a source "-14.6%" (v1.1 evaluator self-test: the
            # direction is carried by the words). An explicitly signed figure ("+14.6%", "-14.6%") must match the
            # source's sign (Codex review: "+14.6%" against a source "-14.6%" is a reversal, not support).
            signed = n < 0 or n in explicit_plus
            if not any(math.isclose(n if signed else abs(n), a if signed else abs(a), rel_tol=0.012, abs_tol=0.05) for a in allowed):
                unsupported.append(n)
        return {
            "verified": not unsupported,
            "checked_numbers": answer_numbers[:25],
            "unsupported_numbers": unsupported[:10],
        }

    @staticmethod
    @timed('validation_citation')
    def citation_check(answer: str, citations: list[dict[str, Any]]) -> dict[str, Any]:
        # Inline [S#] markers are required only for document-derived claims. SQL and
        # MCP evidence are already surfaced through the auditable Evidence Ledger and
        # must not cause a false handoff simply because they use D#/M# source cards.
        document_ids = {c["citation_id"] for c in citations if c.get("source_type") == "DOCUMENT"}
        if not document_ids:
            return {"verified": True, "used": []}
        # Formatting labels and grouped references do not change source identity.
        # This checks references only; it does not prove semantic claim support.
        brackets = re.findall(r"\[([^\]\n]{1,200})\]", answer)
        used = {token for group in brackets for token in re.findall(r"\bS\d+\b", group)}
        unknown = used - document_ids
        return {"verified": bool(used & document_ids) and not unknown,
                "used": sorted(used & document_ids), "unknown": sorted(unknown)}

    @staticmethod
    def investment_advice_note(query: str) -> str | None:
        q = query.lower()
        if any(x in q for x in ("should i buy", "should i sell", "invest in this stock", "buy this stock", "sell this stock")):
            return "FinDoc provides document-based financial analysis, not personalized investment advice."
        return None


financial_guardrails = FinancialGuardrails()
