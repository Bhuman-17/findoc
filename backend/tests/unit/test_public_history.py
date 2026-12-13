"""Public-history trust boundaries and real scenario arithmetic; no live network."""
import copy
from datetime import datetime, timedelta
import json
import math
import httpx
import pytest
from app.investment import public_history as public, market_data, market_analysis as analysis
from app.investment.schemas import MarketPreferences

NOW = datetime(2026, 10, 17, 12, tzinfo=public.IST)


def payload(symbol='TCS'):
    start = NOW.date() - timedelta(days=365*3)
    dates = [start + timedelta(days=i) for i in range((NOW.date()-start).days)]
    dates = [d for d in dates if d.weekday() < 5]
    timestamps = [int(datetime(d.year,d.month,d.day,9,15,tzinfo=public.IST).timestamp()) for d in dates]
    prices = [100*math.exp(.0003*i+.02*math.sin(i*.1)) for i in range(len(dates))]
    return {'available':True,'fetched_at':NOW.isoformat(),'data':{'chart':{'error':None,'result':[{
        'meta':{'symbol':symbol+'.BO','currency':'INR','exchangeName':'BSE','instrumentType':'EQUITY',
                'exchangeTimezoneName':'Asia/Kolkata','dataGranularity':'1d'},
        'timestamp':timestamps,'indicators':{'adjclose':[{'adjclose':prices}],
        'quote':[{'close':[999999]*len(dates)}]}}]}}}


@pytest.fixture
def data(monkeypatch):
    p=payload()
    monkeypatch.setattr(public,'_now',lambda:NOW)
    monkeypatch.setattr(public,'_payload',lambda *args:copy.deepcopy(p))
    monkeypatch.setattr(public,'listed_companies',lambda:{})
    return p


def test_short_bse_history_can_use_verified_same_issuer_nse_listing(monkeypatch):
    original=payload();short=copy.deepcopy(original)
    row=short['data']['chart']['result'][0]
    row['timestamp']=row['timestamp'][-1:];row['indicators']['adjclose'][0]['adjclose']=row['indicators']['adjclose'][0]['adjclose'][-1:]
    nse=copy.deepcopy(original);nse['data']['chart']['result'][0]['meta'].update(symbol='TCS.NS',exchangeName='NSI')
    identity={'symbol':'TCS','name':'Tata Consultancy Services Limited','isin':'INE467B01029','public_symbol':'TCS.NS',
              'exchange':'NSE','identity_as_of':'2026-10-17','identity_source':'https://archives.nseindia.com/content/equities/EQUITY_L.csv'}
    monkeypatch.setattr(public,'_now',lambda:NOW)
    monkeypatch.setattr(public,'listed_companies',lambda:{'TCS':identity})
    monkeypatch.setattr(public,'_payload',lambda ticker,*args:copy.deepcopy(short if ticker=='TCS.BO' else nse))
    result=public.weekly_history('TCS')
    assert result['available'] and result['provider_symbol']=='TCS.NS' and result['exchange']=='NSE'
    assert result['listing_identity']['isin']==identity['isin'] and len(result['series'])>104
    assert not result['listing_source_attempts'][0]['available']
    # An alternate ticker is never accepted as a different issuer or currency.
    nse['data']['chart']['result'][0]['meta']['currency']='USD'
    assert not public.weekly_history('TCS')['available']
    identity['name']='Another Company Limited'
    calls=[]
    monkeypatch.setattr(public,'_payload',lambda ticker,*args:calls.append(ticker) or copy.deepcopy(short))
    assert not public.weekly_history('TCS')['available'] and calls==['TCS.BO']


def test_public_daily_sampling_uses_adjusted_prices_and_actual_completed_week_dates(data):
    r=public.weekly_history('TCS')
    assert r['available'] and r['provider_symbol']=='TCS.BO' and r['exchange']=='BSE'
    assert r['as_of']=='2026-10-16' and 150<len(r['series'])<160
    assert all(datetime.fromisoformat(v['date']).weekday()==4 for v in r['series'])
    assert r['last_adjusted_close']==pytest.approx(data['data']['chart']['result'][0]['indicators']['adjclose'][0]['adjclose'][-1])
    assert 'unofficial' in ' '.join(r['limitations'])


@pytest.mark.parametrize('field,value',[('symbol','OTHER.BO'),('currency','USD'),('exchangeName','NSE'),
    ('instrumentType','ETF'),('exchangeTimezoneName','America/New_York'),('dataGranularity','1wk')])
def test_wrong_listing_currency_type_timezone_or_interval_is_rejected(data,field,value):
    data['data']['chart']['result'][0]['meta'][field]=value
    assert not public.weekly_history('TCS')['available']


@pytest.mark.parametrize('problem',['raw_only','short','negative','nan','future','duplicate','misaligned','stale'])
def test_unusable_or_unadjusted_history_never_becomes_an_estimate(data,problem):
    row=data['data']['chart']['result'][0]
    prices=row['indicators']['adjclose'][0]['adjclose']
    if problem=='raw_only':row['indicators'].pop('adjclose')
    if problem=='short':row['timestamp']=row['timestamp'][-10:];prices[:]=prices[-10:]
    if problem=='negative':prices[0]=-1
    if problem=='nan':prices[0]=float('nan')
    if problem=='future':row['timestamp'][-1]=int((NOW+timedelta(days=2)).timestamp())
    if problem=='duplicate':row['timestamp'][1]=row['timestamp'][0]
    if problem=='misaligned':prices.pop()
    if problem=='stale':row['timestamp'][:]=[t-86400*28 for t in row['timestamp']]
    assert not public.weekly_history('TCS')['available']


def test_holiday_uses_last_actual_day_and_null_adjusted_price_is_not_filled(data):
    row=data['data']['chart']['result'][0]
    row['indicators']['adjclose'][0]['adjclose'][-1]=None
    r=public.weekly_history('TCS')
    assert r['available'] and r['as_of']=='2026-10-15'
    assert r['last_adjusted_close']!=999999


def test_in_progress_friday_is_excluded(data,monkeypatch):
    monkeypatch.setattr(public,'_now',lambda:NOW.replace(day=16,hour=11))
    r=public.weekly_history('TCS')
    assert r['available'] and r['as_of']=='2026-10-09'


def test_explicit_sources_fallback_and_legacy_provider_policy(monkeypatch):
    # Exercise the legacy Alpha/public ordering independently of operator .env.
    monkeypatch.setattr(market_data.settings,'market_data_provider','alphavantage')
    monkeypatch.setattr(market_data.settings,'twelve_data_api_key','')
    calls=[]
    monkeypatch.setattr(public,'weekly_history',lambda *a:{'available':True,'source':'Public','symbol':'TCS'})
    monkeypatch.setattr(market_data,'_provider_weekly_history',lambda *a:calls.append(a) or {'available':True,'source':'Provider','symbol':'TCS'})
    assert market_data.weekly_history('TCS',source='auto')['source']=='Public' and not calls
    assert market_data.weekly_history('TCS')['source']=='Provider' and len(calls)==1
    monkeypatch.setattr(public,'weekly_history',lambda *a:{'available':False,'source':'Public','symbol':'TCS','reason':'Too short'})
    assert not market_data.weekly_history('TCS',source='public')['available'] and len(calls)==1
    fallback=market_data.weekly_history('TCS',source='auto')
    assert fallback['available'] and fallback['source_attempts'][0]['reason']=='Too short'
    assert len(calls)==2
    with pytest.raises(ValueError):market_data.weekly_history('TCS',source='unknown')


def test_public_histories_feed_actual_solver_with_source_specific_provenance(monkeypatch):
    monkeypatch.setattr(public,'_now',lambda:NOW)
    monkeypatch.setattr(public,'_payload',lambda ticker,*args:payload(ticker.removesuffix('.BO')))
    monkeypatch.setattr(market_data,'_provider_weekly_history',lambda *args:pytest.fail('Public-only must not call API-key provider'))
    prefs=MarketPreferences(symbols=['TCS','RELIANCE','HDFCBANK'],history_source='public').model_dump()
    observation=analysis.history_observation(prefs)
    assert observation['available'] and len(observation['records'])==3
    assert all('finance.yahoo.com' in r['evidence'][0]['url'] for r in observation['records'])
    result=analysis.allocations(prefs,'all')
    assert result['available'] and all(s['feasible'] for s in result['scenarios'])
    assert all(h['source']=='Yahoo Finance public history' for h in result['history_sources'])
    for scenario in result['scenarios']:
        b=scenario['estimate_basis']
        assert scenario['estimated_horizon_return_pct']==pytest.approx(((1+b['weighted_mean_weekly_return_pct']/100)**b['period_weeks']-1)*100)
    assert any('unofficial' in reason for reason in result['limitations'])


@pytest.mark.parametrize('condition',['ok','redirect','forbidden','oversize'])
def test_public_transport_is_bounded_cached_and_does_not_bypass_access(monkeypatch,condition):
    monkeypatch.setattr(public,'_now',lambda:NOW)
    monkeypatch.setattr(public,'_CACHE',{})
    body=json.dumps(payload()['data']).encode()
    class Response:
        headers={'content-length':str(public.MAX_BYTES+1) if condition=='oversize' else str(len(body))}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def raise_for_status(self):
            if condition in ('redirect','forbidden'):
                raise httpx.HTTPStatusError('Untrusted body not echoed',request=httpx.Request('GET',public.API_URL),response=httpx.Response(302 if condition=='redirect' else 403))
        def iter_bytes(self):
            if condition!='ok':pytest.fail('Rejected body must not be read')
            yield body
    class Client:
        calls=0
        def __init__(self,**kwargs):assert kwargs['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def stream(self,method,url,params):
            Client.calls+=1
            assert url==public.API_URL+'/TCS.BO' and params['includeAdjustedClose']=='true'
            return Response()
    monkeypatch.setattr(public.httpx,'Client',Client)
    r=public.weekly_history('TCS')
    assert r['available']==(condition=='ok')
    assert public.weekly_history('TCS')['available']==r['available'] and Client.calls==1
    if condition!='ok':assert 'Untrusted' not in str(r)


def test_followup_preserves_legacy_source_and_explicit_change(monkeypatch):
    from app.investment import agents
    from app.investment.schemas import IntentResult
    previous={'source_mode':'indian_market','market_preferences':{'symbols':['TCS'],'horizon_months':24},'document_ids':[],'holdings':[]}
    monkeypatch.setattr(agents,'model_json',lambda *args:IntentResult(investment=True,confidence=.9,use_previous=True,market_preferences=MarketPreferences(horizon_months=60)))
    assert agents.classify('Make it five years',[],previous).market_preferences.history_source=='provider'
    monkeypatch.setattr(agents,'model_json',lambda *args:IntentResult(investment=True,confidence=.9,use_previous=True,market_preferences=MarketPreferences(history_source='public')))
    assert agents.classify('Use public history only',[],previous).market_preferences.history_source=='public'


def test_historical_special_saturday_session_is_retained(data):
    row=data['data']['chart']['result'][0]
    stamp=int(datetime(2025,2,1,9,15,tzinfo=public.IST).timestamp())
    index=next(i for i,t in enumerate(row['timestamp']) if t>stamp)
    row['timestamp'].insert(index,stamp)
    row['indicators']['adjclose'][0]['adjclose'].insert(index,112.0)
    r=public.weekly_history('TCS')
    assert r['available'] and {'date':'2025-02-01','adjusted_close':112.0} in r['series']



def test_public_reference_quote_uses_market_metadata_and_never_adjusted_history(data):
    meta=data['data']['chart']['result'][0]['meta']
    meta.update(regularMarketPrice=123.45,regularMarketTime=int((NOW-timedelta(hours=5)).timestamp()))
    # Historical arrays deliberately disagree; the quote must not use them.
    result=public.reference_quote('TCS.BSE')
    assert result['available'] and result['price']==123.45 and result['currency']=='INR'
    assert result['provider_symbol']=='TCS.BO' and result['quote_type']=='dated reference'
    assert result['as_of']==(NOW-timedelta(hours=5)).isoformat()


@pytest.mark.parametrize('field,value',[
    ('symbol','OTHER.BO'),('currency','USD'),('exchangeName','NSI'),
    ('instrumentType','ETF'),('exchangeTimezoneName','America/New_York'),
    ('regularMarketPrice',float('nan')),('regularMarketPrice',-1),
    ('regularMarketTime',int((NOW-timedelta(days=5)).timestamp())),
    ('regularMarketTime',int((NOW+timedelta(hours=1)).timestamp())),
])
def test_public_quote_rejects_wrong_identity_invalid_prices_and_bad_time(data,field,value):
    meta=data['data']['chart']['result'][0]['meta'];meta.update(regularMarketPrice=123.45,regularMarketTime=int(NOW.timestamp()))
    meta[field]=value
    assert not public.reference_quote('TCS')['available']


def test_public_quote_does_not_invent_an_ipo_listing_or_use_a_different_stock(monkeypatch):
    monkeypatch.setattr(public,'_payload',lambda *a:pytest.fail('No verified traded Jio Platforms mapping exists'))
    assert not public.reference_quote('JIOPLATFORMS')['available']


@pytest.mark.asyncio
async def test_market_provider_failure_falls_back_to_verified_public_quote_without_graph_or_llm(data,monkeypatch):
    from app.services.mcp_service import financial_mcp
    from app.services.guardrails import financial_guardrails
    from app.core.settings import settings
    monkeypatch.setattr(settings,'mcp_enabled',True)
    meta=data['data']['chart']['result'][0]['meta'];meta.update(regularMarketPrice=123.45,regularMarketTime=int(NOW.timestamp()))
    async def unavailable(*args,**kwargs):raise RuntimeError('Controlled primary provider outage')
    monkeypatch.setattr(financial_mcp,'_get',unavailable)
    monkeypatch.setattr(public,'live_quote',lambda symbol:{'available':False,'reason':'Controlled NSE/BSE outage'})
    result=await financial_mcp.query('What is the current TCS stock price?')
    assert result['available'] and result['data']['price']==123.45 and result['data']['provider_symbol']=='TCS.BO'
    # P1.3 (2026-11-13): plain words, no audit wording ("reference observation", "provider unavailable");
    # the observation date travels in the evidence and is shown once on the quote tile.
    assert '₹123.45' in result['answer'] and 'provider' not in result['answer'].lower()
    assert result['evidence'][0]['period'].startswith('2026-10-17')
    assert financial_guardrails.verify_numbers(result['answer'],result['evidence'])['verified']
