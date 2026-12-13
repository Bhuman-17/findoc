"""Offline market-provider resilience contracts. No live keys, quotes or network."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import json
import threading
import time
from app.investment import market_data


def test_parallel_same_symbol_uses_one_network_call(monkeypatch):
    calls = []
    class Response:
        status_code = 200
        headers = {'content-length': '256'}
        def raise_for_status(self): pass
        def json(self): return {'Meta Data': {'2. Symbol': 'TCS.BSE'}}
    class Client:
        def __init__(self, **kwargs): assert kwargs['follow_redirects'] is False
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, *args, **kwargs):
            calls.append(kwargs['params']['symbol'])
            time.sleep(.03)
            return Response()
    monkeypatch.setattr(market_data, '_CACHE', {})
    monkeypatch.setattr(market_data, '_KEY_LOCKS', {})
    monkeypatch.setattr(market_data.settings, 'alpha_vantage_api_key', 'dummy-key')
    monkeypatch.setattr(market_data.httpx, 'Client', Client)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: market_data._payload('OVERVIEW', 'TCS.BSE'), range(8)))
    assert calls == ['TCS.BSE']
    assert len(results) == 8 and all(r['available'] for r in results)
    assert 'dummy-key' not in json.dumps(results)


def test_http_429_stops_subsequent_provider_calls(monkeypatch):
    counter = []
    class Response:
        status_code = 429
        headers = {}
    class Client:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, *args, **kwargs):
            counter.append(1)
            return Response()
    monkeypatch.setattr(market_data, '_CACHE', {})
    monkeypatch.setattr(market_data, '_KEY_LOCKS', {})
    monkeypatch.setattr(market_data.settings, 'alpha_vantage_api_key', 'dummy-key')
    monkeypatch.setattr(market_data.httpx, 'Client', Client)
    a = market_data._payload('OVERVIEW', 'TCS.BSE')
    b = market_data._payload('OVERVIEW', 'INFY.BSE')
    assert a == b and a['error_code'] == 'rate_limited'
    assert len(counter) == 1
    assert market_data.provider_status()['quota_status'] == 'rate_limited'


def test_diagnostics_do_not_touch_network_or_expose_credential(monkeypatch):
    monkeypatch.setattr(market_data, '_CACHE', {})
    monkeypatch.setattr(market_data.settings, 'alpha_vantage_api_key', 'private-provider-token')
    monkeypatch.setattr(market_data.httpx, 'Client', lambda **kwargs: (_ for _ in ()).throw(AssertionError('No network allowed')))
    status = market_data.provider_status()
    assert status['configured'] is True and status['reachable'] == 'not_checked'
    assert 'private-provider-token' not in json.dumps(status)


def test_unconfigured_key_reports_actionable_error(monkeypatch):
    monkeypatch.setattr(market_data, '_CACHE', {})
    monkeypatch.setattr(market_data.settings, 'alpha_vantage_api_key', '')
    result = market_data._payload('OVERVIEW', 'TCS.BSE')
    assert result['available'] is False and result['error_code'] == 'not_configured'
