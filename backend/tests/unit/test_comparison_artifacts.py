"""Owned comparisons must retain both sources and reject partial authorization."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db.base import Base
from app.db.models import DocumentRecord, DocumentMetric, FinWorkspaceArtifact
from app.fin.actions import service

@pytest.fixture
def setup(monkeypatch):
    engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine,tables=[m.__table__ for m in (DocumentRecord,DocumentMetric,FinWorkspaceArtifact)])
    sessions=sessionmaker(bind=engine,expire_on_commit=False)
    monkeypatch.setattr(service,'SessionLocal',sessions)
    with sessions() as db:
        for uid,owner,unit,values in [('A','alice','EUR',[200,180]),('B','alice','EUR',[400,380]),('C','bob','EUR',[200,220]),('D','alice','USD',[200,220])]:
            db.add(DocumentRecord(document_uid=uid,owner_sub=owner,filename=uid+'.pdf',stored_path='fixture',company_name=uid,status='processed',file_type='pdf'))
            for year,value in zip([2024,2025],values):
                db.add(DocumentMetric(document_uid=uid,company_name=uid,metric_name='Total Revenue',fiscal_year=year,raw_value=value,unit=unit,source_page=2,metadata_json={'period':f'FY{year}','scope':'consolidated'}))
        db.commit()
    yield sessions
    engine.dispose()


def test_comparison_growth_conversion_and_revoked_source(setup):
    request=service.FinActionRequest
    chart=service.execute(request(action_type='create_chart',document_ids=['A','B'],metric_id='revenue',growth=True,years=[2024,2025]),'alice')['artifact']
    assert chart['documentIds']==['A','B']
    assert [s['documentId'] for s in chart['payload']['series']]==['A','B']
    assert chart['payload']['data'][0]['series_0']==-10 and chart['payload']['data'][0]['series_1']==-5
    assert {s['documentId'] for s in chart['payload']['sources']}=={'A','B'}
    converted=service.execute(request(action_type='set_chart_type',artifact_id=chart['artifactId'],chart_kind='bar'),'alice')['artifact']
    assert converted['artifactId']==chart['artifactId'] and converted['payload']['data']==chart['payload']['data']
    assert converted['payload']['series']==chart['payload']['series']
    with setup() as db:
        doc=db.query(DocumentRecord).filter_by(document_uid='B').one();doc.owner_sub='bob';db.commit()
    assert not service.list_artifacts('alice')
    with pytest.raises(HTTPException) as error:
        service.execute(request(action_type='set_chart_type',artifact_id=chart['artifactId']),'alice')
    assert error.value.status_code==404


@pytest.mark.parametrize('ids,expected',[(['A','C'],404),(['A','D'],422)])
def test_comparison_rejects_unowned_source_or_mixed_currency(setup,ids,expected):
    with pytest.raises(HTTPException) as error:
        service.execute(service.FinActionRequest(action_type='create_chart',document_ids=ids,metric_id='revenue'),'alice')
    assert error.value.status_code==expected
    assert not service.list_artifacts('alice')


def test_comparison_table_and_single_period_are_not_zero_filled(setup):
    request=service.FinActionRequest
    table=service.execute(request(action_type='create_table',document_ids=['A','B'],years=[2025]),'alice')['artifact']
    assert [r[2] for r in table['payload']['rows']]==[180,380]
    assert [r[0] for r in table['payload']['rows']]==['A','B']
    with pytest.raises(HTTPException) as error:
        service.execute(request(action_type='create_chart',document_ids=['A','B'],years=[2023,2024,2025]),'alice')
    assert error.value.status_code==422 and '2023' in error.value.detail


def test_selected_only_is_enforced_at_server_boundary_for_create_and_update(setup):
    request=service.FinActionRequest
    with pytest.raises(HTTPException) as error:
        service.execute(request(action_type='create_chart',document_ids=['A','B'],scope_mode='CURRENT',selected_document_id='A'),'alice')
    assert error.value.status_code==422
    chart=service.execute(request(action_type='create_chart',document_ids=['A','B']),'alice')['artifact']
    with pytest.raises(HTTPException) as error:
        service.execute(request(action_type='pin_dashboard_widget',artifact_id=chart['artifactId'],scope_mode='CURRENT',selected_document_id='A'),'alice')
    assert error.value.status_code==422


def test_multi_metric_table_has_all_requested_concepts_and_no_partial_artifact(setup):
    with setup() as db:
        for metric,value in [('EBIT',18),('Net Income',12)]:
            db.add(DocumentMetric(document_uid='A',company_name='A',metric_name=metric,fiscal_year=2025,raw_value=value,unit='EUR',source_page=3,metadata_json={'period':'FY2025','scope':'consolidated'}))
        db.commit()
    request=service.FinActionRequest
    table=service.execute(request(action_type='create_table',document_id='A',metric_ids=['revenue','ebit','net_income'],years=[2025]),'alice')['artifact']
    assert [(row[1],row[3]) for row in table['payload']['rows']]==[('Total Revenue',180),('EBIT',18),('Net Income',12)]
    assert table['payload']['financialContext']['metric_ids']==['revenue','ebit','net_income']
    with pytest.raises(HTTPException) as error:
        service.execute(request(action_type='create_table',document_id='A',metric_ids=['revenue','free_cash_flow'],years=[2025]),'alice')
    assert error.value.status_code==422
    assert len(service.list_artifacts('alice'))==1
