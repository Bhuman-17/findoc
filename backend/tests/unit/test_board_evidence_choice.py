"""Real SQL authorization/evidence checks with controlled missing-provider observations."""
import pytest
from sqlalchemy import select
from app.investment import evidence,report_sources,tools,service
from app.investment.schemas import BoardRequest
from app.investment.models import BoardRun
from app.db.models import DocumentRecord,DocumentChunk
from test_investment_board import board_db


def request(symbol='ITC',**kwargs):
    return BoardRequest(objective=f'Evaluate investing INR 50000 in {symbol} for five years',source_mode='indian_market',market_preferences={'symbols':[symbol]},**kwargs)


def test_missing_statements_return_choices_without_creating_run(board_db,monkeypatch):
    monkeypatch.setattr(report_sources,'company_report',lambda s:{'symbol':s,'available':False,'records':[],'reason':'Source HTTP 403','http_status':403})
    with board_db() as db:
        check=evidence.check_evidence(db,'alice',request())
        assert not check['ready'] and check['missing'][0]['http_status']==403
        assert not list(db.scalars(select(BoardRun)))


def test_price_only_check_does_not_contact_statement_provider(board_db,monkeypatch):
    monkeypatch.setattr(evidence,'fundamentals_observation',lambda *a:pytest.fail('Price-only must not retrieve statements'))
    with board_db() as db:assert evidence.check_evidence(db,'alice',request(financial_evidence_choice='price_only'))['ready']


def test_mixed_company_coverage_still_requires_choice_for_missing_company(board_db,monkeypatch):
    monkeypatch.setattr(report_sources,'company_report',lambda s:{'symbol':s,'available':s=='ITC','records':[{'metricId':'Revenue','evidence':[]}] if s=='ITC' else [],'reason':'Unavailable'})
    r=BoardRequest(objective='Research ITC and ONGC investments',source_mode='indian_market',market_preferences={'symbols':['ITC','ONGC']})
    with board_db() as db:
        result=evidence.check_evidence(db,'alice',r)
        assert not result['ready'] and [m['symbol'] for m in result['missing']]==['ONGC']


def bind(board_db,content,owner='alice'):
    with board_db() as db:
        d=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid=='A'));d.company_name='annual report';d.owner_sub=owner
        c=db.scalar(select(DocumentChunk).where(DocumentChunk.document_uid=='A'));c.chunk_text=content
        db.commit()
    return BoardRequest(objective='Evaluate INR 50000 in ITC for five years',source_mode='indian_market',market_preferences={'symbols':['ITC'],'report_documents':{'ITC':'A'}})


def test_generic_filename_can_bind_only_after_matching_ingested_issuer_content(board_db):
    r=bind(board_db,'ITC Limited. Consolidated annual financial statements FY2025.')
    with board_db() as db:
        result=evidence.check_evidence(db,'alice',r)
        assert result['ready'] and result['companies'][0]['record_count']>=4
        assert r.market_preferences.investment_amount==50000 and r.market_preferences.horizon_months==60
        assert r.document_ids==['A']


def test_wrong_company_upload_does_not_match_or_create_graph(board_db):
    r=bind(board_db,'Wipro Limited. Consolidated financial statements.')
    with board_db() as db:
        with pytest.raises(ValueError,match='could not verify the issuer'):evidence.check_evidence(db,'alice',r)
        assert not list(db.scalars(select(BoardRun)))


def test_foreign_upload_is_not_read_even_when_issuer_matches(board_db):
    r=bind(board_db,'ITC Limited financial statements',owner='bob')
    with board_db() as db:
        with pytest.raises(PermissionError):evidence.check_evidence(db,'alice',r)


def test_incomplete_ingestion_preserves_missing_financial_evidence(board_db):
    from app.db.models import DocumentMetric
    from sqlalchemy import delete
    r=bind(board_db,'ITC Limited annual report; no financial table.')
    with board_db() as db:
        db.execute(delete(DocumentMetric).where(DocumentMetric.document_uid=='A'));db.commit()
        assert not evidence.check_evidence(db,'alice',r)['ready']


def test_ipo_terms_are_not_mistaken_for_financial_statements(board_db,monkeypatch):
    monkeypatch.setattr(report_sources,'company_report',lambda s:{'symbol':s,'available':True,'records':[{'metricId':'IPO floor price','evidence':[]}]})
    with board_db() as db:assert not evidence.check_evidence(db,'alice',request('JIOPLATFORMS'))['ready']


def test_missing_parent_cannot_be_used_for_evidence_check(board_db):
    with board_db() as db:
        with pytest.raises(PermissionError):evidence.check_evidence(db,'alice',request(parent_run_id='foreign'))


def test_explicit_price_only_tool_never_recommends_from_partial_statements(board_db,monkeypatch):
    r=request(financial_evidence_choice='price_only').model_dump()
    with board_db() as db:db.add(BoardRun(run_id='price',owner_sub='alice',status='running',request_json=r,state_json={}));db.commit()
    monkeypatch.setattr(report_sources,'company_report',lambda *a:pytest.fail('User declined company financial research'))
    result=tools.BoardTools('alice','price',r)._invoke('company_fundamentals',{}, {})
    assert not result['available'] and not result['records']
    from app.investment.summary import price_only_assessment
    answer=price_only_assessment(r,{'findings':{'fundamental':{'observations':{'company_fundamentals':result}}}})
    assert 'You chose price-history-only' in answer and 'not an investment recommendation' in answer


@pytest.mark.parametrize('symbol,unit',[('WIPRO','INR million'),('CIPLA','INR crore')])
def test_new_statement_readers_keep_years_units_and_page_identity(symbol,unit):
    spec=report_sources.REPORTS[symbol]
    text='\n'.join([spec.heading,spec.unit_heading,' '.join(spec.year_headers),*[f'{label} 123.50 100.25' for label,_ in spec.rows]])
    records=report_sources.parse_statement(symbol,text)
    assert records[0]['value']==123.5 and records[1]['value']==100.25
    assert records[0]['unit']==unit and records[0]['period']=='FY2026'
    assert records[0]['evidence'][0]['page']==spec.page
    with pytest.raises(ValueError):report_sources.parse_statement(symbol,text.replace(spec.year_headers[0],'2030'))


def test_http_preflight_is_authenticated_and_does_not_create_runs(board_db,monkeypatch):
    from test_indian_market import client_for
    monkeypatch.setattr(report_sources,'company_report',lambda s:{'symbol':s,'available':False,'records':[],'reason':'Controlled timeout'})
    with client_for(board_db,monkeypatch) as client:
        result=client.post('/api/board/evidence-check',json=request().model_dump())
        assert result.status_code==200 and not result.json()['ready']
        assert client.get('/api/board/runs').json()==[]
        assert client.post('/api/board/evidence-check',json=request(parent_run_id='foreign').model_dump()).status_code==404


def test_power_grid_company_and_holdings_use_same_verified_identity():
    from app.investment.request_binding import bind_market_request
    from app.investment.schemas import MarketPreferences
    prefs=bind_market_request('Evaluate INR 110000 in Power Grid for six years',MarketPreferences().model_dump())
    assert prefs['symbols']==['POWERGRID'] and prefs['investment_amount']==110000 and prefs['horizon_months']==72
    prefs=bind_market_request('Research 50% Power Grid and 50% cash',prefs)
    assert prefs['weights']=={'POWERGRID':50,'CASH':50}


@pytest.mark.parametrize('content,expected',[
    ('Jio Platforms Limited. Consolidated annual financial statements.',True),
    ('Jio Financial Services Limited. Consolidated annual financial statements.',False),
    ('Reliance Industries Limited. Consolidated annual financial statements.',False),
])
def test_jio_upload_uses_legal_identity_without_confusing_group_or_other_jio_issuer(board_db,content,expected):
    bind(board_db,content)
    with board_db() as db:
        doc=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid=='A'))
        assert report_sources.document_identity(db,doc,'JIOPLATFORMS') is expected
