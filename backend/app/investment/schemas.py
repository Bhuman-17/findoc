from typing import Literal
from pydantic import BaseModel, Field, model_validator
from app.finance.valuation import ValuationInput

class Holding(BaseModel):
    document_id: str | None = None
    label: str = Field(min_length=1, max_length=180)
    weight: float = Field(ge=0, le=100)

class MarketPreferences(BaseModel):
    symbols: list[str] = Field(default_factory=lambda:['RELIANCE','TCS','HDFCBANK'], min_length=1, max_length=5)
    sectors: list[str] = Field(default_factory=list, max_length=12)
    history_source: Literal['auto','public','provider'] = Field(default='auto', description='Public adjusted BSE history first with configured-provider fallback; public disables API-key provider calls.')
    fundamentals_source: Literal['public_reports','provider'] = 'public_reports'
    report_documents: dict[str,str] = Field(default_factory=dict,max_length=5,description='Optional selected-symbol to authorized uploaded-report ID bindings.')
    horizon_months: int = Field(default=36, ge=1, le=120)
    lookback_years: int = Field(default=5, ge=2, le=10)
    web_research: bool = Field(default=True, description='False skips the dated web/news research agent (v1 Board "Use web research" chip).')
    annual_risk_free_rate_pct: float | None = Field(default=None,ge=-20,le=100,allow_inf_nan=False)
    investment_amount: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    weights: dict[str,float] = Field(default_factory=dict, max_length=6, description='Explicit USER holdings as percentages from zero to one hundred, totaling one hundred. Use an empty object when the user gave no percentage holdings; never infer fractional weights.')

    @model_validator(mode='after')
    def validate_market(self):
        from .universe import canonical_symbol
        supplied=set(self.model_fields_set)
        self.symbols=list(dict.fromkeys(canonical_symbol(s) for s in self.symbols))
        self.report_documents={canonical_symbol(k):v for k,v in self.report_documents.items()}
        if set(self.report_documents)-set(self.symbols):raise ValueError('Report bindings must refer to selected companies.')
        import re
        if any(not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',v) for v in self.report_documents.values()) or len(set(self.report_documents.values()))!=len(self.report_documents):raise ValueError('Each company needs a distinct valid report identifier.')
        self.weights={(canonical_symbol(k) if k.upper()!='CASH' else 'CASH'):v for k,v in self.weights.items()}
        if self.weights:
            import math
            if any(not math.isfinite(v) or v<0 or v>100 for v in self.weights.values()) or abs(sum(self.weights.values())-100)>1e-6:
                raise ValueError('Explicit market weights must be finite, nonnegative and total 100%.')
            if set(self.weights)-set(self.symbols)-{'CASH'}:raise ValueError('Market weights must refer to selected companies.')
        self.__pydantic_fields_set__=supplied
        return self


class DiscoveryRequest(BaseModel):
    query: str = Field(default='',max_length=2500)
    sectors: list[str] = Field(default_factory=list,max_length=12)
    symbols: list[str] = Field(default_factory=list,max_length=5)


class BoardRequest(BaseModel):
    valuation_scenario: ValuationInput | None = None
    objective: str = Field(min_length=8, max_length=2500)
    source_mode: Literal['reports','indian_market'] = 'reports'
    market_preferences: MarketPreferences | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=5)
    scope_mode: Literal['AUTO','CURRENT','COMPARE','ALL'] = 'AUTO'
    selected_document_id: str | None = None
    conversation_id: str | None = None
    financial_evidence_choice: Literal['automatic','price_only'] = 'automatic'
    parent_run_id: str | None = Field(default=None,min_length=1,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')
    horizon: str = Field(default='long-term', max_length=100)
    risk_preference: Literal['conservative','balanced','aggressive','all'] = 'all'
    holdings: list[Holding] = Field(default_factory=list, max_length=6)
    allow_market: bool = False
    market_query: str = Field(default='', max_length=200)
    demand_shock_pct: float | None = Field(default=None,ge=0,le=100,allow_inf_nan=False,description='Explicit hypothetical demand decline; not a forecast or reported financial fact.')
    qa_reasoning_fixture: bool = False
    qa_scenario: Literal['none','conflict_once','persistent_conflict','provider_outage','interrupt_once','definition_conflict_once'] = 'none'
    @model_validator(mode='before')
    @classmethod
    def reject_unsupported_investment_method(cls,value):
        from app.services.guardrails import financial_guardrails
        if isinstance(value,dict):
            scenario=value.get('valuation_scenario')
            if isinstance(scenario,dict):
                for field in ('company','assumption_label'):
                    security=financial_guardrails.check_security(str(scenario.get(field,'')))
                    if not security.allowed:raise ValueError(security.reason)
            for key in ('objective', 'market_query', 'horizon'):
                if value.get(key):
                    security=financial_guardrails.check_security(str(value[key]))
                    if not security.allowed:raise ValueError(security.reason)
        from app.services.market_intents import investment_method_answer
        if isinstance(value,dict) and value.get('source_mode')=='indian_market':
            objective=str(value.get('objective',''))
            method=investment_method_answer(objective)
            # A fund question is answered by Board v2's Mutual Fund agent, not refused as an unknown company.
            from .extended import fund_names
            from app.services.chat_agent import named_companies
            if method and not (fund_names(objective) and not named_companies(objective)):raise ValueError(method)
        return value

    @model_validator(mode='after')
    def bounds(self):
        from .request_binding import requested_risk
        import re
        shock=re.search(r'(\d+(?:\.\d+)?)\s*%\s*(?:reduction|decline|drop|fall|decrease)\s+in\s+(?:automotive\s+)?demand',self.objective,re.I)
        if shock:
            value=float(shock.group(1))
            if not 0<=value<=100:raise ValueError('Demand decline must be between zero and one hundred percent.')
            self.demand_shock_pct=value
        explicit_risk=requested_risk(self.objective)
        if explicit_risk:self.risk_preference=explicit_risk
        self.document_ids = list(dict.fromkeys(self.document_ids))
        if self.source_mode=='reports' and not self.document_ids:raise ValueError('Select at least one authorized report.')
        if self.source_mode=='indian_market':
            if self.scope_mode=='CURRENT':raise ValueError('Selected Only excludes external Indian-market research.')
            if self.holdings:raise ValueError('Indian-market mode uses market preferences for holdings.')
            if self.market_preferences is None:self.market_preferences=MarketPreferences()
            from .request_binding import bind_market_request
            from .extended import fund_names
            from app.services.chat_agent import named_companies
            # Fund-only questions skip stock binding: the v2 plan answers them with the Mutual Fund agent.
            if not (fund_names(self.objective) and not named_companies(self.objective)):
                self.market_preferences=MarketPreferences.model_validate(bind_market_request(self.objective,self.market_preferences.model_dump()))
            if self.valuation_scenario:
                from .universe import UNIVERSE
                identities={x.casefold() for symbol in self.market_preferences.symbols for x in (symbol,UNIVERSE[symbol]['name'])}
                if self.valuation_scenario.company.casefold() not in identities:
                    raise ValueError('The valuation scenario company must exactly match a selected issuer name or symbol.')
            bound=list(self.market_preferences.report_documents.values())
            if self.document_ids and set(self.document_ids)!=set(bound):raise ValueError('Market document IDs must exactly match explicit company report bindings.')
            self.document_ids=bound
            self.horizon=f"{self.market_preferences.horizon_months} months"
            if self.qa_reasoning_fixture or self.qa_scenario!='none':raise ValueError('Market research does not accept report QA fixtures.')
        if self.scope_mode == 'CURRENT' and (len(self.document_ids)!=1 or self.document_ids[0]!=self.selected_document_id):
            raise ValueError('Selected Only permits exactly the selected document')
        if self.holdings:
            if abs(sum(h.weight for h in self.holdings)-100)>0.000001:
                raise ValueError('Hypothetical holdings must sum to 100%')
            ids=[h.document_id for h in self.holdings if h.document_id]
            if len(ids)!=len(set(ids)) or any(i not in self.document_ids for i in ids):
                raise ValueError('Holdings must reference distinct selected documents')
            if any(not h.document_id and h.label.lower()!='cash' for h in self.holdings):
                raise ValueError('Only cash may have no document')
        return self

class IntentRequest(BaseModel):
    time_zone: str = Field(default='Asia/Kolkata',max_length=80)
    query: str = Field(min_length=1, max_length=2500)
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    scope_mode: Literal['AUTO','CURRENT','COMPARE','ALL'] = 'AUTO'
    selected_document_id: str | None = None
    previous_run_id: str | None = None

class SavedRunChoice(BaseModel):
    matched_at: str = ''
    date_basis: str = 'creation time (legacy save date unavailable)'
    run_id: str
    title: str
    created_at: str
    status: str

class IntentResult(BaseModel):
    market_query: str = Field(default='',max_length=200)
    run_choices: list[SavedRunChoice] = Field(default_factory=list,max_length=5)
    action: Literal['evaluate','trace','status','summary','pause','resume','delete','compare','review','deny'] = 'evaluate'
    run_id: str | None = None
    response_message: str = ''
    allow_market: bool | None = None
    source_mode: Literal['reports','indian_market'] = 'reports'
    market_preferences: MarketPreferences | None = None
    risk_preference: Literal["conservative", "balanced", "aggressive", "all"] | None = None
    horizon: str | None = Field(default=None, max_length=100)
    use_previous: bool = False
    investment: bool
    confidence: float = Field(ge=0, le=1)
    document_ids: list[str] = Field(default_factory=list)
    holdings: list[Holding] = Field(default_factory=list)
    clarification: str = ''

class Task(BaseModel):
    agent: Literal['fundamental','market','risk','portfolio']
    purpose: str = Field(min_length=3,max_length=400)
    dependencies: list[str] = Field(default_factory=list)

class Plan(BaseModel):
    tasks: list[Task] = Field(min_length=3,max_length=4)

class Decision(BaseModel):
    action: Literal['tool','finish']
    tool: str = ''
    reason: str = Field(default='',max_length=400)
    finding: str = Field(default='',max_length=1400)

# Compatibility import: saved state shape remains unchanged.
from .state import BoardState
