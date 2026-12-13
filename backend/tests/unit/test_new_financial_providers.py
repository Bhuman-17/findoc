"""Offline adapter checks: no keys, provider calls, or live exchange data required."""
from datetime import date, timedelta
from unittest.mock import patch
import pandas as pd

from app.financial_data import twelve_data, simfin_data
from app.investment import market_data


def _weekly(count=180):
    # Most recent observed trading week within <= 7 days.
    end = date.today() - timedelta(days=date.today().weekday())
    return [{'datetime': (end-timedelta(weeks=i)).isoformat(), 'close':str(100+i)}
            for i in range(count)]


def test_twelve_accepts_correct_identity_and_split_adjusted_prices(monkeypatch):
    payload = {'available': True, 'fetched_at': '2026-10-22T00:00:00+00:00',
               'data': {'meta': {'symbol': 'RELIANCE', 'currency':'INR', 'exchange':'BSE',
                                 'mic_code':'XBOM', 'interval':'1week'}, 'values':_weekly()}}
    monkeypatch.setattr(twelve_data, '_fetch', lambda *args: payload)
    row = twelve_data.weekly_history('RELIANCE', 4)
    assert row['available'] is True
    assert row['symbol'] == 'RELIANCE' and row['exchange'] == 'BSE'
    assert len(row['series']) >= 105
    assert row['series'][0]['date'] < row['series'][-1]['date']
    assert 'exclude dividends' in ' '.join(row['limitations'])


def test_twelve_rejects_lookalike_and_wrong_currency(monkeypatch):
    for metadata in ({'symbol':'RELIANCE', 'currency':'USD', 'exchange':'BSE', 'mic_code':'XBOM'},
                     {'symbol':'RELIANCE', 'currency':'INR', 'exchange':'NSE', 'mic_code':'XNSE'},
                     {'symbol':'RELIANCE2', 'currency':'INR', 'exchange':'BSE', 'mic_code':'XBOM'}):
        monkeypatch.setattr(twelve_data, '_fetch', lambda *args: {'available':True,'data':{
            'meta':metadata, 'values':_weekly()},'fetched_at':'2026-10-22T00:00:00Z'})
        assert twelve_data.weekly_history('RELIANCE',3)['error_code'] == 'identity_mismatch'


def test_twelve_fails_closed_on_premium_and_quota(monkeypatch):
    monkeypatch.setattr(twelve_data, '_fetch', lambda *args: {'available':False,
        'error_code':'subscription_or_access_denied', 'reason':'Exchange entitlement denied'})
    result=twelve_data.weekly_history('RELIANCE',5)
    assert not result['available'] and 'series' not in result


def test_provider_fallback_does_not_fake_quotes(monkeypatch):
    monkeypatch.setattr(market_data.settings, 'market_data_provider', 'twelvedata')
    monkeypatch.setattr(market_data.settings, 'alpha_vantage_api_key', '')
    monkeypatch.setattr(__import__('app.investment.twelve_data', fromlist=['x']), 'weekly_history', lambda *args:{'available':False,'symbol':'RELIANCE','source':'Twelve Data','reason':'No premium access'})
    row=market_data.weekly_history('RELIANCE',5,'provider')
    assert not row['available']
    assert 'series' not in row


def test_provider_uses_twelve_data_before_alphavantage(monkeypatch):
    monkeypatch.setattr(market_data.settings, 'market_data_provider', 'twelvedata')
    monkeypatch.setattr(market_data.settings, 'alpha_vantage_api_key', 'fake')
    monkeypatch.setattr(__import__('app.investment.twelve_data', fromlist=['x']), 'weekly_history', lambda *args:{'available':True,'symbol':'RELIANCE','series':[]})
    monkeypatch.setattr(market_data, '_provider_weekly_history', lambda *args: (_ for _ in ()).throw(AssertionError('fallback used')))
    assert market_data.weekly_history('RELIANCE',5,'provider')['available']


def test_simfin_normalization_has_explicit_us_vendor_provenance():
    frame=pd.DataFrame([{'Ticker':'MSFT','Report Date':'2025-06-30','Currency':'USD','Revenue':10,'Net Income':2},
                        {'Ticker':'AAPL','Report Date':'2025-06-30','Currency':'USD','Revenue':99,'Net Income':50}])
    records=simfin_data._normalize_frame(frame,'MSFT','income')
    assert len(records)==2
    assert {r['value'] for r in records}=={10.0,2.0}
    assert all(r['unit'].startswith('USD') and r['symbol']=='MSFT' for r in records)
    assert all(r['evidence'][0]['source_type']=='third_party_aggregation' for r in records)


def test_simfin_disabled_fails_closed(monkeypatch):
    monkeypatch.setattr(simfin_data.settings, 'simfin_enabled', False)
    row = simfin_data.company_statements('MSFT')
    assert not row['available'] and not row['records']


def test_sec_annual_facts_restricts_to_valid_10k_and_exact_cik():
    from app.financial_data import sec_edgar
    sample={'cik':789,'entityName':'Example Inc.','facts':{'us-gaap':{'NetIncomeLoss':{'units':{'USD':[
        {'fy':2025,'fp':'FY','form':'10-K','start':'2024-01-01','end':'2024-12-31',
         'filed':'2025-02-01','val':99,'accn':'fake-10k'},
        {'fy':2025,'fp':'FY','form':'8-K','start':'2024-01-01','end':'2024-12-31',
         'filed':'2025-02-02','val':999,'accn':'fake-8k'},
        {'fy':2025,'fp':'FY','form':'10-K','start':'2024-10-01','end':'2024-12-31',
         'filed':'2025-02-02','val':999,'accn':'fake-quarter'}
    ]}}}}}
    records=sec_edgar._annual_facts(sample,'EXAMPLE',789)
    assert len(records)==1 and records[0]['value']==99
    assert records[0]['period_end']=='2024-12-31'
    assert not sec_edgar._annual_facts(sample,'EXAMPLE',999)
