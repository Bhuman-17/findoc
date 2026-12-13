"""Independent reference and shared-consumer tests; no paid calls."""
from contextlib import nullcontext
from datetime import date,timedelta
from copy import deepcopy
import pytest
from app.finance.tail_risk import historical_tail_risk


def history():
    # 100 identical returns of -1%, four of -10%: linear 5th percentile -1%.
    returns=[-.1]*4+[-.01]*100
    prices=[100.0]
    for r in returns:prices.append(prices[-1]*(1+r))
    rows=[{'date':(date(2020,1,3)+timedelta(weeks=i)).isoformat(),'adjusted_close':v} for i,v in enumerate(prices)]
    return {'available':True,'symbol':'SUZLON','entity':'Suzlon Energy','currency':'INR','source':'Isolated fixture','url':'https://finance.yahoo.com/quote/SUZLON.NS/history/','series':rows,'as_of':rows[-1]['date'],'last_adjusted_close':prices[-1],'fetched_at':'2022-01-01T00:00:00Z','limitations':[]}


def test_reference_quantile_tail_mean_and_no_mutation():
    h=history();before=deepcopy(h);r=historical_tail_risk(h)
    assert r['available'] and r['observations']==104
    assert r['historical_var_95_pct']==pytest.approx(-1)
    # Floating price division can separate mathematically tied returns. Use the
    # actual governed returns for the exact threshold-inclusive reference.
    import pandas as pd
    values=pd.Series([x['adjusted_close'] for x in h['series']]).pct_change().dropna()
    q=values.quantile(.05)
    assert r['expected_shortfall_95_pct']==pytest.approx(values[values<=q].mean()*100)
    assert r['worst_week_return_pct']==pytest.approx(-10)
    assert h==before


@pytest.mark.parametrize('case',['short','reverse','duplicate','nan','bool','asof','gap'])
def test_rejects_invalid_or_insufficient_weekly_history(case):
    h=history()
    if case=='short':h['series']=h['series'][:-1]
    if case=='reverse':h['series'].reverse()
    if case=='duplicate':h['series'][1]['date']=h['series'][0]['date']
    if case=='nan':h['series'][2]['adjusted_close']=float('nan')
    if case=='bool':h['series'][2]['adjusted_close']=True
    if case=='asof':h['as_of']='2020-01-01'
    if case=='gap':
        for row in h['series'][30:]:row['date']=(date.fromisoformat(row['date'])+timedelta(weeks=1)).isoformat()
        h['as_of']=h['series'][-1]['date']
    assert not historical_tail_risk(h)['available']


def test_shared_registry_report_and_targeted_research(monkeypatch):
    from app.core.settings import settings
    from app.finance import market_analysis
    from app.skills.registry import invoke
    from app.services.financial_intelligence import research,research_symbols
    monkeypatch.setattr(settings,'financial_skills_enabled',True)
    monkeypatch.setattr('app.investment.observability.observation',lambda *a,**k:nullcontext())
    monkeypatch.setattr(market_analysis,'histories',lambda p:{'available':True,'histories':[history()],'limitations':[]})
    assert research_symbols('Show historical tail risk for Suzlon Energy')==['SUZLON']
    shared=research('Show historical tail risk for Suzlon Energy',['SUZLON'])
    board=market_analysis.history_observation({'symbols':['SUZLON']})
    expected=next(s for s in board['skill_results'] if s['skill_id']=='historical-tail-risk')
    actual=next(s for s in shared['financial_report']['skill_results'] if s['skill_id']=='historical-tail-risk')
    assert shared['research_kind']=='historical-tail-risk' and shared['available']
    assert actual['output']==expected['output'] and actual['input_fingerprint']==expected['input_fingerprint']
    assert shared['financial_report']['tail_risk'][0]['expected_shortfall_95_pct']==expected['output']['expected_shortfall_95_pct']
    assert any(c['kind']=='bar' for c in shared['financial_report']['charts'])
    with pytest.raises(PermissionError):invoke('historical-tail-risk',history(),workspace='research',role='critic',tool_id='market_history')
    monkeypatch.setattr(settings,'financial_skills_enabled',False)
    assert not research('Show historical tail risk',['SUZLON'])['available']


def test_summary_retains_only_owned_matching_public_news():
    from app.services.financial_intelligence import conversation_public_summary
    report={'news':[],'sources':[],'conclusion':'Accounts.','assessment':{'material_gaps':[],'evidence':'sufficient_for_scoped_research'}}
    public={'role':'assistant','payload':{'audit':{'scope_mode':'AUTO','public_symbols':['SUZLON']},'financial_report':{'news':[{'title':'Public fixture'}],'sources':[{'source_type':'PUBLIC_NEWS','url':'https://www.suzlon.com/fixture'}],'assessment':{'material_gaps':['Date unverified']}}}}
    r=conversation_public_summary(deepcopy(report),['SUZLON'],[public])
    assert r['news'][0]['title']=='Public fixture' and r['assessment']['evidence']=='limited'
    private={'role':'assistant','payload':{'audit':{'scope_mode':'CURRENT'}}}
    assert not conversation_public_summary(deepcopy(report),['SUZLON'],[public,private])['news']
    assert not conversation_public_summary(deepcopy(report),['TCS'],[public])['news']
