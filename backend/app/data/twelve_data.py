"""Optional Twelve Data weekly price adapter for the existing Indian-market Board.

This module deliberately does not change graph topology, saved states or historical
prices from other providers. A missing entitlement returns a typed failure, never
substitutes a similarly named stock, and never manufactures prices.

Basic-plan exchange access must be verified per symbol before demonstration. The
small in-process cache is NOT a multi-worker rate limiter or a storage license.
"""
from copy import deepcopy
from datetime import date, datetime, timezone, timedelta
import math
import threading
import time
import httpx
from app.core.settings import settings
from app.investment.universe import UNIVERSE, canonical_symbol

URL = 'https://api.twelvedata.com/time_series'
DOC_URL = 'https://twelvedata.com/docs#time-series'
_MAX_BYTES = 4 * 1024 * 1024
_LOCK = threading.RLock()
_CACHE = {}
_KEY_LOCKS = {}
_QUOTA_KEY = ('quota', 'cooldown')


def status():
    with _LOCK:
        limited = _CACHE.get(_QUOTA_KEY)
        blocked = bool(limited and time.monotonic() - limited[0] < limited[1])
    return {'provider': 'Twelve Data', 'configured': bool(settings.twelve_data_api_key),
            'reachable': 'not_checked', 'quota_status': 'cooldown' if blocked else 'not_checked',
            'endpoint': 'time_series', 'interval': '1week', 'adjustment': 'splits',
            'market_entitlement': 'verify_india_and_instrument_coverage',
            'note': 'Free plan does not guarantee NSE/BSE entitlement; this check makes no billable request.'}


def _cached(key):
    with _LOCK:
        row = _CACHE.get(key)
        if row and time.monotonic() - row[0] < row[1]:
            return deepcopy(row[2])
    return None


def _save(key, value, ttl):
    with _LOCK:
        if len(_CACHE) >= 128 and key not in _CACHE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (time.monotonic(), ttl, deepcopy(value))


def _fetch(symbol, exchange, years):
    key = (symbol, exchange, years)
    result = _cached(key)
    if result is not None:
        return result
    with _LOCK:
        lock = _KEY_LOCKS.setdefault(key, threading.Lock())
    with lock:
        result = _cached(key)
        if result is not None:
            return result
        cooldown = _cached(_QUOTA_KEY)
        if cooldown is not None:
            return cooldown
        if not settings.twelve_data_api_key:
            return {'available': False, 'error_code': 'not_configured',
                    'reason': 'Twelve Data API key has not been configured on the backend.'}
        try:
            from .transport import read_json,ProviderHTTPError
            data=read_json(URL,params={
                'symbol':symbol,'exchange':exchange,'interval':'1week','adjust':'splits',
                'outputsize':min(520,int(math.ceil(years*54)+15)),'apikey':settings.twelve_data_api_key,
            },max_bytes=_MAX_BYTES)
            if data.get('status')=='error' or data.get('code'):
                code=data.get('code')
                error=('rate_limited' if code==429 else 'subscription_or_access_denied' if code in (401,403)
                       else 'unsupported_request' if code in (400,404) else 'provider_unavailable')
                result={'available':False,'error_code':error,'reason':'Twelve Data did not serve this exact symbol, interval or account entitlement.'}
            else:result={'available':True,'data':data,'fetched_at':datetime.now(timezone.utc).isoformat()}
        except ProviderHTTPError as exc:
            error=('rate_limited' if exc.status_code==429 else 'subscription_or_access_denied' if exc.status_code in (401,403)
                   else 'unsupported_request' if exc.status_code in (400,404) else 'provider_unavailable')
            result={'available':False,'error_code':error,'http_status':exc.status_code,
                    'reason':'Twelve Data did not serve this exact security, exchange or endpoint.'}
        except Exception as exc:
            result = {'available': False, 'error_code': 'provider_unavailable',
                      'reason': 'Twelve Data request failed; no price was substituted.',
                      'error_type': type(exc).__name__}
        if result.get('error_code') == 'rate_limited':
            _save(_QUOTA_KEY, result, 900)
        _save(key, result, 21600 if result['available'] else 60)
        return deepcopy(result)


def weekly_history(symbol: str, lookback_years: int = 5) -> dict:
    symbol = canonical_symbol(symbol)
    company = UNIVERSE[symbol]
    exchange = company.get('exchange')
    base = {'symbol': symbol, 'entity': company['name'], 'source': 'Twelve Data',
            'url': DOC_URL, 'currency': 'INR', 'exchange': exchange,
            'interval': 'weekly split-adjusted close', 'lookback_years': lookback_years}
    if exchange not in ('BSE', 'NSE') or not company.get('provider_symbol') and not company.get('public_symbol'):
        return {**base, 'available': False, 'error_code': 'unsupported_security',
                'reason': 'No independently identified traded NSE/BSE security is configured.'}
    result = _fetch(symbol, exchange, lookback_years)
    if not result.get('available'):
        return {**base, **result}
    data = result['data']
    meta = data.get('meta', {})
    if not isinstance(meta, dict):
        return {**base, 'available': False, 'reason': 'Market metadata is missing.'}
    actual_symbol = str(meta.get('symbol', '')).upper().split(':')[0]
    returned_currency = str(meta.get('currency', '')).upper()
    actual_exchange = str(meta.get('exchange', '')).upper()
    mic = str(meta.get('mic_code', '')).upper()
    allowed_mic = {'NSE': 'XNSE', 'BSE': 'XBOM'}[exchange]
    allowed_names = {'NSE': ('NSE', 'NATIONAL STOCK EXCHANGE', 'NSE INDIA'),
                     'BSE': ('BSE', 'BOMBAY STOCK EXCHANGE', 'BSE INDIA')}[exchange]
    if (actual_symbol != symbol or returned_currency != 'INR' or
        (mic and mic != allowed_mic) or
        (actual_exchange and actual_exchange not in allowed_names) or
        (not mic and not actual_exchange)):
        return {**base, 'available': False, 'error_code': 'identity_mismatch',
                'reason': 'Provider did not confirm the requested Indian exchange, exact ticker and INR currency.'}
    if meta.get('interval') not in (None, '1week'):
        return {**base, 'available': False, 'reason': 'Provider interval did not match requested weekly observations.'}
    values = data.get('values', [])
    if not isinstance(values, list) or len(values) > 550:
        return {**base, 'available': False, 'reason': 'Market time series is missing or oversized.'}
    prices = []
    today = date.today()
    cutoff = today.toordinal() - math.ceil(365.25 * lookback_years)
    try:
        for item in values:
            observed = date.fromisoformat(item['datetime'][:10])
            price = float(item['close'])
            if observed > today or not math.isfinite(price) or price <= 0:
                raise ValueError('Invalid market observation')
            # Keep the provider's period label, excluding the currently open week.
            if observed >= today-timedelta(days=today.weekday()):continue
            if observed.toordinal() >= cutoff:
                prices.append({'date': observed.isoformat(), 'adjusted_close': price})
        prices.sort(key=lambda r: r['date'])
        if len({r['date'] for r in prices}) != len(prices):
            raise ValueError('Duplicate date')
        if len(prices) < 105 or (date.fromisoformat(prices[-1]['date']) - date.fromisoformat(prices[0]['date'])).days < 700:
            return {**base, 'available': False, 'reason': 'At least two years of valid weekly history are required.'}
        if (today - date.fromisoformat(prices[-1]['date'])).days > 21:
            return {**base, 'available': False, 'reason': 'Market history is stale; no current-return illustration was produced.',
                    'as_of': prices[-1]['date']}
    except (TypeError, KeyError, ValueError, AttributeError):
        return {**base, 'available': False, 'reason': 'Provider history failed timestamp or numeric validation.'}
    return {**base, 'available': True, 'series': prices, 'as_of': prices[-1]['date'],
            'first_date': prices[0]['date'], 'last_adjusted_close': prices[-1]['adjusted_close'],
            'fetched_at': result['fetched_at'], 'provider_symbol': symbol,
            'limitations': [
                'Split-adjusted weekly closes exclude dividends; historical price returns are not total returns.',
                'Prices are dated reference observations, not executable live quotes.',
                'Historical price behavior does not predict future investment performance.',
            ]}
