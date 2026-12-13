"""Financial delivery tests use isolated cells and real SQLite resolver contracts."""
from copy import deepcopy
import pytest
from sqlalchemy import select
from app.db.models import DocumentMetric
from app.finance.resolver import resolve_statement_records, MetricResolutionError
from app.investment.report import assessment, build_report, FinancialReport
from test_investment_board import board_db


def checked():
    records=[{'documentId':'A','entity':'A','metricId':metric,'period':f'FY{year}',
        'value':value,'unit':'EUR','scope':'consolidated','status':'reported',
        'evidence':[{'documentId':'A','page':2}]} for metric,value in
        [('Total Revenue',200),('Net Income',20),('Operating Cash Flow',30)] for year in (2024,2025)]
    state={'request':{'document_ids':['A'],'objective':'Evaluate company A using only its report'},
        'findings':{a:{'validated':True,'observations':{}} for a in ('fundamental','market','risk','portfolio')},
        'critique':{'approved':True},'draft':{'limitations':['Historical performance does not guarantee future results.']}}
    state['findings']['fundamental']['observations']['report_metrics']={'available':True,'records':records}
    state['findings']['market']['observations']['market_context']={'available':False,'limitations':['External providers excluded by source policy.']}
    return state


def test_normal_disclosures_and_scope_exclusion_do_not_force_limited():
    s=checked();a=assessment(s['request'],s)
    assert a.evidence=='sufficient_for_scoped_research' and not a.material_gaps
    assert a.execution=='verified' and a.optional_observations
    s['request']['allow_market']=True
    assert any('market_context' in x for x in assessment(s['request'],s).material_gaps)


def test_essential_missing_cash_flow_and_unapproved_result_remain_qualified():
    s=checked();s['findings']['fundamental']['observations']['report_metrics']['records']=[r for r in s['findings']['fundamental']['observations']['report_metrics']['records'] if r['metricId']!='Operating Cash Flow']
    a=assessment(s['request'],s)
    assert a.evidence=='limited' and any('not extracted/verified' in x for x in a.material_gaps)
    s['critique']['approved']=False
    assert not build_report(s['request'],s)['kpis']


def test_report_charts_retain_period_scope_and_input_ledger():
    s=checked();before=deepcopy(s)
    h=deepcopy(s['findings']['fundamental']['observations']['report_metrics']['records'][0])
    h.update(period='1H FY2025',value=70)
    s['findings']['fundamental']['observations']['report_metrics']['records'].append(h)
    report=FinancialReport.model_validate(build_report(s['request'],s,'Dated company research.'))
    assert len(report.kpis)==7 and len(report.charts)==3
    assert all([p['label'] for p in c.data]==['FY2024','FY2025'] for c in report.charts)
    assert all(c.evidence and c.unit=='EUR' for c in report.charts)
    assert report.company_assessment[0]['inputs'][0]['evidence']==[{'documentId':'A','page':2}]
    assert s['request']==before['request']


def test_half_year_alias_is_reused_without_annualizing_or_mutating_source(board_db):
    with board_db() as db:
        row=DocumentMetric(document_uid='A',company_name='A',metric_name='Operating Cash Flow (Net Cash Flow from Operating Activities)',fiscal_year=2025,raw_value=80,unit='EUR',source_page=28,
            metadata_json={'period':"Half Year Ended 30th Sep'24",'scope':'consolidated','source_scale':'million'})
        db.add(row);db.commit();uid=row.id
        rows=resolve_statement_records(db,'A')
        found=next(r for r in rows if r['metricId']=='Operating Cash Flow')
        assert found['period']=="Half Year Ended 30th Sep'24" and found['value']==80
        assert found['scope']=='consolidated' and found['evidence'][0]['page']==28
        assert found['definition'].startswith('Operating Cash Flow (')
        assert db.get(DocumentMetric,uid).metric_name.startswith('Operating Cash Flow (')
        db.add(DocumentMetric(document_uid='A',company_name='A',metric_name=row.metric_name,fiscal_year=2025,raw_value=81,unit='EUR',source_page=29,metadata_json=row.metadata_json));db.commit()
        with pytest.raises(MetricResolutionError,match='Conflicting statement'):resolve_statement_records(db,'A')


def test_valuation_and_demand_shock_require_more_than_reported_profit():
    s=checked();s['request']['objective']='Evaluate fair value and price target'
    assert any('valuation' in x for x in assessment(s['request'],s).material_gaps)
    s['request']['demand_shock_pct']=20
    assert any('Demand-to-profit' in x for x in assessment(s['request'],s).material_gaps)


def test_compaction_never_loses_entire_cash_flow_period_or_issuer():
    from app.investment.agents import compact
    records=[{'documentId':'A','metricId':'Total Revenue','period':f'FY{2000+i}','scope':'consolidated','value':i} for i in range(25)]
    records.extend([{'documentId':uid,'metricId':'Operating Cash Flow','period':'1H FY2025','scope':'consolidated','value':20} for uid in ('A','B')])
    result=compact({'records':records})
    assert result['records_compressed'] and len(result['records'])<=120
    assert {r['documentId'] for r in result['records'] if r['metricId']=='Operating Cash Flow'}=={'A','B'}
    assert any(r['metric']=='Operating Cash Flow' and r['cells']==1 for r in result['record_coverage'])


def test_technical_calculations_are_weekly_and_reject_gaps_and_fabricated_prices():
    from app.finance.research_skills import weekly_technicals
    from datetime import date,timedelta
    rows=[{'date':(date(2024,1,5)+timedelta(weeks=i)).isoformat(),'adjusted_close':100+i} for i in range(60)]
    h={'available':True,'symbol':'FIXTURE','series':rows,'url':'https://example.com'}
    t=weekly_technicals(h)
    assert t['available'] and t['sma_20_week']==149.5 and t['sma_50_week']==134.5
    assert t['rsi_14_week']==100 and t['max_drawdown_pct']==0 and t['frequency']=='weekly'
    h['series'][-1]['adjusted_close']=100
    assert weekly_technicals(h)['max_drawdown_pct']==pytest.approx((100/158-1)*100)
    h['series'][-1]['adjusted_close']=float('nan')
    assert not weekly_technicals(h)['available']
    h['series'][-1]['adjusted_close']=100
    h['series'][-1]['date']='2027-01-01'
    assert not weekly_technicals(h)['available']


@pytest.mark.parametrize('url',['https://127.0.0.1/x','http://www.tcs.com/x','https://www.tcs.com:8000/x','https://www.tcs.com@127.0.0.1/x','https://www.tcs.com.evil.test/x','https://localhost/x'])
def test_web_discovery_rejects_unsafe_sources_before_any_request(url):
    from app.data.web_research import safe_url
    with pytest.raises(ValueError):safe_url(url,resolve=False)


def test_web_discovery_blocks_private_dns_and_missing_key(monkeypatch):
    from app.data import web_research as w
    monkeypatch.setattr(w.socket,'getaddrinfo',lambda *a,**k:[(None,None,None,None,('127.0.0.1',443))])
    with pytest.raises(ValueError,match='not public'):w.safe_url('https://www.tcs.com/')
    monkeypatch.setattr(w.settings,'tavily_api_key','')
    assert w.search_company('TCS')['attempted'] is False


def test_shared_research_never_routes_investments_or_uploaded_only_scope():
    from app.services.financial_intelligence import research_symbols
    assert research_symbols('Analyze Suzlon Energy.')==['SUZLON']
    assert research_symbols('Compare Tata Steel and TCS financial performance.')==['TATASTEEL','TCS']
    assert not research_symbols('Evaluate investing in TCS for 5 years')
    assert not research_symbols('Analyze uploaded Tata Steel report')
    assert not research_symbols('Analyze Tata Steel using only this report')


def test_requested_fresh_news_is_material_when_search_is_unavailable(monkeypatch):
    from app.services import financial_intelligence as f
    from app.data import web_research
    rows=checked()['findings']['fundamental']['observations']['report_metrics']['records']
    rows=[{**r,'symbol':'TCS'} for r in rows]
    monkeypatch.setattr(f,'fundamentals',lambda *a,**k:{'available':True,'records':rows,'companies':[]})
    monkeypatch.setattr(web_research,'search_company',lambda *a,**k:{'available':False,'attempted':False,'reason':'No configured search key.'})
    result=f.research('Show latest financial news for TCS',['TCS'])
    assert result['financial_report']['assessment']['evidence']=='limited'
    assert any('original news pages' in s for s in result['financial_report']['assessment']['material_gaps'])
    assert not result['financial_report']['kpis']
    assert result['research_kind']=='news'


@pytest.mark.parametrize('query,symbol',[
    ('GIVE FIANCIAL NEWS FOR jio Ipo','JIOPLATFORMS'),
    ('Show Jio Platforms IPO headlines','JIOPLATFORMS'),
    ('Give financial news for Jio Financial Services','JIOFIN'),
    ('Show Infosys press releases','INFY'),
    ('Show TCS announcements','TCS'),
])
def test_news_intent_bypasses_manager_and_inherited_investment_preflight(monkeypatch,query,symbol):
    from app.services.financial_intelligence import research_symbols
    from app.investment import agents
    monkeypatch.setattr(agents.settings,'financial_intelligence_enabled',True)
    def forbidden(*a,**k):raise AssertionError('News must not call the investment intent model')
    monkeypatch.setattr(agents,'model_json',forbidden)
    assert research_symbols(query)==[symbol]
    previous={'source_mode':'indian_market','market_preferences':{'symbols':['TCS'],'horizon_months':36}}
    result=agents.classify(query,[],previous)
    assert not result.investment and not result.use_previous and result.market_preferences is None


def test_news_with_no_accounts_or_prices_returns_sources_without_statement_gate(monkeypatch):
    from app.services import financial_intelligence as f
    from app.data import web_research
    from app.finance import market_analysis
    def forbidden(*a,**k):raise AssertionError('News must not fetch accounts or prices')
    monkeypatch.setattr(f,'fundamentals',forbidden)
    monkeypatch.setattr(market_analysis,'history_observation',forbidden)
    calls=[]
    def search(symbol):
        calls.append(symbol)
        return {'available':True,'attempted':True,'provider':'Tavily','sources':[
            {'url':'https://www.ril.com/news/fixture','title':'Controlled official announcement',
             'publication_date':None,'retrieved_at':'2026-10-23T09:00:00Z',
             'excerpt':'Controlled publisher excerpt, not an actual IPO announcement.','classification':'Untrusted narrative'}]}
    monkeypatch.setattr(web_research,'search_company',search)
    result=f.research('GIVE FIANCIAL NEWS FOR jio Ipo',['JIOPLATFORMS'],include_history=True)
    report=result['financial_report']
    assert calls==['JIOPLATFORMS'] and result['available']
    assert report['assessment']['evidence']=='limited'
    assert any('publication dates were not verified' in g for g in report['assessment']['material_gaps'])
    assert not report['kpis'] and not report['charts']
    assert report['news'][0]['publication_date'] is None
    assert report['sources'][0]['source_type']=='PUBLIC_NEWS'
    assert 'not assumed' in result['answer'] and 'upload' not in result['answer'].lower()


def test_failed_jio_news_does_not_request_upload_or_invent_listing_status(monkeypatch):
    from app.services import financial_intelligence as f
    from app.data import web_research
    monkeypatch.setattr(web_research,'search_company',lambda *a:{'available':False,'attempted':True,'sources':[],
        'source_attempts':[{'available':False,'reason':'Controlled publisher HTTP403'}]})
    result=f.research('Give Jio IPO news',['JIOPLATFORMS'])
    assert not result['available'] and result['web_search']['attempted']
    assert result['financial_report']['assessment']['evidence']=='limited'
    assert not result['financial_report']['news']
    assert 'does not mean there is no news' in result['answer']
    assert 'upload' not in result['answer'].lower() and 'months' not in result['answer'].lower()


def test_authenticated_news_intent_never_creates_a_plan(board_db,monkeypatch):
    from test_indian_market import client_for
    from app.investment import agents
    monkeypatch.setattr(agents.settings,'financial_intelligence_enabled',True)
    with client_for(board_db,monkeypatch) as client:
        result=client.post('/api/board/intent',json={'query':'GIVE FIANCIAL NEWS FOR jio Ipo',
            'document_ids':['A'],'scope_mode':'AUTO'})
        assert result.status_code==200,result.text
        assert not result.json()['investment'] and not result.json()['clarification']
        assert client.get('/api/board/runs').json()==[]
        assert client.post('/api/board/intent',json={'query':'Give Jio IPO news','document_ids':['C']}).status_code==404


@pytest.mark.parametrize('query',[
    'Give news for Jio IPO using only the uploaded report',
    'Give Jio IPO news and recommend whether to invest 50000 for five years',
    'Evaluate investing 50000 in Jio IPO',
])
def test_news_routing_keeps_uploaded_boundaries_and_investment_requests(query):
    from app.services.financial_intelligence import research_symbols
    assert not research_symbols(query)


def test_us_research_never_falls_back_to_indian_or_selected_report_evidence(monkeypatch):
    from app.services import financial_intelligence as f
    from app.data import sec_edgar
    monkeypatch.setattr(sec_edgar,'company_statements',lambda *a:{'available':False,'records':[],'reason':'Controlled unavailable US source'})
    result=f.research('Analyze Microsoft',['MSFT'])
    assert result['financial_report']['assessment']['evidence']=='limited'
    assert not result['financial_report']['kpis'] and not result['financial_report']['charts']
    assert 'USD' in result['financial_report']['conclusion']


@pytest.mark.parametrize('failure',['blocked','invalid_json','slow_stream','invalid_original_content'])
def test_controlled_search_failures_are_bounded_and_never_leak_credentials(monkeypatch,failure):
    import json
    from app.data import web_research as w
    class Response:
        status_code=403 if failure=='blocked' else 200
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def iter_bytes(self):
            if failure=='invalid_json':yield b'not-json'
            elif failure=='invalid_original_content':yield json.dumps({'results':[{'url':'http://127.0.0.1/private'}]}).encode()
            else:yield b'{"results":[]}'
    class Client:
        def __init__(self,**kwargs):assert kwargs['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def stream(self,*a,**kwargs):return Response()
    monkeypatch.setattr(w.settings,'tavily_api_key','private-test-credential')
    monkeypatch.setattr(w,'_CACHE',{})
    monkeypatch.setattr(w,'_REQUESTS',[])
    monkeypatch.setattr(w.httpx,'Client',Client)
    if failure=='slow_stream':
        ticks=iter([0,0,30]);monkeypatch.setattr(w.time,'monotonic',lambda:next(ticks))
    result=w.search_company('TCS')
    assert result['attempted'] and not result['available'] and not result['sources']
    assert 'private-test-credential' not in json.dumps(result) and '127.0.0.1' not in json.dumps(result)
