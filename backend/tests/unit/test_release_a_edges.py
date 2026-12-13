import pytest
from sqlalchemy import create_engine
from app.data.listing_status import investment_subject,unlisted_investment
from test_conversation_followups import chat_db,ask


@pytest.mark.parametrize("question",["I want to invest in Jio Platforms","Invest in Reliance Jio","Can I buy shares in Jio Platforms?"])
def test_unlisted_catalog_is_independent_of_question_wording(question):
    issuer=unlisted_investment(question)
    assert issuer['listing']=='unlisted' and issuer['parent_symbol']=='RELIANCE'


def test_unknown_company_is_researched_and_never_guessed_unlisted(monkeypatch):
    from app.chat import router,models
    monkeypatch.setattr(models,'chat_model',lambda *a:(_ for _ in ()).throw(AssertionError('No planner needed')))
    assert unlisted_investment('Invest in Fixture Company') is None
    result=router.decide('Invest in Fixture Company')
    assert result.route=='research' and result.plan.calls[0].tool=='web_search'
    assert router.decide('Invest in TCS').plan.calls[0].tool=='company_research'
    assert investment_subject('Invest 5 lakh for 3 years in TCS') is None


def test_unlisted_answer_has_no_false_document_denial(chat_db,monkeypatch):
    from app.services import orchestrator_service as orch
    monkeypatch.setattr(orch,'_resolve_document_scope',lambda *a,**k:(_ for _ in ()).throw(AssertionError('No document lookup')))
    value=ask('I want to invest in Jio Platforms')
    assert value.ok and 'unlisted' in value.answer and 'Reliance Industries' in value.answer
    assert len(value.followups)==4 and 'no evidence' not in value.answer.lower() and not value.citations


def test_missing_optional_demo_tables_return_200_empty_year(monkeypatch):
    from app.services import dashboard_service as service
    from app.api import routes
    from app.services.auth_service import get_current_user,CurrentUser
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    engine=create_engine('sqlite://')
    monkeypatch.setattr(service,'engine',engine)
    app=FastAPI();app.get('/api/dashboard')(routes.get_dashboard)
    app.dependency_overrides[get_current_user]=lambda:CurrentUser('fixture','fixture',None,'Analyst')
    with TestClient(app) as client:
        result=client.get('/api/dashboard?year=2031')
        assert result.status_code==200
        data=result.json()
        assert data['empty'] and data['year']==2031 and data['message']=='No data for this year yet'
        assert all(value is None for value in data['kpis'].values()) and not data['revenue_trend']
    engine.dispose()


def test_real_database_outage_is_not_disguised_as_empty(monkeypatch):
    from app.services import dashboard_service as service
    from sqlalchemy.exc import OperationalError
    class Broken:
        def connect(self):raise OperationalError('fixture',{},ConnectionError('fixture'))
    monkeypatch.setattr(service,'engine',Broken())
    with pytest.raises(OperationalError):service.dashboard(year=2031)


def test_known_model_failure_never_becomes_no_evidence():
    from app.services.provider_health import propagate,ProviderUnavailable
    class FixtureError(Exception):status_code=404
    with pytest.raises(ProviderUnavailable):propagate(FixtureError('fixture'),'nl2sql')
    assert propagate(ValueError('fixture validation'),'nl2sql') is None


def test_added_gold_uses_only_shared_free_rules(monkeypatch):
    from app.services.evaluation import chat_eval
    from app.chat import models
    monkeypatch.setattr(models,'chat_model',lambda *a:(_ for _ in ()).throw(AssertionError('No paid evaluation')))
    gold=chat_eval.load_gold();gold={**gold,'cases':[case for case in gold['cases'] if case['id'].startswith(('greet-fast-','listing-'))]}
    records=chat_eval.offline_records(gold)
    assert len(records)==28
    assert all(chat_eval.score_case(case,record,gold.get('defaults'))['passed'] for case,record in zip(gold['cases'],records))
