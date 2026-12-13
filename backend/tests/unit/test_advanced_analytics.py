"""Independent financial references and source/security boundaries; isolated, no providers."""
from copy import deepcopy
from contextlib import nullcontext
from datetime import date,timedelta
import numpy as np
import pytest
from pydantic import ValidationError
from app.finance.valuation import ValuationInput,discounted_cash_flow
from app.finance.portfolio_risk import historical_portfolio_risk
from app.finance.statement_analysis import statement_analysis,earnings_quality
from app.skills.registry import invoke
from test_investment_board import board_db


def scenario(**changes):
    return dict(company='Isolated illustrative company',assumption_label='User test assumptions',valuation_date='2026-10-25',currency='INR',unit='crore',base_revenue=100,revenue_growth_pct=0,fcff_margin_pct=10,discount_rate_pct=10,terminal_growth_pct=0,cash=5,debt=20,shares_outstanding=10000000,years=5,**changes)


def test_dcf_perpetuity_reference_units_and_equity_bridge():
    s=scenario();r=discounted_cash_flow({'scenario':s})
    assert r['enterprise_value']==pytest.approx(100)
    assert r['equity_value']==pytest.approx(85)
    assert r['value_per_share']==pytest.approx(85)
    assert sum(x['present_value_fcff'] for x in r['annual_projection'])+r['present_value_terminal']==pytest.approx(r['enterprise_value'])
    assert r['assumptions']==ValuationInput.model_validate(s).model_dump(mode='json')
    assert 'User-supplied' in r['input_classification']


@pytest.mark.parametrize('changes',[{'terminal_growth_pct':10},{'discount_rate_pct':0},{'base_revenue':True},{'shares_outstanding':0},{'cash':float('inf')},{'sensitivity_discount_rates_pct':[1],'sensitivity_terminal_growth_rates_pct':[2]},{'years':11}])
def test_invalid_dcf_scenarios_rejected(changes):
    s=scenario();s.update(changes)
    with pytest.raises(ValidationError):ValuationInput.model_validate(s)


def test_dcf_negative_equity_and_user_sensitivity_not_silently_clamped():
    s=scenario();s.update(debt=200,sensitivity_discount_rates_pct=[9,10,11],sensitivity_terminal_growth_rates_pct=[0,1])
    r=discounted_cash_flow({'scenario':s})
    assert r['equity_value']==pytest.approx(-95) and len(r['sensitivity'])==6
    assert r['sensitivity'][0]['enterprise_value']>r['sensitivity'][-2]['enterprise_value']


def history(symbol='SUZLON'):
    start=date(2020,1,3);prices=[100.0]
    for i in range(104):prices.append(prices[-1]*(.9 if i%20==0 else 1.01))
    rows=[{'date':(start+timedelta(weeks=i)).isoformat(),'adjusted_close':p} for i,p in enumerate(prices)]
    return dict(symbol=symbol,available=True,source='Isolated provider fixture',url='https://finance.yahoo.com/fixture',currency='INR',exchange='BSE',series=rows,as_of=rows[-1]['date'],fetched_at='2026-10-25T00:00:00Z')


def portfolio():
    return {'snapshot':{'available':True,'histories':[history()]},'assumptions':{'weights':{'SUZLON':60,'CASH':40},'annual_risk_free_rate_pct':5}}


def test_portfolio_weighted_return_reference_sharpe_and_normalized_concentration():
    payload=portfolio();before=deepcopy(payload);r=historical_portfolio_risk(payload)
    p=np.array([x['adjusted_close'] for x in payload['snapshot']['histories'][0]['series']]);returns=(p[1:]/p[:-1]-1)*.6
    q=np.quantile(returns,.05)
    assert r['historical_var_95_pct']==pytest.approx(q*100)
    assert r['expected_shortfall_95_pct']==pytest.approx(returns[returns<=q].mean()*100)
    vol=returns.std(ddof=1)*np.sqrt(52)
    assert r['annualised_volatility_pct']==pytest.approx(vol*100)
    assert r['sharpe_ratio']==pytest.approx((returns.mean()-((1.05)**(1/52)-1))*52/vol)
    wealth=np.r_[1,np.cumprod(1+returns)]
    assert r['maximum_drawdown_pct']==pytest.approx(np.min(wealth/np.maximum.accumulate(wealth)-1)*100)
    assert r['issuer_hhi']==1 and r['effective_issuer_count']==1
    assert payload==before


@pytest.mark.parametrize('case',['weights','currency','symbol','duplicate','bool','gap'])
def test_portfolio_invalid_evidence_or_weights_rejected(case):
    p=portfolio();h=p['snapshot']['histories'][0]
    if case=='weights':p['assumptions']['weights']['SUZLON']=20
    if case=='currency':h['currency']=None
    if case=='symbol':p['assumptions']['weights']={'TCS':100}
    if case=='duplicate':h['series'][1]['date']=h['series'][0]['date']
    if case=='bool':h['series'][2]['adjusted_close']=True
    if case=='gap':h['series'].pop(30)
    with pytest.raises(ValueError):historical_portfolio_risk(p)


def cells():
    return [{'symbol':'A','entity':'Fixture A','metricId':name,'value':value,'period':f'FY{year}','scope':'consolidated','unit':'INR','scale':'crore','definition':name,'evidence':[{'documentId':'A','page':2}]} for year,factor in [(2024,1),(2025,1.2)] for name,value in [('Total Revenue',100*factor),('Net Income',10*factor),('Operating Cash Flow',12*factor),('Total Assets',80*factor),('Total Equity',40*factor),('Current Assets',20*factor),('Current Liabilities',10*factor)]]


def test_statement_ratios_earnings_quality_and_average_balance_reference():
    source=cells();r=statement_analysis({'records':source});values={(m['metric'],m['period']):m for m in r['metrics']}
    assert values['Net profit margin','FY2025']['value']==10
    assert values['Cash conversion (CFO / net income)','FY2025']['value']==pytest.approx(1.2)
    assert values['Return on average assets','FY2025']['value']==pytest.approx(12/88*100)
    assert values['Current ratio','FY2025']['value']==2
    assert values['Accruals / average assets','FY2025']['value']==pytest.approx((12-14.4)/88*100)
    assert all(m['evidence'] and m['inputs'] for m in r['metrics'])
    assert any(m['metric']=='Accruals / average assets' for m in earnings_quality({'records':source})['metrics'])


def test_statement_dimensions_missing_inputs_and_conflicts():
    source=cells();other=deepcopy(source[0]);other.update(entity='Other issuer',value=999)
    result=statement_analysis({'records':source+[other]})
    assert all(m['value']==10 for m in result['metrics'] if m['metric']=='Net profit margin')
    conflict=deepcopy(source[0]);conflict['value']=90
    with pytest.raises(ValueError):statement_analysis({'records':source+[conflict]})
    income=next(x for x in cells() if x['metricId']=='Net Income');income['scope']='standalone'
    revenue=next(x for x in cells() if x['metricId']=='Total Revenue')
    assert not statement_analysis({'records':[income,revenue]})['metrics']


def test_incompatible_ebit_aliases_exclude_only_that_input_in_both_orders():
    rows=cells()
    ebit=deepcopy(rows[0]);ebit.update(metricId='EBIT',definition='EBIT',value=20)
    operating=deepcopy(ebit);operating.update(metricId='Operating Income',definition='Operating Income')
    for inputs in ([ebit,operating],[operating,ebit]):
        result=statement_analysis({'records':rows+inputs})
        assert result['available'] and any(m['metric']=='Net profit margin' for m in result['metrics'])
        assert not any(m['metric']=='EBIT margin' for m in result['metrics'])
        assert any('incompatible ebit definitions' in s for s in result['limitations'])


def test_explicit_company_level_sentinel_is_not_a_business_segment():
    source=cells()
    for cell in source:cell['segment']='company-level'
    result=statement_analysis({'records':source})
    assert any(m['metric']=='Net profit margin' for m in result['metrics'])
    for cell in source:cell['segment']='automotive'
    assert not statement_analysis({'records':source})['available']
    for cell in source:cell.update(segment='company-level',scope='segment')
    assert not statement_analysis({'records':source})['available']


def test_calculation_identity_independent_of_retrieval_and_permissions(monkeypatch):
    from app.core.settings import settings
    monkeypatch.setattr(settings,'financial_skills_enabled',True)
    monkeypatch.setattr('app.investment.observability.observation',lambda *a,**k:nullcontext())
    h=history();a=invoke('historical-tail-risk',h,workspace='research',role='research',tool_id='market_history')
    h['fetched_at']='2026-10-26T00:00:00Z'
    b=invoke('historical-tail-risk',h,workspace='portfolio',role='risk',tool_id='market_history')
    assert a['output']==b['output'] and a['calculation_id']==b['calculation_id']
    assert a['input_fingerprint']!=b['input_fingerprint']
    with pytest.raises(PermissionError):invoke('assumption-dcf',{'scenario':scenario()},workspace='valuation',role='critic',tool_id='valuation_scenario')
    monkeypatch.setattr(settings,'financial_skills_enabled',False)
    assert invoke('assumption-dcf',{'scenario':scenario()},workspace='valuation',role='research',tool_id='valuation_scenario')['status']=='disabled'


def test_http_analytics_validation_scope_and_document_ownership(monkeypatch):
    from fastapi import FastAPI,HTTPException
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from app.api import analytics,routes
    from app.services.auth_service import get_current_user
    from app.core.settings import settings
    app=FastAPI();app.include_router(analytics.router)
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(sub='isolated-owner')
    monkeypatch.setattr(settings,'financial_intelligence_enabled',True)
    monkeypatch.setattr(settings,'financial_skills_enabled',True)
    monkeypatch.setattr('app.investment.observability.observation',lambda *a,**k:nullcontext())
    def access(ids,user):raise HTTPException(404,'Document not found')
    monkeypatch.setattr(routes,'_assert_document_access',access)
    with TestClient(app) as client:
        r=client.post('/api/analytics/valuation',json={'scenario':scenario()})
        assert r.status_code==200 and r.json()['financial_report']['valuation']['equity_value']==pytest.approx(85)
        assert client.post('/api/analytics/valuation',json={'scenario':scenario(),'role':'critic'}).status_code==422
        assert client.post('/api/analytics/statements',json={'document_ids':['someone-elses-report']}).status_code==404
        p={'preferences':{'symbols':['SUZLON']},'assumptions':{'weights':{'SUZLON':100}},'scope_mode':'CURRENT'}
        assert client.post('/api/analytics/portfolio-risk',json=p).status_code==422
        monkeypatch.setattr(settings,'financial_skills_enabled',False)
        assert not client.post('/api/analytics/valuation',json={'scenario':scenario()}).json()['available']
        monkeypatch.setattr(settings,'financial_intelligence_enabled',False)
        assert client.post('/api/analytics/valuation',json={'scenario':scenario()}).status_code==503


def test_board_valuation_tool_is_explicit_owner_bound_and_reproducible(board_db,monkeypatch):
    from app.investment.models import BoardRun
    from app.investment.schemas import BoardRequest
    from app.investment.tools import BoardTools,required_tools
    from app.core.settings import settings
    monkeypatch.setattr(settings,'financial_skills_enabled',True)
    monkeypatch.setattr('app.investment.observability.observation',lambda *a,**k:nullcontext())
    s=scenario();s['company']='SUZLON'
    request=BoardRequest(objective='Evaluate 100% Suzlon Energy for 36 months with explicitly attached user assumptions',source_mode='indian_market',market_preferences={'symbols':['SUZLON']},valuation_scenario=s).model_dump(mode='json')
    with board_db() as db:db.add(BoardRun(run_id='valuation-run',owner_sub='alice',request_json=request,state_json={},status='running'));db.commit()
    tools=BoardTools('alice','valuation-run',request)
    state={'request':request,'corrections':0,'trace_id':'isolated-fixture-trace','findings':{}}
    assert 'valuation_scenario' in required_tools(request,'fundamental')
    a=tools.execute('fundamental','valuation_scenario',state)
    b=tools._invoke('valuation_scenario',{'scenario':request['valuation_scenario'],'document_ids':[]},state)
    assert a==b and a['skill_results'][0]['output']['equity_value']==pytest.approx(85)
    with pytest.raises(ValueError):tools.execute('risk','valuation_scenario',state)
    changed=deepcopy(request['valuation_scenario']);changed['debt']=999
    with pytest.raises(PermissionError):tools._invoke('valuation_scenario',{'scenario':changed},state)
    with pytest.raises(PermissionError):BoardTools('bob','valuation-run',request)._invoke('valuation_scenario',{'scenario':request['valuation_scenario']},state)
    s['company']='TCS'
    with pytest.raises(ValidationError):BoardRequest(objective='Evaluate Suzlon Energy for 36 months',source_mode='indian_market',market_preferences={'symbols':['SUZLON']},valuation_scenario=s)


def test_owned_history_rename_and_atomic_report_persistence(board_db,monkeypatch):
    import importlib
    module=importlib.import_module('app.services.conversation_service')
    monkeypatch.setattr(module,'SessionLocal',board_db)
    service=module.ConversationService()
    row=service.create('alice','Original conversation')
    assert not service.rename('bob',row.conversation_uid,'Unowned rename')
    assert service.rename('alice',row.conversation_uid,'Owned renamed conversation')
    report={'conclusion':'Fixture governed result','skill_results':[{'trace_id':'fixture'}]}
    uid=service.save_report('alice','Fixture saved calculation',report,['A'])
    assert service.messages('bob',uid) is None
    messages=service.messages('alice',uid)['messages']
    assert [m['role'] for m in messages]==['user','assistant']
    assert messages[-1]['payload']['financial_report']==report
    assert messages[-1]['payload']['audit']['document_scope']==['A']
    assert service.messages('alice',row.conversation_uid)['title']=='Owned renamed conversation'


def test_pdf_exports_saved_assumptions_and_governed_values(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from app.api import routes
    from app.services.auth_service import get_current_user
    from app.services.analytics_service import skill_report
    from app.core.settings import settings
    import fitz
    monkeypatch.setattr(settings,'financial_skills_enabled',True)
    monkeypatch.setattr('app.investment.observability.observation',lambda *a,**k:nullcontext())
    skill=invoke('assumption-dcf',{'symbol':'Fixture','scenario':scenario()},workspace='valuation',role='research',tool_id='valuation_scenario')
    report=skill_report(skill)
    monkeypatch.setattr(routes.conversation_service,'messages',lambda owner,uid:{'title':'<literal title>','messages':[{'role':'assistant','content':'Scenario only','payload':{'financial_report':report}}]} if owner=='alice' else None)
    app=FastAPI();app.include_router(routes.router);app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(sub='alice')
    with TestClient(app) as client:
        response=client.get('/api/conversations/fixture/report.pdf')
        assert response.status_code==200 and response.headers['content-type']=='application/pdf'
        with fitz.open(stream=response.content,filetype='pdf') as pdf:text=' '.join(p.get_text() for p in pdf)
        assert 'enterprise_value' in text and '85.000' in text and 'Explicit assumption' in text
        assert '<literal title>' in text
