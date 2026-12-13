"""Public-report/owned-upload boundaries and actual financial/graph integration."""
from dataclasses import replace
from pathlib import Path
import hashlib
import copy
from types import SimpleNamespace
import pytest
import pymupdf
from sqlalchemy import select
from app.investment import report_sources as reports,market_analysis as analysis,agents,service,tools
from app.investment.models import BoardRun,BoardToolCall
from app.investment.schemas import MarketPreferences,BoardRequest
from app.db.models import DocumentRecord
from test_investment_board import board_db,drive
from test_indian_market import histories,client_for


def statement(symbol='RELIANCE'):
    spec=reports.REPORTS[symbol]
    return '\n'.join([spec.identity,spec.heading,'(INR in crore)',' '.join(spec.year_headers),
        *[f'{label}   25   {100+i}   {90+i}' for i,(label,_) in enumerate(spec.rows)]])


@pytest.fixture
def reviewed_pdf(monkeypatch,tmp_path):
    text=statement();pdf=pymupdf.open();page=pdf.new_page(width=1400,height=1100);page.insert_text((30,40),text,fontsize=10)
    raw=pdf.tobytes();pdf.close()
    spec=replace(reports.REPORTS['RELIANCE'],page=1,printed_page='fixture',sha256=hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(reports,'REPORTS',{'RELIANCE':spec});monkeypatch.setattr(reports,'CACHE_DIR',tmp_path/'cache')
    return raw,spec


def test_full_annual_reader_precedes_results_excerpt_without_mixing_periods(monkeypatch):
    from app.data import nse_filings
    annual={'available':True,'symbol':'TCS','filing_year':2026,'statement_coverage':{'income':'verified','cashflow':'verified'},
            'records':[{'symbol':'TCS','metricId':'Operating Cash Flow','period':'FY2026','value':50,'unit':'INR crore',
                        'evidence':[{'page':100,'sha256':'a'*64}]}],'limitations':['Synthetic annual fixture']}
    monkeypatch.setattr(nse_filings,'company_filing',lambda symbol:copy.deepcopy(annual))
    monkeypatch.setattr(reports,'_verified_bytes',lambda *args:pytest.fail('A supported annual filing should supersede the shorter excerpt'))
    result=reports.company_report('TCS')
    assert result['records']==annual['records'] and result['statement_coverage']['cashflow']=='verified'
    assert result['source_attempts'][0]['available']
    # A newer pinned result must not silently be replaced with an older annual filing.
    annual['filing_year']=2025
    monkeypatch.setattr(reports,'_verified_bytes',lambda *args:(_ for _ in ()).throw(ValueError('Fixture excerpt unavailable')))
    assert not reports.company_report('TCS')['available']


def test_report_parser_distinguishes_years_metric_definitions_and_note_ids():
    result=reports.parse_statement('RELIANCE',statement())
    assert len(result)==10
    assert result[0]['value']==100 and result[1]['value']==90
    assert result[0]['period']=='FY2026' and result[1]['period']=='FY2025'
    assert result[0]['unit']=='INR crore' and result[0]['scope']=='consolidated'
    assert result[2]['metricId']=='Gross Revenue' and result[0]['metricId']=='Revenue from Operations'
    assert result[0]['evidence'][0]['page']==15 and result[0]['evidence'][0]['printed_page']=='198'


@pytest.mark.parametrize('bad',[
    lambda t:t.replace('in crore','in million'),
    lambda t:t.replace('2025-26 2024-25','2024-25 2025-26'),
    lambda t:t+'\nRevenue from Operations 200 100',
    lambda t:t.replace('Revenue from Operations','Revenue omitted'),
    lambda t:t.replace('25   100   90','25   100   90   80'),
    lambda t:t.replace('Consolidated Statement of Profit and Loss','Standalone Statement of Profit and Loss'),
])
def test_report_parser_refuses_changed_or_ambiguous_source_layout(bad):
    with pytest.raises(ValueError):reports.parse_statement('RELIANCE',bad(statement()))


def test_hash_verified_cache_produces_page_backed_observations_without_network(reviewed_pdf,monkeypatch):
    raw,spec=reviewed_pdf;reports.CACHE_DIR.mkdir()
    (reports.CACHE_DIR/('RELIANCE-'+spec.sha256[:12]+'.pdf')).write_bytes(raw)
    monkeypatch.setattr(reports.httpx,'Client',lambda **kwargs:pytest.fail('Valid cached public report must not refetch'))
    result=reports.company_report('RELIANCE')
    assert result['available'] and len(result['records'])==10
    assert all(e['sha256']==spec.sha256 for r in result['records'] for e in r['evidence'])


def test_changed_pdf_hash_is_not_accepted_as_reviewed_report(reviewed_pdf):
    raw,spec=reviewed_pdf;reports.CACHE_DIR.mkdir()
    (reports.CACHE_DIR/('RELIANCE-'+spec.sha256[:12]+'.pdf')).write_bytes(raw+b'changed')
    assert not reports.company_report('RELIANCE')['available']


def test_unapproved_source_url_is_rejected_without_network(reviewed_pdf,monkeypatch):
    _,spec=reviewed_pdf
    monkeypatch.setattr(reports,'REPORTS',{'RELIANCE':replace(spec,url='http://127.0.0.1/internal')})
    monkeypatch.setattr(reports.httpx,'Client',lambda **kwargs:pytest.fail('No request to an unapproved host'))
    assert not reports.company_report('RELIANCE')['available']


def test_public_source_mode_never_calls_subscription_provider(monkeypatch):
    monkeypatch.setattr(analysis,'company_fundamentals',lambda *args:pytest.fail('No premium fundamentals call'))
    monkeypatch.setattr(reports,'company_report',lambda symbol:{'available':False,'symbol':symbol,'records':[],'reason':'Explicit fixture missing source'})
    result=analysis.fundamentals_observation(MarketPreferences(symbols=['RELIANCE']).model_dump())
    assert not result['available'] and 'Explicit fixture' in result['limitations'][0]


def test_market_report_bindings_are_explicit_selected_and_distinct():
    r=BoardRequest(objective='Analyze Indian companies',source_mode='indian_market',market_preferences={'symbols':['RELIANCE'],'report_documents':{'RELIANCE':'A'}})
    assert r.document_ids==['A']
    with pytest.raises(ValueError):BoardRequest(objective='Analyze Indian companies',source_mode='indian_market',document_ids=['B'],market_preferences={'symbols':['RELIANCE'],'report_documents':{'RELIANCE':'A'}})
    with pytest.raises(ValueError):MarketPreferences(symbols=['RELIANCE'],report_documents={'TCS':'A'})
    with pytest.raises(ValueError):MarketPreferences(symbols=['RELIANCE','TCS'],report_documents={'RELIANCE':'A','TCS':'A'})


def test_uploaded_fundamentals_keep_resolver_units_and_real_source_pages(board_db,monkeypatch):
    with board_db() as db:
        doc=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid=='A'));doc.company_name='Reliance Industries Limited';db.commit()
    pref=MarketPreferences(symbols=['RELIANCE'],report_documents={'RELIANCE':'A'})
    with client_for(board_db,monkeypatch) as client:
        response=client.post('/api/board/fundamentals-preview',json=pref.model_dump())
        assert response.status_code==200
        data=response.json();assert data['available']
        assert all(r['unit']=='EUR' for r in data['records']) # Synthetic DB facts are not relabelled INR.
        assert all(e['documentId']=='A' and e['page']==2 for r in data['records'] for e in r['evidence'])


def test_foreign_and_wrong_company_bindings_never_leak_metrics(board_db,monkeypatch):
    with client_for(board_db,monkeypatch) as client:
        for uid,status in [('C',404),('A',422)]:
            body=MarketPreferences(symbols=['RELIANCE'],report_documents={'RELIANCE':uid}).model_dump()
            assert client.post('/api/board/fundamentals-preview',json=body).status_code==status
            assert client.post('/api/board/market-preview',json=body).status_code==status
        request=BoardRequest(objective='Evaluate Reliance report',source_mode='indian_market',market_preferences={'symbols':['RELIANCE'],'report_documents':{'RELIANCE':'A'}})
        assert client.post('/api/board/runs',json=request.model_dump()).status_code==422


def test_public_preview_works_without_prices_models_or_paid_provider(board_db,monkeypatch):
    monkeypatch.setattr(analysis,'company_fundamentals',lambda *args:pytest.fail('No paid provider'))
    monkeypatch.setattr(reports,'company_report',lambda s:{'available':True,'symbol':s,'records':reports.parse_statement(s,statement(s)),'limitations':['Explicit synthetic report fixture']})
    with client_for(board_db,monkeypatch) as client:
        assert client.get('/api/board/public-reports').status_code==200
        result=client.post('/api/board/fundamentals-preview',json={'symbols':['RELIANCE']})
        assert result.status_code==200 and len(result.json()['records'])==10


def test_annual_report_fundamental_tool_drives_real_graph_and_persists_evidence(board_db,histories,monkeypatch):
    request=BoardRequest(objective='Evaluate Reliance and HDFC annual statements with price-history limits',source_mode='indian_market',market_preferences={'symbols':['RELIANCE','HDFCBANK'],'fundamentals_source':'public_reports'}).model_dump()
    monkeypatch.setattr(reports,'company_report',lambda s:{'available':True,'symbol':s,'records':reports.parse_statement(s,statement(s)),'limitations':['Synthetic fixture source; actual parser and graph']})
    original=agents.model_json
    def model(instruction,data,schema):
        if schema is agents.Synthesis:return schema(recommendation='Use the annual statements for fundamental context and treat historical price scenarios as conditional estimates. Bank income and industrial revenue differ.',evidence_document_ids=[],evidence_market_symbols=['RELIANCE','HDFCBANK'])
        return original(instruction,data,schema)
    monkeypatch.setattr(agents,'model_json',model)
    with board_db() as db:
        db.add(BoardRun(run_id='run',owner_sub='alice',request_json=request,state_json={},status='running'));db.commit()
    state=drive(request)
    assert state['status']=='limited' and all(t['status']=='validated' for t in state['tasks'].values())
    assert state['findings']['fundamental']['observations']['company_fundamentals']['records']
    with board_db() as db:
        tool=db.scalar(select(BoardToolCall).where(BoardToolCall.tool=='company_fundamentals'))
        assert tool.observation['records'][0]['evidence'][0]['source_type']=='public_annual_report'


def test_return_explanation_matches_numeric_projection_and_retains_assumptions(histories):
    result=analysis.allocations(histories,'balanced');s=result['scenarios'][0];basis=s['estimate_basis']
    expected=((1+basis['weighted_mean_weekly_return_pct']/100)**basis['period_weeks']-1)*100
    assert s['estimated_horizon_return_pct']==pytest.approx(expected)
    assert not basis['fundamentals_used_in_return_estimate'] and basis['cash_return_pct']==0
    assert basis['observations']==result['observations'] and basis['history_end']==result['as_of']


def test_bounded_download_is_cached_and_parsed_without_repeat_request(reviewed_pdf,monkeypatch):
    raw,_=reviewed_pdf
    class Response:
        headers={'content-length':str(len(raw))}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):pass
        def iter_bytes(self):yield raw
    class Client:
        calls=0
        def __init__(self,**kwargs):assert kwargs['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def stream(self,method,url):Client.calls+=1;return Response()
    monkeypatch.setattr(reports.httpx,'Client',Client)
    assert reports.company_report('RELIANCE')['available']
    assert reports.company_report('RELIANCE')['available'] and Client.calls==1


@pytest.mark.parametrize('condition',['redirect','forbidden','oversize'])
def test_download_refuses_redirect_access_denial_and_oversize_without_values(reviewed_pdf,monkeypatch,condition):
    import httpx
    class Response:
        headers={'content-length':str(reports.MAX_BYTES+1) if condition=='oversize' else '0'}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):
            if condition!='oversize':raise httpx.HTTPStatusError('fixture',request=httpx.Request('GET','https://www.ril.com/fixture'),response=httpx.Response(302 if condition=='redirect' else 403))
        def iter_bytes(self):pytest.fail('Rejected sources must not be consumed')
    class Client:
        def __init__(self,**kwargs):assert kwargs['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def stream(self,*args):return Response()
    monkeypatch.setattr(reports.httpx,'Client',Client)
    result=reports.company_report('RELIANCE')
    assert not result['available'] and result['records']==[]


@pytest.mark.parametrize('symbol', ['TCS','TATASTEEL'])
def test_exchange_results_keep_annual_consolidated_columns_and_metric_definitions(symbol):
    spec=reports.REPORTS[symbol]
    # Synthetic reviewed-layout fixture: quarter and India values differ from
    # annual consolidated values, so taking the wrong columns cannot pass.
    rows=[' '.join([label,*(['11']*(spec.numeric_columns-2)),'321','123']) for label,_ in spec.rows]
    text='\n'.join([spec.heading,'( crore)',spec.column_heading,*spec.year_headers,*rows])
    result=reports.parse_statement(symbol,text)
    assert len(result)==2*len(spec.rows)
    assert [(r['period'],r['value']) for r in result[:2]]==[('FY2026',321),('FY2025',123)]
    assert all(r['scope']=='consolidated' and r['evidence'][0]['page']==spec.page for r in result)
    assert all(r['evidence'][0]['url'].startswith('https://archives.nseindia.com/') for r in result)
    if symbol=='TATASTEEL':
        assert all(r['status']=='issuer-reported release' for r in result)
        assert all(r['evidence'][0]['source_type']=='public_earnings_release' for r in result)
        assert 'Reported EBITDA' in {r['metricId'] for r in result}
        assert 'EBIT' not in {r['metricId'] for r in result}


@pytest.mark.parametrize('symbol', ['TCS','TATASTEEL'])
@pytest.mark.parametrize('change', ['grouping','columns','duplicate'])
def test_exchange_results_reject_changed_annual_scope_or_layout(symbol,change):
    spec=reports.REPORTS[symbol]
    rows=[' '.join([label,*(['11']*(spec.numeric_columns-2)),'321','123']) for label,_ in spec.rows]
    text='\n'.join([spec.heading,'( crore)',spec.column_heading,*spec.year_headers,*rows])
    if change=='grouping':text=text.replace(spec.column_heading,'Different period or scope grouping')
    elif change=='columns':text=text.replace(rows[0],rows[0].rsplit(' ',1)[0])
    else:text+='\n'+rows[0]
    with pytest.raises(ValueError):reports.parse_statement(symbol,text)
