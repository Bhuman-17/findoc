"""Regressions from the 15 October browser acceptance baseline; no live providers."""
from app.services.document_financial_service import _years
from app.services.guardrails.financial import FinancialGuardrails
from app.services.orchestrator_service import _citations_for_sql
from app.services.sql_service import SQLResult


def test_compact_fiscal_years_are_not_lost_to_dashboard_default():
    assert _years('Calculate growth from FY2024 to FY2025') == [2024, 2025]
    assert _years('Compare 2023 and FY 2025') == [2023, 2025]
    assert _years("FY'25") == [2025]


def test_numeric_verifier_never_reads_suffix_of_fiscal_year_or_citation():
    result = FinancialGuardrails().verify_numbers(
        'For FY2025, revenue was EUR 145.6bn [S12].',
        [{'raw_value': 145600000000}],
    )
    assert result['verified'], result
    assert result['checked_numbers'] == [145.6]
    assert not FinancialGuardrails().verify_numbers(
        'For FY2025, revenue was EUR 999.9bn.', [{'raw_value': 145600000000}],
    )['verified']


def test_sql_citations_retain_document_and_page_and_never_merge_companies():
    result = SQLResult('SELECT synthetic', [], [
        {'source': 'financial table page 2', 'document_id': 'M', 'source_page': 2},
        {'source': 'financial table page 2', 'document_id': 'B', 'source_page': 2},
    ])
    citations = _citations_for_sql(result)
    assert [(c.document_id, c.page_number) for c in citations] == [('M', 2), ('B', 2)]

def test_different_segments_do_not_become_same_definition_conflicts():
    from app.db.models import DocumentMetric
    from app.domain.financial.resolver import identity
    def metric(segment, amount):
        return DocumentMetric(document_uid='synthetic', company_name='Example', metric_name='Total Revenue',
            fiscal_year=2025, raw_value=amount, unit='EUR', is_derived=False,
            metadata_json={'period':'FY2025','scope':'segment','segment':segment})
    automotive, finance = metric('Automotive', 100), metric('Financial Services', 30)
    assert identity(automotive) != identity(finance)
    duplicate = metric('Automotive', 99)
    assert identity(automotive) == identity(duplicate)  # True same-definition conflicts remain detectable.


def test_derived_and_reported_are_distinct_financial_bases():
    from app.db.models import DocumentMetric
    from app.domain.financial.resolver import identity
    common = dict(document_uid='synthetic',company_name='Example',metric_name='Free Cash Flow',
                  fiscal_year=2025,unit='EUR',metadata_json={'scope':'consolidated'})
    assert identity(DocumentMetric(**common,raw_value=7,is_derived=False)) != identity(DocumentMetric(**common,raw_value=8,is_derived=True))

def test_review_question_is_not_an_escalation_request():
    from app.services.router_service import query_router
    assert query_router.route('Calculate gross margin and explain whether Human Review is required.').route != 'HANDOFF'
    assert query_router.route('Please escalate this to human review.').route == 'HANDOFF'


def test_selected_only_never_substitutes_another_company():
    from app.services.orchestrator_service import _source_scope_limitation
    assert _source_scope_limitation('Using Mercedes, provide BMW profit', ['M'], ['M','B'], 'CURRENT')
    assert _source_scope_limitation('Compare Mercedes and BMW', ['M'], ['M','B'], 'AUTO') is None
    assert _source_scope_limitation("Give profit of a company whose report I haven't uploaded", ['M'], [], 'CURRENT')


def test_owned_chart_conversion_and_growth_preserve_points_and_permissions(monkeypatch):
    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from fastapi import HTTPException
    from app.db.base import Base
    from app.db.models import DocumentRecord, DocumentMetric, FinWorkspaceArtifact, Conversation, Message
    from app.fin.actions import service
    from app.services import document_financial_service as financial
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread':False})
    tables=[m.__table__ for m in (DocumentRecord,DocumentMetric,FinWorkspaceArtifact,Conversation,Message)]
    Base.metadata.create_all(engine,tables=tables)
    sessions=sessionmaker(bind=engine,expire_on_commit=False)
    monkeypatch.setattr(service,'SessionLocal',sessions)
    monkeypatch.setattr(financial,'SessionLocal',sessions)
    with sessions() as db:
        db.add(DocumentRecord(document_uid='example',owner_sub='alice',filename='synthetic.pdf',stored_path='fixture',company_name='Example',status='processed',file_type='pdf',fiscal_year=2025))
        for year,value in [(2024,200),(2025,180)]:
            db.add(DocumentMetric(document_uid='example',company_name='Example',metric_name='Total Revenue',fiscal_year=year,raw_value=value,unit='EUR',source_page=2,metadata_json={'period':f'FY{year}','scope':'consolidated'}))
        db.commit()
    request=service.FinActionRequest
    chart=service.execute(request(action_type='create_chart',document_id='example',metric_id='revenue'),'alice')['artifact']
    converted=service.execute(request(action_type='set_chart_type',artifact_id=chart['artifactId'],chart_kind='bar',show_growth=True),'alice')['artifact']
    assert converted['artifactId']==chart['artifactId']
    assert [(p['period'],p['value'],p['evidence']) for p in converted['payload']['data']]==[(p['period'],p['value'],p['evidence']) for p in chart['payload']['data']]
    assert converted['payload']['data'][1]['yoyGrowth']==-10
    pinned=service.execute(request(action_type='pin_dashboard_widget',artifact_id=chart['artifactId'],title='Revenue review'),'alice')['artifact']
    assert pinned['pinned'] and pinned['title']=='Revenue review' and pinned['kind']=='bar'
    assert service.list_artifacts('alice',pinned=True)[0]['artifactId']==chart['artifactId']
    with pytest.raises(HTTPException) as exc:
        service.execute(request(action_type='set_chart_type',artifact_id=chart['artifactId'],chart_kind='line'),'bob')
    assert exc.value.status_code==404
    with pytest.raises(HTTPException) as missing:
        service.execute(request(action_type='create_chart',document_id='example',metric_id='revenue',years=[2023,2024,2025]),'alice')
    assert missing.value.status_code==422 and '2023' in missing.value.detail
    growth=financial.document_financial.query('Calculate revenue growth from FY2024 to FY2025', 'example', 2025)
    derived=next(e for e in growth.evidence if e['metric']=='Revenue Growth' and e['source_type']=='CALCULATOR')
    assert derived['raw_value']==-10 and '200' in derived['formula'] and '180' in derived['formula']
    assert {e['period'] for e in growth.evidence if e['metric']=='Total Revenue'}=={'FY2024','FY2025'}
    engine.dispose()
