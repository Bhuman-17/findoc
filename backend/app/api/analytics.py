"""Authenticated calculation endpoints; no caller-supplied source cells or roles."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.settings import settings
from app.finance.portfolio_risk import PortfolioAssumptions
from app.finance.valuation import ValuationInput
from app.investment.schemas import MarketPreferences
from app.services.analytics_service import portfolio_analysis, skill_report, statement_skills, valuation_analysis
from app.services.auth_service import CurrentUser, get_current_user
from app.services.guardrails import financial_guardrails

router = APIRouter(prefix='/api/analytics', tags=['Governed financial analytics'])


class ValuationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scenario: ValuationInput
    save_to_history: bool = False


class PortfolioRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preferences: MarketPreferences
    assumptions: PortfolioAssumptions
    scope_mode: Literal['AUTO','CURRENT','COMPARE','ALL'] = 'AUTO'
    save_to_history: bool = False


class StatementRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    document_ids: list[str] = Field(min_length=1, max_length=5)
    save_to_history: bool = False
    scope_mode: Literal['AUTO','CURRENT','COMPARE','ALL'] = 'AUTO'
    selected_document_id: str | None = None
    question: str = Field(default='',max_length=2500)


def enabled():
    if not settings.financial_intelligence_enabled:
        raise HTTPException(503, 'Shared financial intelligence is disabled.')


def deliver(report: dict, title: str, user: CurrentUser, save: bool, document_ids=None):
    response = {'financial_report': report, 'available': any(s['available'] for s in report['skill_results'])}
    if save:
        # Always create a new owned conversation. No caller can name an unowned
        # conversation or submit a forged "verified" report for persistence.
        from app.services.conversation_service import conversation_service
        response['conversation_id'] = conversation_service.save_report(user.sub,title,report,document_ids or [])
    return response


@router.post('/valuation')
def valuation(request: ValuationRequest, user: CurrentUser = Depends(get_current_user)):
    enabled()
    security = financial_guardrails.check_security(request.scenario.company+' '+request.scenario.assumption_label)
    if not security.allowed:
        raise HTTPException(422, security.reason)
    skill = valuation_analysis(request.scenario.model_dump(mode='json'))
    return deliver(skill_report(skill), 'DCF scenario: '+request.scenario.company+' / '+request.scenario.assumption_label,
        user, request.save_to_history)


@router.post('/portfolio-risk')
def portfolio(request: PortfolioRequest, user: CurrentUser = Depends(get_current_user)):
    enabled()
    if request.scope_mode != 'AUTO':
        raise HTTPException(422, 'Selected Only excludes external market histories. Choose Smart Context for public portfolio risk.')
    if request.preferences.report_documents:
        raise HTTPException(422, 'This market-risk calculation accepts public histories, not uploaded-report bindings.')
    if request.preferences.weights and request.preferences.weights!=request.assumptions.weights:
        raise HTTPException(422,'Conflicting portfolio weight inputs were supplied.')
    try:
        skill = portfolio_analysis(request.preferences.model_dump(), request.assumptions.model_dump())
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from None
    return deliver(skill_report(skill), 'Historical portfolio risk: '+', '.join(request.preferences.symbols),
        user, request.save_to_history)


@router.post('/statements')
def statements(request: StatementRequest, user: CurrentUser = Depends(get_current_user)):
    enabled()
    if request.question.strip():
        security=financial_guardrails.check_security(request.question)
        if not security.allowed:raise HTTPException(422,security.reason)
    from app.api.routes import _assert_document_access
    from app.db.session import SessionLocal
    from app.finance.resolver import resolve_statement_records, MetricResolutionError
    from app.investment.report import FinancialReport, EvidenceAssessment, render_report
    _assert_document_access(request.document_ids, user)
    if request.scope_mode=='CURRENT' and (not request.selected_document_id or set(request.document_ids)!={request.selected_document_id}):
        raise HTTPException(422,'Selected Only permits analysis of the selected report only.')
    records = []
    try:
        with SessionLocal() as db:
            for uid in dict.fromkeys(request.document_ids):
                records.extend(resolve_statement_records(db, uid))
    except MetricResolutionError as exc:
        raise HTTPException(422, str(exc)) from None
    observation = statement_skills({'records':records, 'limitations':[]}, workspace='research', tool_id='report_metrics')
    report = render_report(FinancialReport(conclusion='Statement analysis from your explicitly selected authorized reports. Missing disclosures are unavailable, not adverse findings.',
        assessment=EvidenceAssessment(execution='verified', evidence='limited',
            disclosures=['Ratios require matching periods, scope, currency, unit scale and definitions; missing measures remain unavailable.'])),
        [('research','report_metrics',observation)])
    if request.question.strip():
        from app.services.financial_intelligence import question_answer
        report['conclusion']=question_answer(request.question,report)
    return deliver(report, 'Financial statement and earnings-quality analysis', user, request.save_to_history, request.document_ids)
