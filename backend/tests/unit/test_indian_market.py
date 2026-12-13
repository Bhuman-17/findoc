"""Indian market regressions: mocked providers/models; actual solver, graph and SQL."""
from datetime import date, timedelta
import copy
import json
import logging
import math
import numpy as np
import pytest
from sqlalchemy import select, func
from app.investment import agents, market_analysis as analysis, market_data as provider, routes
from app.investment.schemas import BoardRequest, MarketPreferences, IntentResult, Plan, Decision
from app.investment.universe import discover, canonical_symbol
from app.investment.models import BoardRun, BoardCheckpoint, BoardEvent, BoardToolCall
from app.db.models import DocumentRecord, Conversation, Message
from test_investment_board import board_db, drive


def history(symbol='RELIANCE', count=157):
    # Explicit synthetic fixture, never a production provider substitute.
    offset={'RELIANCE':0, 'TCS':1, 'HDFCBANK':2}.get(symbol,0)
    days=[date.today()-timedelta(weeks=count-1-i) for i in range(count)]
    prices=[100.0]
    for i in range(1,count):
        prices.append(prices[-1]*(1+0.001+0.0004*offset+0.012*math.sin(i*(0.5+offset*.17))))
    return {'available':True,'symbol':symbol,'entity':symbol,'currency':'INR','source':'Synthetic test fixture',
            'fetched_at':'fixture','as_of':days[-1].isoformat(),'first_date':days[0].isoformat(),
            'last_adjusted_close':prices[-1], 'series':[{'date':d.isoformat(),'adjusted_close':p} for d,p in zip(days,prices)]}


@pytest.fixture
def histories(monkeypatch):
    monkeypatch.setattr(analysis,'weekly_history',lambda symbol,*args:history(symbol))
    monkeypatch.setattr(analysis,'company_fundamentals',lambda symbol:{'available':False,'symbol':symbol,'records':[], 'reason':'Explicit fixture has no statement data.'})
    return MarketPreferences(fundamentals_source='provider').model_dump()


def test_market_request_does_not_need_uploaded_documents():
    r=BoardRequest(objective='Research Indian technology companies',source_mode='indian_market')
    assert not r.document_ids and r.market_preferences.horizon_months==36
    with pytest.raises(ValueError):BoardRequest(objective='Research uploaded reports')
    with pytest.raises(ValueError):BoardRequest(objective='Research Indian stocks',source_mode='indian_market',scope_mode='CURRENT')
    with pytest.raises(ValueError):BoardRequest(objective='Research Indian stocks',source_mode='indian_market',qa_reasoning_fixture=True)


@pytest.mark.parametrize('bad',[{'horizon_months':0},{'horizon_months':121},{'symbols':['MADEUP']},{'weights':{'RELIANCE':float('nan')}},{'weights':{'RELIANCE':90}},{'investment_amount':float('inf')},{'symbols':['TCS'],'weights':{'RELIANCE':100}}])
def test_market_preferences_reject_unjustified_inputs(bad):
    with pytest.raises(ValueError):MarketPreferences(**bad)


def test_theme_company_and_default_discovery_are_explicit():
    assert set(discover('renewable energy')['symbols'])=={'ADANIGREEN','SUZLON','TATAPOWER'}
    assert discover('Compare Infosys and TCS')['symbols']==['INFY','TCS']   # the order written (MASTER RUN 2)
    assert discover('suggest some companies')['selection_reason']=='Illustrative diversified research shortlist'
    assert canonical_symbol('reliance.ns')=='RELIANCE'
    assert 'not an exhaustive' in discover()['coverage']


def provider_payload(row):
    return {'available':True,'fetched_at':'fixture','data':{'Meta Data':{'2. Symbol':'RELIANCE.BSE'},
        'Weekly Adjusted Time Series':{p['date']:{'5. adjusted close':str(p['adjusted_close'])} for p in row['series']}}}


@pytest.mark.parametrize('problem',['identity','stale','future','negative','short'])
def test_provider_validates_dates_prices_identity_and_coverage(monkeypatch,problem):
    row=history(count=30 if problem=='short' else 157);p=provider_payload(row)
    if problem=='identity':p['data']['Meta Data']['2. Symbol']='OTHER.BSE'
    if problem=='stale':p['data']['Weekly Adjusted Time Series']={ (date.fromisoformat(d)-timedelta(days=30)).isoformat():v for d,v in p['data']['Weekly Adjusted Time Series'].items()}
    if problem=='future':p['data']['Weekly Adjusted Time Series'][(date.today()+timedelta(days=1)).isoformat()]={'5. adjusted close':'100'}
    if problem=='negative':next(iter(p['data']['Weekly Adjusted Time Series'].values()))['5. adjusted close']='-1'
    monkeypatch.setattr(provider,'_payload',lambda *args:p)
    assert not provider.weekly_history('RELIANCE')['available']


def test_provider_history_retains_observed_identity_and_dates(monkeypatch):
    monkeypatch.setattr(provider,'_payload',lambda *args:provider_payload(history()))
    r=provider.weekly_history('RELIANCE')
    assert r['available'] and r['provider_symbol']=='RELIANCE.BSE' and r['currency']=='INR'
    assert len(r['series'])==157 and r['as_of']==date.today().isoformat()


def test_foreign_currency_fundamentals_are_not_relabelled_inr(monkeypatch):
    monkeypatch.setattr(provider,'_payload',lambda *args:{'available':True,'fetched_at':'fixture','data':{'Symbol':'RELIANCE.BSE','Currency':'USD','RevenueTTM':'999'}})
    assert not provider.company_fundamentals('RELIANCE')['available']


def test_covariance_optimizer_and_horizon_estimate_use_actual_history(histories):
    prefs={**histories,'horizon_months':24,'investment_amount':100000}
    result=analysis.allocations(prefs,'all');risk=analysis.risk_observation(prefs)
    assert result['available'] and len(result['scenarios'])==3 and risk['available']
    matrix=np.array(risk['annualised_covariance']);assert matrix.shape==(3,3)
    symbols,returns,_=analysis.return_matrix(analysis.histories(prefs))
    assert np.allclose(matrix,np.cov(returns,rowvar=False,ddof=1)*52)
    for s in result['scenarios']:
        assert s['feasible'] and sum(h['weight'] for h in s['holdings'])==pytest.approx(100)
        assert s['holdings'][-1]['weight']==s['policy']['cash']
        w=np.array([h['weight']/100 for h in s['holdings'][:-1]])
        assert max(w)*100<=s['policy']['issuer_cap']+1e-6
        expected=((1+float(w@returns.mean(axis=0)))**104-1)*100
        assert s['estimated_horizon_return_pct']==pytest.approx(expected)
        assert s['estimated_end_value_inr']==pytest.approx(100000*(1+expected/100))
    assert 'not inferred user holdings' in result['baseline_type']


def test_missing_asset_never_silently_changes_portfolio(histories,monkeypatch):
    monkeypatch.setattr(analysis,'weekly_history',lambda symbol,*args:history(symbol) if symbol!='TCS' else {'available':False,'symbol':symbol,'reason':'Provider unavailable fixture'})
    result=analysis.allocations(histories)
    assert not result['available'] and 'no asset was silently substituted' in result['reason']


def test_alignment_gaps_and_single_issuer_illustration(histories):
    snap=analysis.histories(histories)
    snap['histories'][0]['series'].pop(40)
    _,returns,dates=analysis.return_matrix(snap)
    assert len(returns)==len(dates)-2  # The two-week interval was excluded, not filled or misannualised.
    snap['histories'][0]['series']=snap['histories'][0]['series'][::2]
    with pytest.raises(ValueError):analysis.return_matrix(snap)
    result=analysis.allocations({**histories,'symbols':['RELIANCE']},'all')
    assert result['analysis_type']=='single_stock_projection' and len(result['scenarios'])==1
    assert result['scenarios'][0]['feasible'] and result['scenarios'][0]['solver']['iterations']==0


def test_market_followup_preserves_company_period_and_amount(monkeypatch):
    monkeypatch.setattr(agents,'model_json',lambda *args:IntentResult(investment=True,confidence=.98,use_previous=True,risk_preference='conservative',market_preferences=MarketPreferences(horizon_months=60)))
    previous={'source_mode':'indian_market','market_preferences':MarketPreferences(symbols=['TCS','HDFCBANK'],investment_amount=50000,horizon_months=24).model_dump(),'document_ids':[],'holdings':[],'horizon':'24 months'}
    result=agents.classify('Make it conservative for five years',[],previous)
    assert result.source_mode=='indian_market' and result.market_preferences.symbols==['TCS','HDFCBANK']
    assert result.market_preferences.horizon_months==60 and result.market_preferences.investment_amount==50000


def test_market_graph_runs_all_specialists_with_real_solver_and_durable_state(board_db,histories,monkeypatch):
    original=agents.model_json
    def model(instruction,data,schema):
        if schema is agents.Synthesis:return schema(recommendation='Historical scenarios are illustrative; company fundamentals are unavailable in this explicit synthetic provider fixture. Review the disclosed assumptions.',evidence_document_ids=[],evidence_market_symbols=histories['symbols'])
        return original(instruction,data,schema)
    monkeypatch.setattr(agents,'model_json',model)
    request=BoardRequest(objective='Research Indian companies over three years',source_mode='indian_market',market_preferences=histories).model_dump()
    with board_db() as db:
        db.add(BoardRun(run_id='run',owner_sub='alice',request_json=request,state_json={},status='running'));db.commit()
    state=drive(request)
    assert state['status']=='limited' and all(t['status']=='validated' for t in state['tasks'].values())
    assert len(state['draft']['allocation']['scenarios'])==3
    assert all(s['feasible'] for s in state['draft']['allocation']['scenarios'])
    with board_db() as db:
        assert db.scalar(select(func.count()).select_from(BoardCheckpoint))>=20
        assert set(db.scalars(select(BoardToolCall.tool)))=={'company_fundamentals','market_history','validated_findings','market_risk','market_allocations'}


def client_for(board_db,monkeypatch,owner='alice'):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.services.auth_service import CurrentUser,get_current_user
    monkeypatch.setattr(routes,'SessionLocal',board_db)
    app=FastAPI();app.include_router(routes.router)
    app.dependency_overrides[get_current_user]=lambda:CurrentUser(sub=owner,username=owner,email=None,role='Analyst')
    return TestClient(app)


def test_authenticated_discovery_preview_and_validation_routes(board_db,histories,monkeypatch):
    with client_for(board_db,monkeypatch) as client:
        assert len(client.get('/api/board/universe').json()['companies'])>=26
        assert client.post('/api/board/discover',json={'query':'Indian banking'}).json()['symbols']==['HDFCBANK','ICICIBANK','SBIN']
        assert client.post('/api/board/market-preview',json={'horizon_months':0}).status_code==422
        response=client.post('/api/board/market-preview',json=histories)
        assert response.status_code==200 and response.json()['allocation']['available']


def test_delete_is_owned_inactive_and_preserves_reports_and_conversation(board_db,monkeypatch):
    from test_investment_board import seed
    seed(board_db)
    with board_db() as db:
        conv=Conversation(conversation_uid='conv',user_sub='alice',title='Preserved',company_name='Test');db.add(conv);db.flush()
        db.add(Message(conversation_id=conv.id,role='assistant',content='Strategy',payload={'board_run':'run'}))
        row=db.get(BoardRun,'run');row.request_json={**row.request_json,'conversation_id':'conv'}
        db.add(BoardEvent(run_id='run',owner_sub='alice',node='test',stage='test',detail={}))
        db.add(BoardRun(run_id='keep',owner_sub='bob',status='limited',request_json={'document_ids':[]},state_json={}))
        db.commit()
    with client_for(board_db,monkeypatch,'bob') as client:assert client.delete('/api/board/runs/run').status_code==404
    with client_for(board_db,monkeypatch) as client:
        assert client.delete('/api/board/runs/run').status_code==422
        with board_db() as db:
            row=db.get(BoardRun,'run');row.status='paused';row.lease='active-lease';db.commit()
        assert client.delete('/api/board/runs/run').status_code==422
        with board_db() as db:
            row=db.get(BoardRun,'run');row.lease=None;db.commit()
        assert client.delete('/api/board/runs/run').json()=={'deleted':True}
        assert client.delete('/api/board/runs/run').status_code==404
    with board_db() as db:
        assert db.get(BoardRun,'run') is None and db.get(BoardRun,'keep') is not None
        assert db.scalar(select(func.count()).select_from(DocumentRecord))==3
        assert db.scalar(select(Conversation.conversation_uid))=='conv'
        assert db.scalar(select(Message.payload))=={'route':'CHAT','board_deleted':True}
        for model in (BoardEvent,BoardCheckpoint,BoardToolCall):assert not list(db.scalars(select(model).where(model.run_id=='run')))


def test_provider_key_is_redacted_from_http_logs():
    from app.core.logging import JsonFormatter
    record=logging.LogRecord('httpx',logging.INFO,'fixture',1,'GET https://example.invalid/query?apikey=private-test-value&symbol=TCS',(),None)
    output=JsonFormatter().format(record)
    assert 'private-test-value' not in output and 'REDACTED' in output and 'symbol=TCS' in output


def test_fundamentals_missing_data_never_becomes_price_derived_facts(histories):
    result=analysis.fundamentals_observation(histories)
    assert not result['available'] and not result['records'] and len(result['limitations'])==3


def test_provider_unavailability_is_bounded_cached_and_sanitized(monkeypatch):
    class Client:
        calls=0
        def __init__(self,**kwargs):assert kwargs['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,*args,**kwargs):
            Client.calls+=1
            raise TimeoutError('https://example.invalid/?apikey=private-test-value')
    monkeypatch.setattr(provider,'_CACHE',{})
    monkeypatch.setattr(provider.settings,'alpha_vantage_api_key','private-test-value')
    monkeypatch.setattr(provider.httpx,'Client',Client)
    first=provider._payload('TIME_SERIES_WEEKLY_ADJUSTED','RELIANCE.BSE')
    second=provider._payload('TIME_SERIES_WEEKLY_ADJUSTED','RELIANCE.BSE')
    assert first==second and not first['available'] and Client.calls==1
    assert 'private-test-value' not in json.dumps(first) and first['error_type']=='TimeoutError'


def test_exception_log_query_credentials_are_redacted():
    from app.core.logging import JsonFormatter
    import sys
    try:raise RuntimeError('https://example.invalid/?apikey=private-exception-key')
    except RuntimeError:
        record=logging.LogRecord('fixture',logging.ERROR,'fixture',1,'Provider failed',(),sys.exc_info())
        assert 'private-exception-key' not in JsonFormatter().format(record)


def test_routing_discards_model_invented_fractional_holdings_before_validation(monkeypatch):
    from types import SimpleNamespace
    raw={'investment':True,'confidence':.99,'source_mode':'indian_market','market_preferences':{'symbols':['RELIANCE','TCS'],'horizon_months':24,'investment_amount':100000,'weights':{'RELIANCE':.5,'TCS':.5}}}
    monkeypatch.setattr(agents,'_completion',lambda **kwargs:SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(raw)))],usage=None))
    result=agents.classify('Evaluate Indian Reliance and TCS for 24 months with INR 100000.',[])
    assert not result.clarification and result.market_preferences.weights=={}
    assert result.market_preferences.horizon_months==24 and result.market_preferences.symbols==['RELIANCE','TCS']


def test_schema_repair_explains_percentage_error_without_input_echo(monkeypatch):
    from types import SimpleNamespace
    replies=[{'RELIANCE':.6,'TCS':.4},{'RELIANCE':60,'TCS':40}];calls=[]
    def completion(**kwargs):
        calls.append(copy.deepcopy(kwargs['messages']))
        raw={'investment':True,'confidence':.99,'source_mode':'indian_market','market_preferences':{'symbols':['RELIANCE','TCS'],'weights':replies.pop(0)}}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(raw)))],usage=None)
    monkeypatch.setattr(agents,'_completion',completion)
    # Exercise schema repair directly: exact named holdings now route without an LLM.
    from app.investment.schemas import IntentResult
    result=agents.model_json(agents.PROMPTS['intent'],{'query':'Evaluate 60% Reliance and 40% TCS.'},IntentResult)
    assert result.market_preferences.weights=={'RELIANCE':60,'TCS':40} and len(calls)==2
    assert 'total 100%' in calls[-1][-1]['content'] and 'Validation issues' in calls[-1][-1]['content']


@pytest.mark.parametrize('message,code',[
    ('This is a premium endpoint. Subscribe for access.','subscription_required'),
    ('Our API rate limit is 25 requests per day. Upgrade to premium.','rate_limited'),
    ('Invalid API key.','invalid_credentials'),
    ('Invalid API call. Please check the symbol.','unsupported_request'),
    ('Service temporarily unavailable.','provider_unavailable'),
])
def test_provider_errors_distinguish_entitlement_quota_and_symbol_without_key_echo(message,code):
    raw={'Information':message+' apikey=private-test-key'}
    result=provider._provider_failure(raw)
    assert not result['available'] and result['error_code']==code
    assert 'private-test-key' not in json.dumps(result)


def test_provider_failure_parser_does_not_reject_normal_data():
    assert provider._provider_failure({'Meta Data':{'2. Symbol':'HDFCBANK.BSE'}}) is None


def test_rate_limit_cooldown_stops_other_symbols_but_preserves_cached_data(monkeypatch):
    import time
    class Response:
        def raise_for_status(self):pass
        def json(self):return {'Information':'API rate limit reached. Subscribe for higher limits.'}
    class Client:
        calls=0
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,*args,**kwargs):Client.calls+=1;return Response()
    good={'available':True,'data':{'fixture':'previously cached provider snapshot'},'fetched_at':'fixture'}
    monkeypatch.setattr(provider,'_CACHE',{('TIME_SERIES_WEEKLY_ADJUSTED','RELIANCE.BSE'):(time.monotonic(),43200,good)})
    monkeypatch.setattr(provider.settings,'alpha_vantage_api_key','private-test-value')
    monkeypatch.setattr(provider.httpx,'Client',Client)
    first=provider._payload('TIME_SERIES_WEEKLY_ADJUSTED','HDFCBANK.BSE')
    second=provider._payload('OVERVIEW','TCS.BSE')
    assert first['error_code']=='rate_limited' and second==first and Client.calls==1
    assert provider._payload('TIME_SERIES_WEEKLY_ADJUSTED','RELIANCE.BSE')==good
