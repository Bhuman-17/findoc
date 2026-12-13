"""Documented Alpha Vantage BSE data, bounded requests and content-free errors."""
from copy import deepcopy
from datetime import date, datetime, timezone
import math
import threading
import time
import httpx
from app.core.settings import settings
from app.investment.universe import UNIVERSE, canonical_symbol

API_URL='https://www.alphavantage.co/query'
DOC_URL='https://www.alphavantage.co/documentation/'
_CACHE: dict = {}
_LOCK=threading.RLock()
_KEY_LOCKS: dict[tuple[str,str], threading.Lock] = {}
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024



def _provider_failure(data: dict) -> dict | None:
    """Classify provider status without exposing messages that may contain a key."""
    text=' '.join(str(data.get(key,'')) for key in ('Error Message','Information','Note')).lower()
    if not any(data.get(key) for key in ('Error Message','Information','Note')):
        return None
    if any(term in text for term in ('invalid api key','invalid apikey','apikey is invalid','api key is invalid')):
        code='invalid_credentials';reason='The market-data provider rejected the API key. Check the server-side credential.'
    elif any(term in text for term in ('rate limit','call frequency','requests per day','request per day','25 requests','api call frequency')):
        code='rate_limited';reason='Market-data request limit reached. Wait for the provider reset or reduce repeated requests; no data was substituted.'
    elif any(term in text for term in ('premium','subscribe','subscription')):
        code='subscription_required';reason='This provider endpoint requires subscription access. Verify plan entitlement and Indian-company coverage before upgrading.'
    elif any(term in text for term in ('invalid api call','invalid symbol','not supported')):
        code='unsupported_request';reason='The provider did not support this symbol/function request. No company was substituted.'
    else:
        code='provider_unavailable';reason='The provider returned no usable data for this request. Availability has not been established.'
    return {'available':False,'error_code':code,'reason':reason}


def _cached(key):
    """Read only fresh, bounded cache entries while holding the shared lock."""
    with _LOCK:
        entry = _CACHE.get(key)
        if entry and time.monotonic() - entry[0] < entry[1]:
            return deepcopy(entry[2])
    return None


def _remember(key, value, ttl):
    with _LOCK:
        if len(_CACHE) >= 128 and key not in _CACHE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (time.monotonic(), ttl, deepcopy(value))


def provider_status():
    """Non-network diagnostics; never expose credentials, private responses or URLs with keys."""
    cooldown = _cached(('provider-status', 'rate-limit'))
    with _LOCK:
        snapshot_count = sum(
            bool(value[2].get('available'))
            and time.monotonic() - value[0] < value[1]
            for key, value in _CACHE.items()
            if key != ('provider-status', 'rate-limit')
        )
    from .twelve_data import status as twelve_status
    return {
        'primary': twelve_status() if settings.market_data_provider.lower() == 'twelvedata' else 'Alpha Vantage',
        'simfin': {'configured': bool(settings.simfin_api_key), 'scope': 'US financial statements only', 'network': 'not_checked'},
        'twelve_data': twelve_status(),
        'provider': 'Alpha Vantage',
        'configured': bool(settings.alpha_vantage_api_key),
        'reachable': 'not_checked',  # Do not burn the provider quota on a health check.
        'quota_status': 'rate_limited' if cooldown else 'not_checked',
        'cached_successful_requests': snapshot_count,
        'history_endpoint': 'TIME_SERIES_WEEKLY_ADJUSTED',
        'history_entitlement': 'verify_symbol_coverage_and_quota',
        'fundamentals_endpoint': 'OVERVIEW',
        'fundamentals_entitlement': 'premium_per_provider_documentation',
        'public_history': 'unofficial; separately validated; no API key',
        'guidance': ('This is a configuration/cache check, not proof of usable symbol coverage, '
                     'historical entitlement or commercial market-data licensing.'),
    }


def _payload(function: str, symbol: str) -> dict:
    """One in-flight request per identical symbol; other symbols do not block cache reads.

    Quota failures pause additional network calls while allowing validated cached
    results. A restart or second server worker has an independent cache: production
    requires a shared provider gateway with a distributed rate limiter.
    """
    key = (function, symbol)
    cached = _cached(key)
    if cached is not None:
        return cached
    with _LOCK:
        key_lock = _KEY_LOCKS.setdefault(key, threading.Lock())
    with key_lock:
        cached = _cached(key)
        if cached is not None:
            return cached
        cooldown = _cached(('provider-status', 'rate-limit'))
        if cooldown is not None:
            return cooldown
        api_key = settings.alpha_vantage_api_key
        if not api_key:
            return {'available': False, 'error_code': 'not_configured',
                    'reason': 'Market-data credentials are not configured. Public filing research may still work.'}
        try:
            # Secret is passed only in the request params, never in a diagnostic.
            with httpx.Client(timeout=httpx.Timeout(12, connect=4), follow_redirects=False) as client:
                response = client.get(API_URL, params={'function': function, 'symbol': symbol, 'apikey': api_key})
                if getattr(response, 'status_code', 200) == 429:
                    result = {'available': False, 'error_code': 'rate_limited',
                              'reason': 'The market-data provider rejected further requests; no data was substituted.'}
                elif getattr(response, 'status_code', 200) in (401, 403):
                    result = {'available': False, 'error_code': 'subscription_or_access_denied',
                              'reason': 'Provider access or endpoint entitlement was denied. Check the API plan.'}
                else:
                    response.raise_for_status()
                    size = int(getattr(response, 'headers', {}).get('content-length', '0'))
                    if size > _MAX_RESPONSE_BYTES:
                        raise ValueError('Oversized market response')
                    data = response.json()
                    if not isinstance(data, dict):
                        raise ValueError('Invalid market provider JSON')
                    result = _provider_failure(data) or {
                        'available': True, 'data': data,
                        'fetched_at': datetime.now(timezone.utc).isoformat(),
                    }
        except Exception as exc:
            result = {'available': False, 'error_code': 'provider_unavailable',
                      'reason': 'Market provider request failed.', 'error_type': type(exc).__name__}
        if result.get('error_code') == 'rate_limited':
            # Provider may have a daily rather than a per-minute limit. A bounded
            # cooldown prevents each concurrent LangGraph agent from retrying.
            _remember(('provider-status', 'rate-limit'), result, 900)
        _remember(key, result, 43200 if result['available'] else 60)
        return deepcopy(result)


def _provider_weekly_history(symbol: str, lookback_years: int = 5) -> dict:
    symbol=canonical_symbol(symbol);company=UNIVERSE[symbol]
    if company.get('exchange')=='NSE':
        return {'available':False,'symbol':symbol,'entity':company['name'],'source':'Alpha Vantage','url':DOC_URL,'reason':'A verified configured-provider mapping is unavailable for this NSE listing; public NSE history remains a separate source.'}
    if not UNIVERSE[symbol].get('provider_symbol'):
        return {'available':False,'symbol':symbol,'entity':UNIVERSE[symbol]['name'],'source':'Verified issuer research','url':'https://www.ril.com/investor/resource-center/corporate-announcements','reason':'No verified traded listing and adjusted price history is configured for this IPO issuer. No other stock was substituted.','limitations':['An IPO disclosure is not a traded price history; a data-based future-return estimate is unavailable.']}
    result=_payload('TIME_SERIES_WEEKLY_ADJUSTED',company['provider_symbol'])
    base={'symbol':symbol,'entity':company['name'],'currency':'INR','exchange':'BSE',
          'provider_symbol':company['provider_symbol'],'source':'Alpha Vantage','url':DOC_URL,
          'interval':'weekly adjusted close','lookback_years':lookback_years}
    if not result['available']:return {**base,**result}
    data=result['data'];meta=data.get('Meta Data',{});returned=str(meta.get('2. Symbol','')).upper()
    if returned!=company['provider_symbol']:
        return {**base,'available':False,'reason':'Provider symbol identity did not match the requested BSE listing.'}
    rows=data.get('Weekly Adjusted Time Series',{})
    prices=[];today=date.today();cutoff=today.toordinal()-math.ceil(365.25*lookback_years)
    try:
        for day,row in sorted(rows.items()):
            observed=date.fromisoformat(day);price=float(row['5. adjusted close'])
            if observed>today or not math.isfinite(price) or price<=0:raise ValueError('Invalid observed price')
            if observed.toordinal()>=cutoff:prices.append({'date':day,'adjusted_close':price})
        if len(prices)<105 or (date.fromisoformat(prices[-1]['date'])-date.fromisoformat(prices[0]['date'])).days<700:
            return {**base,'available':False,'reason':'At least two years of valid weekly adjusted history are required.'}
        if (today-date.fromisoformat(prices[-1]['date'])).days>21:
            return {**base,'available':False,'reason':'Last weekly observation is stale; no current-return scenario was produced.','as_of':prices[-1]['date']}
    except (ValueError,KeyError,TypeError):
        return {**base,'available':False,'reason':'Provider history failed date/price validation.'}
    return {**base,'available':True,'series':prices,'as_of':prices[-1]['date'],'fetched_at':result['fetched_at'],
            'first_date':prices[0]['date'],'last_adjusted_close':prices[-1]['adjusted_close'],
            'limitations':['Adjusted weekly reference prices are not real-time executable quotes.','Historical data does not establish future returns.']}


def _preferred_provider_history(symbol: str, lookback_years: int) -> dict:
    """Try the selected provider first, and Alpha Vantage only when configured.

    Do not use a second exchange's prices or fabricate history when both fail.
    Public historical sources remain explicitly opt-in via 'auto'/'public'.
    """
    choice = settings.market_data_provider.strip().lower()
    if choice not in ('twelvedata', 'alphavantage'):
        return {'available': False, 'symbol': symbol, 'source': 'Market provider',
                'reason': 'Unrecognized MARKET_DATA_PROVIDER; supported values: twelvedata, alphavantage.'}
    if choice == 'alphavantage':
        return _provider_weekly_history(symbol, lookback_years)
    from .twelve_data import weekly_history as twelve_history
    primary = twelve_history(symbol, lookback_years)
    if primary.get('available'):
        return primary
    if not settings.alpha_vantage_api_key:
        return primary
    fallback = _provider_weekly_history(symbol, lookback_years)
    attempts = [{'source': primary.get('source', 'Twelve Data'), 'available': False,
                 'reason': primary.get('reason', 'Market access unavailable')},
                {'source': fallback.get('source', 'Alpha Vantage'),
                 'available': bool(fallback.get('available')), 'reason': fallback.get('reason', '')}]
    if fallback.get('available'):
        return {**fallback, 'source_attempts': attempts}
    return {**primary, 'source_attempts': attempts,
            'limitations': primary.get('limitations', []) +
            ['Alpha Vantage fallback unavailable: ' + fallback.get('reason', 'Provider did not return valid history')]}


def weekly_history(symbol: str, lookback_years: int = 5, source: str = 'provider') -> dict:
    """Keep persisted history_source semantics and existing Board state schema."""
    if source == 'provider':
        return _preferred_provider_history(symbol, lookback_years)
    if source not in ('auto', 'public'):
        raise ValueError('Unknown history source')
    from .public_history import weekly_history as public_history
    # Public-only mode must never call a paid API.
    if source == 'public':
        return public_history(symbol, lookback_years)
    # Prefer a configured, documented provider; public history is an
    # unofficial research-only fallback with different licensing/freshness.
    if settings.twelve_data_api_key and settings.market_data_provider.lower() == 'twelvedata':
        provider = _preferred_provider_history(symbol, lookback_years)
        if provider.get('available'):
            return provider
        public = public_history(symbol, lookback_years)
    else:
        public = public_history(symbol, lookback_years)
        if public.get('available'):
            return public
        provider = _preferred_provider_history(symbol, lookback_years)
    attempts = [{'source': provider.get('source', 'Configured provider'),
                 'available': bool(provider.get('available')), 'reason': provider.get('reason', '')},
                {'source': public.get('source', 'Public history'),
                 'available': bool(public.get('available')), 'reason': public.get('reason', '')}]
    if not (settings.twelve_data_api_key and settings.market_data_provider.lower() == 'twelvedata'):
        attempts.reverse()
    if public.get('available'):
        return {**public, 'source_attempts': attempts,
                'limitations': public.get('limitations', []) +
                ['Configured provider unavailable: ' + provider.get('reason', 'Not entitled')]}
    return {**provider, 'source_attempts': attempts,
            'limitations': provider.get('limitations', []) +
            ['Public history unavailable: ' + public.get('reason', 'No data')]}


def company_fundamentals(symbol: str) -> dict:
    symbol=canonical_symbol(symbol);company=UNIVERSE[symbol]
    if not company.get('provider_symbol'):return {'available':False,'symbol':symbol,'records':[],'reason':'No verified traded listing is configured; use official issuer disclosures.'}
    result=_payload('OVERVIEW',company['provider_symbol'])
    base={'symbol':symbol,'entity':company['name'],'source':'Alpha Vantage','url':DOC_URL,'records':[]}
    if not result['available']:return {**base,**result}
    data=result['data']
    if str(data.get('Symbol','')).upper()!=company['provider_symbol'] or str(data.get('Currency','')).upper()!='INR':
        return {**base,'available':False,'reason':'INR company fundamentals with matching BSE identity were not supplied by the provider.'}
    records=[];asof=data.get('LatestQuarter')
    for field,unit in [('MarketCapitalization','INR'),('RevenueTTM','INR'),('EBITDA','INR'),('PERatio','ratio'),('ProfitMargin','ratio')]:
        try:
            value=float(data[field])
            if not math.isfinite(value):continue
        except (ValueError,TypeError,KeyError):continue
        records.append({'entity':company['name'],'symbol':symbol,'metricId':field,'period':asof or 'Provider period unavailable',
                        'value':value,'unit':unit,'evidence':[{'symbol':symbol,'source':'Alpha Vantage OVERVIEW','url':DOC_URL,'as_of':asof,'fetched_at':result['fetched_at']}]})
    return {**base,'available':bool(records),'records':records,'fetched_at':result['fetched_at'],
            'reason':'' if records else 'Company financial observations unavailable.'}
