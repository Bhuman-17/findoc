"""Free official SEC XBRL companyfacts for US-reporting issuers.

Reports structured facts, not downloaded PDFs. No ticker guesses, arbitrary URLs,
market quotes, or dividends. The operator must set SEC_USER_AGENT per SEC policy.
"""
from copy import deepcopy
from datetime import datetime, timezone
import math
import re
import threading
import time
import httpx
from app.core.settings import settings

_INDEX_URL = 'https://www.sec.gov/files/company_tickers.json'
_FACTS_URL = 'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json'
_METRICS = {
    'Revenue': ('RevenueFromContractWithCustomerExcludingAssessedTax', 'Revenues', 'SalesRevenueNet'),
    'Net Income': ('NetIncomeLoss',),
    'Assets': ('Assets',),
    'Liabilities': ('Liabilities',),
    'Operating Cash Flow': ('NetCashProvidedByUsedInOperatingActivities',),
}
_LOCK = threading.RLock()
_CACHE = {}


def _read(url, max_bytes):
    if not settings.sec_user_agent or '@' not in settings.sec_user_agent:
        raise ValueError('SEC_USER_AGENT requires an application name and contact email')
    from .transport import read_json
    return read_json(url,headers={'User-Agent':settings.sec_user_agent,'Accept':'application/json'},max_bytes=max_bytes)



def _cached(key, loader, seconds):
    with _LOCK:
        item = _CACHE.get(key)
        if item and time.monotonic()-item[0] < seconds:
            return deepcopy(item[1])
        result = loader()
        if len(_CACHE) > 30:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (time.monotonic(), deepcopy(result))
        return result


def _lookup_cik(ticker):
    index = _cached('index', lambda: _read(_INDEX_URL, 3*1024*1024), 86400)
    matches = [v for v in index.values() if isinstance(v, dict) and
               str(v.get('ticker', '')).upper() == ticker]
    if len(matches) != 1 or not isinstance(matches[0].get('cik_str'), int):
        return None
    return int(matches[0]['cik_str'])


def _annual_facts(data, ticker, cik):
    facts = data.get('facts', {}).get('us-gaap', {})
    if not isinstance(facts, dict) or int(data.get('cik', -1)) != cik:
        return []
    results = []
    for target, fields in _METRICS.items():
        raw = next((facts.get(k) for k in fields if isinstance(facts.get(k), dict)), None)
        units = raw.get('units', {}).get('USD', []) if raw else []
        by_year = {}
        for row in units:
            try:
                if row.get('form') not in ('10-K', '10-K/A') or row.get('fp') != 'FY':
                    continue
                year = int(row['fy'])
                period_end = datetime.strptime(row['end'], '%Y-%m-%d').date()
                filing_date = datetime.strptime(row['filed'], '%Y-%m-%d').date()
                # Annual flow metrics must span nearly one year; balance-sheet
                # amounts are points in time and therefore have no start date.
                if target not in ('Assets', 'Liabilities'):
                    start = datetime.strptime(row['start'], '%Y-%m-%d').date()
                    if not 300 <= (period_end-start).days <= 380:
                        continue
                amount = float(row['val'])
                if not math.isfinite(amount) or filing_date > datetime.now(timezone.utc).date():
                    continue
                key = period_end.isoformat()
                if key not in by_year or filing_date > by_year[key]['filed']:
                    by_year[key] = {'value': amount, 'filed': filing_date,
                                    'end': period_end.isoformat(), 'fy':year, 'accn':row.get('accn','')}
            except (TypeError, ValueError, KeyError, AttributeError):
                continue
        for period, obs in sorted(by_year.items(), reverse=True)[:5]:
            results.append({'entity': data.get('entityName', ticker), 'symbol': ticker,
                            'metricId': target, 'value': obs['value'], 'unit': 'USD',
                            'period': 'Annual period ending '+period, 'period_end': period,
                            'scope': 'SEC XBRL us-gaap', 'status':'issuer_filed',
                            'evidence': [{'source':'SEC EDGAR XBRL companyfacts',
                                          'source_type':'official_sec_xbrl',
                                          'url':_FACTS_URL.format(cik=cik), 'as_of': period,
                                          'filed_at': obs['filed'].isoformat(),
                                          'accession':obs['accn']} ]})
    return results


def company_statements(ticker):
    ticker = str(ticker).upper().strip()
    if not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,11}',ticker):
        raise ValueError('Ticker must be a single US symbol')
    if not settings.sec_user_agent:
        return {'available': False, 'symbol': ticker, 'records': [],
                'reason': 'SEC_USER_AGENT not configured (include an email address).'}
    try:
        cik = _lookup_cik(ticker)
        if cik is None:
            return {'available':False,'symbol':ticker,'records':[],
                    'reason':'No unique issuer with this exact ticker in the SEC index.'}
        raw = _cached(('companyfacts',cik),
                      lambda: _read(_FACTS_URL.format(cik=cik), 24*1024*1024), 21600)
        records = _annual_facts(raw,ticker,cik)
        return {'available':bool(records),'symbol':ticker, 'records':records,
                'reason':'' if records else 'No supported annual 10-K facts found for this exact issuer.',
                'limitations':['SEC companyfacts covers US-reporting filers; it is not a universal global annual-report PDF downloader.',
                               'Revenue labels, restatements and reporting scopes require careful issuer-level review.',
                               'SEC figures are historical statements, not current trading prices or forecasts.']}
    except Exception as exc:
        return {'available': False, 'symbol': ticker, 'records': [],
                'error_type': type(exc).__name__,
                'reason': 'Official SEC filings unavailable or access was denied; no financial figures were substituted.'}
