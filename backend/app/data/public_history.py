"""No-key public BSE history. Availability is not a licensed-feed guarantee."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math
import re
import threading
import time
import httpx
from app.investment.universe import UNIVERSE, canonical_symbol, listed_companies

API_URL = 'https://query1.finance.yahoo.com/v8/finance/chart'
MAX_BYTES = 4 * 1024 * 1024
IST = timezone(timedelta(hours=5, minutes=30))
_CACHE = {}
_LOCK = threading.RLock()


def _now():
    return datetime.now(IST)


def _payload(symbol, years):
    key = (symbol, years, _now().date().isoformat())
    with _LOCK:
        cached = _CACHE.get(key)
        if cached and time.monotonic() - cached[0] < cached[1]:
            return deepcopy(cached[2])
        now = _now()
        start = now - timedelta(days=math.ceil(365.25 * years) + 8)
        params = {'period1': int(start.timestamp()), 'period2': int(now.timestamp()),
                  'interval': '1d', 'includeAdjustedClose': 'true', 'events': 'div,splits'}
        started = time.monotonic()
        try:
            with httpx.Client(timeout=httpx.Timeout(12, connect=4), follow_redirects=False,
                              headers={'User-Agent': 'FinDoc/6.5 public-history'}) as client:
                with client.stream('GET', API_URL + '/' + symbol, params=params) as response:
                    response.raise_for_status()
                    if int(response.headers.get('content-length', '0')) > MAX_BYTES:
                        raise ValueError('Oversize response')
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > MAX_BYTES or time.monotonic() - started > 20:
                            raise ValueError('Response limit exceeded')
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('Invalid response')
            result = {'available': True, 'data': data, 'fetched_at': now.isoformat()}
        except Exception as exc:
            # Never expose provider response bodies, credentials or request headers.
            result = {'available': False, 'error_code': 'public_history_unavailable',
                      'reason': 'Public history request failed; no access restriction was bypassed.',
                      'error_type': type(exc).__name__}
        if len(_CACHE) >= 128:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (time.monotonic(), 43200 if result['available'] else 60, result)
        return deepcopy(result)


def _listing_history(symbol, lookback_years=5, listing=None):
    symbol = canonical_symbol(symbol)
    company = listing or UNIVERSE[symbol]
    if not company.get('provider_symbol') and not company.get('public_symbol'):
        return {'available':False,'symbol':symbol,'entity':UNIVERSE[symbol]['name'],'source':'Verified issuer research','url':'https://www.ril.com/investor/resource-center/corporate-announcements','reason':'No verified traded listing and adjusted price history is configured for this IPO issuer. No other stock was substituted.','limitations':['An IPO disclosure is not a traded price history; a data-based future-return estimate is unavailable.']}
    ticker = company.get('public_symbol') or symbol + '.BO'
    exchange=company['exchange']
    expected_exchange='NSI' if exchange=='NSE' else 'BSE'
    base = {'symbol': symbol, 'entity': UNIVERSE[symbol]['name'], 'currency': 'INR',
            'exchange': exchange, 'provider_symbol': ticker, 'source': 'Yahoo Finance public history',
            'url': 'https://finance.yahoo.com/quote/' + ticker + '/history/',
            'interval': 'weekly last observed adjusted daily close', 'lookback_years': lookback_years,
            'limitations': ['Public chart access is unofficial and may be unavailable or change.',
                            'Provider-adjusted close is used; split/dividend adjustments are not independently audited.',
                            'Reference history is not a real-time executable quote or a future-return forecast.']}
    result = _payload(ticker, lookback_years)
    if not result['available']:
        return {**base, **result}
    try:
        chart = result['data']['chart']
        rows = chart['result']
        if chart.get('error') or not isinstance(rows, list) or len(rows) != 1:
            raise ValueError('No single history result')
        row = rows[0]
        meta = row['meta']
        if (meta.get('symbol') != ticker or meta.get('currency') != 'INR'
                or meta.get('exchangeName') != expected_exchange or meta.get('instrumentType') != 'EQUITY'
                or meta.get('exchangeTimezoneName') not in ('Asia/Kolkata', 'Asia/Calcutta')
                or meta.get('dataGranularity') != '1d'):
            raise ValueError('Listing/currency/timezone/granularity mismatch')
        timestamps = row['timestamp']
        adjusted = row['indicators']['adjclose'][0]['adjclose']
        if not isinstance(timestamps, list) or len(timestamps) != len(adjusted):
            raise ValueError('Missing aligned adjusted-close series')
        now = _now()
        today = now.date()
        cutoff = today - timedelta(days=math.ceil(365.25 * lookback_years))
        week_start = today - timedelta(days=today.weekday())
        last_complete_friday = week_start + timedelta(days=4)
        if today.weekday() < 4 or (today.weekday() == 4 and now.hour < 16):
            last_complete_friday -= timedelta(days=7)
        weeks = {}
        previous = None
        seen_dates = set()
        for stamp, value in zip(timestamps, adjusted):
            if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or not math.isfinite(stamp):
                raise ValueError('Invalid timestamp')
            observed = datetime.fromtimestamp(stamp, IST).date()
            if observed > today or observed in seen_dates or (previous is not None and stamp <= previous):
                raise ValueError('Invalid date ordering')
            previous = stamp
            seen_dates.add(observed)
            if value is None:
                continue  # Missing prices are never filled from raw closes.
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError('Invalid adjusted price')
            friday = observed + timedelta(days=4-observed.weekday())
            if observed < cutoff or friday > last_complete_friday or (observed == today and now.hour < 16):
                continue
            weeks[friday] = {'date': observed.isoformat(), 'adjusted_close': float(value)}
        prices = [weeks[week] for week in sorted(weeks)]
        if len(prices) < 105 or (datetime.fromisoformat(prices[-1]['date']) - datetime.fromisoformat(prices[0]['date'])).days < 700:
            return {**base, 'available': False, 'error_code': 'insufficient_public_history',
                    'reason': 'Public source did not provide two years of valid completed-week adjusted history.'}
        if (today - datetime.fromisoformat(prices[-1]['date']).date()).days > 21:
            raise ValueError('Stale public history')
        return {**base, 'available': True, 'series': prices, 'as_of': prices[-1]['date'],
                'first_date': prices[0]['date'], 'last_adjusted_close': prices[-1]['adjusted_close'],
                'fetched_at': result['fetched_at'],
                'sampling': 'Last observed listing session per calendar week, including historical special weekend sessions; current incomplete days/weeks excluded; dates are actual observations.'}
    except (KeyError, IndexError, TypeError, ValueError, OverflowError, OSError):
        return {**base, 'available': False, 'error_code': 'invalid_public_history',
                'reason': 'Public history failed listing, currency, adjusted-price, date or freshness validation.'}



def weekly_history(symbol, lookback_years=5):
    """Permit an explicitly verified same-issuer NSE listing when BSE history is too short."""
    symbol = canonical_symbol(symbol)
    primary = _listing_history(symbol, lookback_years)
    if primary.get('error_code') != 'insufficient_public_history' or primary.get('exchange') != 'BSE':
        return primary
    identity = listed_companies().get(symbol) or {}
    normalize = lambda name: ''.join(w for w in re.findall(r'[a-z0-9]+', name.lower())
                                    if w not in {'the', 'company', 'limited', 'ltd', 'co'})
    if (identity.get('symbol') != symbol or identity.get('exchange') != 'NSE'
            or identity.get('public_symbol') != symbol + '.NS'
            or identity.get('identity_source') != 'https://archives.nseindia.com/content/equities/EQUITY_L.csv'
            or not re.fullmatch(r'IN[A-Z0-9]{10}', identity.get('isin', ''))
            or normalize(identity.get('name', '')) != normalize(UNIVERSE[symbol]['name'])):
        return primary
    secondary = _listing_history(symbol, lookback_years, identity)
    attempts = [{'provider_symbol': primary['provider_symbol'], 'exchange': 'BSE', 'available': False,
                 'reason': primary['reason']},
                {'provider_symbol': secondary.get('provider_symbol'), 'exchange': 'NSE',
                 'available': bool(secondary.get('available')), 'reason': secondary.get('reason', '')}]
    if not secondary.get('available'):
        return {**primary, 'listing_source_attempts': attempts}
    return {**secondary, 'listing_identity': {k: identity[k] for k in
            ('symbol', 'name', 'isin', 'identity_source', 'identity_as_of')},
            'listing_source_attempts': attempts,
            'limitations': [*secondary.get('limitations', []),
                'The BSE public listing supplied insufficient history. Used this same issuer’s verified NSE listing instead; exchange and original source dates are recorded.']}


def reference_quote(symbol):
    """Dated public market observation; never an adjusted-history value or forecast."""
    symbol=canonical_symbol(symbol);company=UNIVERSE[symbol]
    ticker=company.get('public_symbol') or (symbol+'.BO' if company.get('provider_symbol') else None)
    base={'symbol':symbol,'entity':company['name'],'currency':'INR','exchange':company['exchange'],
          'source':'Yahoo Finance public reference quote','quote_type':'dated reference',
          'provider_symbol':ticker,'url':'https://finance.yahoo.com/quote/'+ticker+'/' if ticker else ''}
    if not ticker:return {**base,'available':False,'reason':'A verified traded listing is not configured for this issuer.'}
    result=_payload(ticker,2)
    if not result.get('available'):return {**base,'available':False,'reason':'Public quote source is unavailable.'}
    try:
        chart=result['data']['chart'];rows=chart['result']
        if chart.get('error') or not isinstance(rows,list) or len(rows)!=1:raise ValueError('Quote identity missing')
        meta=rows[0]['meta'];expected='NSI' if company['exchange']=='NSE' else 'BSE'
        if (meta.get('symbol')!=ticker or meta.get('currency')!='INR' or meta.get('exchangeName')!=expected
            or meta.get('instrumentType')!='EQUITY' or meta.get('exchangeTimezoneName') not in ('Asia/Kolkata','Asia/Calcutta')):
            raise ValueError('Quote listing identity mismatch')
        price=float(meta['regularMarketPrice']);timestamp=meta['regularMarketTime']
        if isinstance(timestamp,bool) or not math.isfinite(float(timestamp)) or not math.isfinite(price) or price<=0:raise ValueError('Invalid quote')
        observed=datetime.fromtimestamp(float(timestamp),IST);age=(_now()-observed).total_seconds()
        if age < -300 or age>4*86400:raise ValueError('Quote observation is stale or future-dated')
        return {**base,'available':True,'price':price,'as_of':observed.isoformat(),'fetched_at':result['fetched_at'],
                'limitations':['Public reference observation, not a real-time executable quote.','Public chart access is unofficial and can be unavailable.','Observation date is shown; weekends, holidays and caching can delay updates.']}
    except (KeyError,IndexError,TypeError,ValueError,OverflowError):
        return {**base,'available':False,'reason':'Public quote failed listing, currency, price or observation-time validation.'}



_PLAIN_TICKER = re.compile(r'^[A-Z0-9&-]{1,20}$')

# ---- Answer-chart history (daily closes) -------------------------------------------------------
# Relaxed rules for answer charts only (the Investment Board keeps the strict 2-year weekly rules
# above). Sources, best first: Yahoo .NS (range=1y/2y), Yahoo .BO, Twelve Data daily (NSE),
# Alpha Vantage daily (.BSE). Live diagnosis 2026-11-12: Yahoo .NS returned 248 daily points for
# HDFCBANK/ICICIBANK/INFY/TMPV while .BO with period1/period2 returned one point.
HIST_OK_TTL = 12 * 3600
HIST_FAIL_TTL = 10 * 60
HIST_MIN_POINTS = 5
HIST_MAX_AGE_DAYS = 10
_HIST_CACHE = {}
_HIST_LOCK = threading.RLock()
SOURCE_NAMES = {'yahoo': 'Yahoo Finance public history', 'twelvedata': 'Twelve Data', 'alphavantage': 'Alpha Vantage'}


_YAHOO_SLOTS = threading.BoundedSemaphore(3)
_YAHOO_HOSTS = ('query1.finance.yahoo.com', 'query2.finance.yahoo.com')


def _http_json(url, params):
    """GET a JSON document with a size limit. Returns (status, data or None); never raises.
    Response bodies, keys and headers are never logged or returned on failure.

    Yahoo is asked politely: at most 3 requests at a time from this process, and a throttled (429) or dropped
    request is retried twice with a pause, on the other Yahoo host (live 2026-11-13: one Board run sent ~15
    requests at once from Render and several came back empty)."""
    host = next((h for h in _YAHOO_HOSTS if f'//{h}/' in url), None)
    if host is None:
        return _http_json_once(url, params)
    status, data = 0, None
    for attempt in range(3):
        target = url if attempt % 2 == 0 else url.replace(host, _YAHOO_HOSTS[1 - _YAHOO_HOSTS.index(host)], 1)
        with _YAHOO_SLOTS:
            status, data = _http_json_once(target, params)
        if status == 200 or status not in (0, 429, 500, 502, 503, 504):
            return status, data
        time.sleep(0.8 * (attempt + 1))
    return status, data


def _http_json_once(url, params):
    try:
        with httpx.Client(timeout=httpx.Timeout(12, connect=4), follow_redirects=False,
                          headers={'User-Agent': 'FinDoc/6.5 public-history'}) as client:
            with client.stream('GET', url, params=params) as response:
                if response.status_code != 200:
                    return response.status_code, None
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        return response.status_code, None
        data = json.loads(raw)
        return 200, data if isinstance(data, dict) else None
    except Exception:
        return 0, None


def _valid_points(pairs, days):
    """[(date, close)] -> sorted, de-duplicated points inside the window, or None when the series is
    too short, stale, or has a non-finite / non-positive price."""
    clean = {}
    for day, value in pairs:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            return None
        clean[day] = round(float(value), 2)
    if len(clean) < HIST_MIN_POINTS:
        return None
    today = _now().date()
    dates = sorted(clean)
    if (today - dates[-1]).days > HIST_MAX_AGE_DAYS:
        return None
    cutoff = today - timedelta(days=int(days))
    points = [{'date': d.isoformat(), 'close': clean[d]} for d in dates if d >= cutoff]
    return points if len(points) >= HIST_MIN_POINTS else None


def _yahoo_daily(ticker, span):
    return _yahoo_chart_series(ticker, span, 'INR')


def _yahoo_chart_series(ticker, span, currency):
    """Validate each host independently, including empty HTTP-200 chart responses."""
    for attempt, host in enumerate(_YAHOO_HOSTS):
        if attempt:
            time.sleep(0.2)
        status, data = _http_json(f'https://{host}/v8/finance/chart/{ticker}',
                                  {'range': span, 'interval': '1d'})
        try:
            if status != 200 or data['chart'].get('error'):
                continue
            rows = data['chart']['result']
            if len(rows) != 1:
                continue
            row = rows[0]
            meta = row['meta']
            if str(meta.get('symbol', '')).upper() != ticker.upper() or meta.get('currency') != currency:
                continue
            stamps, closes = row['timestamp'], row['indicators']['quote'][0]['close']
            if not isinstance(stamps, list) or len(stamps) != len(closes):
                continue
            pairs = [(datetime.fromtimestamp(s, IST).date(), c) for s, c in zip(stamps, closes)
                     if c is not None and isinstance(s, (int, float)) and not isinstance(s, bool) and math.isfinite(s)]
            if not _valid_points(pairs, 3660):
                continue
            return {'pairs': pairs, 'name': meta.get('longName') or meta.get('shortName'), 'ranges': _ranges(meta)}
        except (KeyError, IndexError, TypeError, ValueError, OverflowError, OSError):
            continue
    return None


def _ranges(meta):
    """Day and 52-week ranges from the same Yahoo chart meta, only when present, finite and ordered
    (low <= high, both > 0). Missing values mean no tile; nothing is estimated."""
    out = {}
    for key, low, high in (('day', 'regularMarketDayLow', 'regularMarketDayHigh'),
                           ('week52', 'fiftyTwoWeekLow', 'fiftyTwoWeekHigh')):
        lo, hi = meta.get(low), meta.get(high)
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 for v in (lo, hi)) and lo <= hi:
            out[key] = {'low': round(float(lo), 2), 'high': round(float(hi), 2)}
    return out


def _twelve_daily(symbol, span):
    from app.core.settings import settings
    if not settings.twelve_data_api_key:
        return None
    status, data = _http_json('https://api.twelvedata.com/time_series',
                              {'symbol': symbol, 'exchange': 'NSE', 'interval': '1day',
                               'outputsize': 520 if span == '2y' else 270, 'apikey': settings.twelve_data_api_key})
    try:
        meta = data['meta']
        if data.get('status') != 'ok' or str(meta.get('symbol', '')).upper() != symbol.upper() or meta.get('currency') != 'INR':
            return None
        pairs = [(datetime.strptime(v['datetime'][:10], '%Y-%m-%d').date(), float(v['close'])) for v in data['values']]
        return {'pairs': pairs, 'name': meta.get('name')}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None


def _alpha_daily(symbol, span):
    from app.core.settings import settings
    if not settings.alpha_vantage_api_key:
        return None
    ticker = symbol + '.BSE'
    status, data = _http_json('https://www.alphavantage.co/query',
                              {'function': 'TIME_SERIES_DAILY', 'symbol': ticker, 'outputsize': 'compact',
                               'apikey': settings.alpha_vantage_api_key})
    try:
        if str(data['Meta Data']['2. Symbol']).upper() != ticker.upper():
            return None
        series = data['Time Series (Daily)']
        pairs = [(datetime.strptime(d, '%Y-%m-%d').date(), float(v['4. close'])) for d, v in series.items()]
        return {'pairs': pairs, 'name': None}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None


def _hist_get(key):
    now = time.monotonic()
    with _HIST_LOCK:
        hit = _HIST_CACHE.get(key)
        if hit and now < hit[0]:
            return hit[1]
    from app.services import cache_service
    if cache_service.enabled():
        try:
            raw = cache_service.client().get('findoc:hist:' + key)
            if raw:
                value = json.loads(raw)
                with _HIST_LOCK:
                    _HIST_CACHE[key] = (now + (HIST_OK_TTL if value else HIST_FAIL_TTL), value)
                return value
        except Exception:
            pass   # Redis is an optimisation; the provider is the source of truth
    return None


def _hist_put(key, value):
    ttl = HIST_OK_TTL if value else HIST_FAIL_TTL
    with _HIST_LOCK:
        if len(_HIST_CACHE) >= 256:
            _HIST_CACHE.pop(next(iter(_HIST_CACHE)))
        _HIST_CACHE[key] = (time.monotonic() + ttl, value)
    from app.services import cache_service
    if cache_service.enabled():
        try:
            cache_service.client().set('findoc:hist:' + key, json.dumps(value), ex=ttl)
        except Exception:
            pass


QUOTE_TTL = 60
_QUOTE_CACHE = {}


def live_quote(symbol):
    """Latest NSE price (BSE if NSE fails) through the same public transport as the answer charts.

    Live 2026-11-13: the gateway's quote call failed on Render while the chart's history call worked, so the
    text showed a BSE reference (₹1,147.90) and the chart an NSE close (₹1,151.20). One source now feeds the
    tile, the text and the chart's last point. Cached 60 s; never invented."""
    raw = re.sub(r'\.(BSE|NSE|NS|BO)$', '', str(symbol or '').strip().upper())
    if not _PLAIN_TICKER.match(raw):
        return {'symbol': raw, 'available': False, 'reason': 'Not a recognised NSE/BSE ticker.'}
    try:
        canon = canonical_symbol(raw)
        company = UNIVERSE[canon]
    except (ValueError, KeyError):
        canon, company = raw, None
    cached = _QUOTE_CACHE.get(canon)
    if cached and time.monotonic() - cached[0] < QUOTE_TTL:
        return dict(cached[1])
    public = str((company or {}).get('public_symbol') or '')
    bo = public if public.upper().endswith('.BO') else canon + '.BO'
    for ticker, venue in ((canon + '.NS', 'NSE'), (bo, 'BSE')):
        status, data = _http_json(API_URL + '/' + ticker, {'range': '5d', 'interval': '1d'})
        try:
            meta = data['chart']['result'][0]['meta']
            price, stamp = float(meta['regularMarketPrice']), meta.get('regularMarketTime')
            if str(meta.get('symbol', '')).upper() != ticker.upper() or meta.get('currency') != 'INR' \
                    or not math.isfinite(price) or price <= 0:
                continue
            observed = (datetime.fromtimestamp(float(stamp), IST)
                        if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) else None)
            if observed is None or (_now() - observed).total_seconds() > 5 * 86400:
                continue
            # Previous close = the last daily close before the quote's own day. Yahoo's chartPreviousClose is the
            # close before the 5-day window, not yesterday's (it reported "down 2.66%" on a flat day).
            prev = None
            try:
                row = data['chart']['result'][0]
                day = observed.date()
                closes = [(datetime.fromtimestamp(s, IST).date(), c) for s, c in
                          zip(row['timestamp'], row['indicators']['quote'][0]['close']) if c is not None]
                earlier = [c for d, c in closes if d < day]
                prev = round(float(earlier[-1]), 2) if earlier and math.isfinite(float(earlier[-1])) else None
            except (KeyError, IndexError, TypeError, ValueError, OverflowError):
                prev = None
            out = {'symbol': canon, 'entity': (company or {}).get('name') or meta.get('longName') or meta.get('shortName') or canon,
                   'exchange': venue, 'provider_symbol': ticker, 'currency': 'INR', 'price': round(price, 2),
                   'previous_close': prev, 'as_of': observed.isoformat(timespec='minutes'),
                   'source': 'Yahoo Finance (' + venue + ')', 'url': 'https://finance.yahoo.com/quote/' + ticker + '/',
                   'available': True}
            _QUOTE_CACHE[canon] = (time.monotonic(), out)
            return dict(out)
        except (KeyError, IndexError, TypeError, ValueError, OverflowError):
            continue
    return {'symbol': canon, 'available': False, 'reason': 'No public NSE or BSE price could be verified right now.'}


def _cached_source(kind, ticker, span, fetch):
    """One provider's validated raw pairs (as ISO dates) from cache, else fetched and cached.
    Failures are cached for 10 minutes so a broken source is not hammered."""
    key = f'{kind}:v2:{ticker}:{span}'   # v2: entries also carry day / 52-week ranges
    cached = _hist_get(key)
    if cached is not None:
        return cached or None
    got = fetch()
    value = {'pairs': [[d.isoformat(), c] for d, c in got['pairs']], 'name': got.get('name'),
             'ranges': got.get('ranges') or {}} if got else {}
    _hist_put(key, value)
    return value or None


def daily_closes(symbol, days=366):
    """Price history for answer charts, best source first (see the block comment above), then the
    configured weekly provider chain for catalog companies. Returns available=False with a reason
    when nothing validates; prices are never invented. `source` and `interval` are the ones used."""
    raw = str(symbol or '').strip().upper()
    raw = re.sub(r'\.(BSE|NSE|NS|BO)$', '', raw)
    try:
        canon = canonical_symbol(raw)
        company = UNIVERSE[canon]
    except (ValueError, KeyError):
        canon, company = raw, None
    if company is None and not _PLAIN_TICKER.match(raw):
        return {'symbol': raw, 'available': False, 'reason': 'Not a recognised NSE/BSE ticker.'}
    base_symbol = canon if _PLAIN_TICKER.match(canon) else raw
    name, exchange = (company['name'], company['exchange']) if company else (raw, None)
    span = '2y' if int(days) > 366 else '1y'
    public = str((company or {}).get('public_symbol') or '')
    bo = public if public.upper().endswith('.BO') else base_symbol + '.BO'   # catalog may list the .NS ticker
    attempts = [('yahoo', base_symbol + '.NS', 'NSE', lambda t=base_symbol + '.NS': _yahoo_daily(t, span)),
                ('yahoo', bo, 'BSE', lambda t=bo: _yahoo_daily(t, span)),
                ('twelvedata', base_symbol, 'NSE', lambda: _twelve_daily(base_symbol, span)),
                ('alphavantage', base_symbol + '.BSE', 'BSE', lambda: _alpha_daily(base_symbol, span))]
    for kind, ticker, venue, fetch in attempts:
        got = _cached_source(kind, ticker, span, fetch)
        if not got:
            continue
        points = _valid_points([(datetime.strptime(d, '%Y-%m-%d').date(), c) for d, c in got['pairs']], days)
        if not points:
            continue
        url = ('https://finance.yahoo.com/quote/' + ticker + '/history/') if kind == 'yahoo' else ''
        return {'symbol': canon, 'entity': name if company else (got.get('name') or name), 'currency': 'INR',
                'exchange': venue, 'interval': 'daily', 'source': SOURCE_NAMES[kind],
                'provider_symbol': ticker, 'url': url, 'available': True, 'series': points,
                'as_of': points[-1]['date'], 'fetched_at': _now().isoformat(),
                'ranges': got.get('ranges') or {},
                'limitations': ['Unadjusted daily closes; not a live executable quote.']}
    if company is not None:
        try:
            from app.investment.market_data import weekly_history
            weekly = weekly_history(canon, 2, source='auto')
        except Exception:
            weekly = {'available': False}
        if weekly.get('available') and weekly.get('series'):
            cutoff = (_now().date() - timedelta(days=int(days))).isoformat()
            series = [{'date': r['date'], 'close': round(float(r['adjusted_close']), 2)}
                      for r in weekly['series'] if r.get('date', '') >= cutoff]
            if len(series) >= 2:
                return {'symbol': canon, 'entity': name, 'currency': 'INR', 'exchange': exchange, 'interval': 'weekly',
                        'source': weekly.get('source', 'Market data provider'), 'available': True, 'series': series,
                        'as_of': series[-1]['date'], 'fetched_at': weekly.get('fetched_at'),
                        'limitations': weekly.get('limitations', [])}
    return {'symbol': canon, 'entity': name, 'available': False,
            'reason': 'Price history is unavailable right now from the public source and the configured providers.'}
