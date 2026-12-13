"""Optional, US-only SimFin annual financial-statement adapter.

This intentionally does NOT feed the NSE Board: cross-country issuer substitution
would be a financial integrity error. It does not write vendor data to PostgreSQL;
retention/redistribution require the appropriate SimFin license. Only use in
allowed internal educational environments until licensed for production.
"""
from datetime import datetime, timezone
import math
from pathlib import Path
import re
import threading
from app.core.settings import settings, PROJECT_ROOT

_LOCK = threading.RLock()
_DATA_DIR = PROJECT_ROOT / '.findoc' / 'simfin'
_FIELDS = {
    'income': {'Revenue': 'Revenue', 'Operating Income (Loss)': 'Operating Income',
               'Net Income': 'Net Income', 'Gross Profit': 'Gross Profit'},
    'balance': {'Total Assets': 'Total Assets', 'Total Liabilities': 'Total Liabilities',
                'Total Equity': 'Total Equity'},
    'cashflow': {'Net Cash from Operating Activities': 'Operating Cash Flow',
                 'Capital Expenditures': 'Capital Expenditures'},
}


def provider_status():
    return {'provider': 'SimFin', 'configured': bool(settings.simfin_api_key),
            'enabled': bool(settings.simfin_enabled),
            'bulk_downloads_allowed': bool(settings.simfin_bulk_downloads_allowed), 'coverage': 'US annual statements; not Indian market prices',
            'reachable': 'not_checked', 'license': 'verify internal storage and external redistribution rights'}


def _normalize_frame(frame, ticker, section):
    """Pure transform: no fetch and no guessed values or currencies."""
    import pandas as pd
    if frame is None or frame.empty:
        return []
    # SimFin typically returns a MultiIndex (Ticker, Report Date).
    working = frame.reset_index()
    if 'Ticker' not in working.columns or 'Report Date' not in working.columns or 'Currency' not in working.columns:
        raise ValueError('SimFin ticker/date columns missing')
    working = working.loc[working['Ticker'].astype(str).str.upper() == ticker].copy()
    if working.empty:
        return []
    if not working['Currency'].astype(str).str.upper().eq('USD').all():
        raise ValueError('SimFin reporting currency is not verified USD')
    working['Report Date'] = pd.to_datetime(working['Report Date'], errors='coerce')
    working = working.dropna(subset=['Report Date'])
    working = working.loc[working['Report Date'].dt.date <= datetime.now(timezone.utc).date()].sort_values('Report Date').tail(5)
    records = []
    for _, row in working.iterrows():
        report_date = row['Report Date'].date().isoformat()
        publication = row.get('Publish Date')
        published = publication.date().isoformat() if isinstance(publication, (pd.Timestamp, datetime)) and pd.notna(publication) else None
        for source_field, metric in _FIELDS[section].items():
            if source_field not in working.columns or pd.isna(row[source_field]):
                continue
            try:
                amount = float(row[source_field])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(amount):
                continue
            # SimFin US datasets are conventionally denominated in USD, with
            # dataset and reporting-currency verification required before combining.
            records.append({
                'entity': ticker, 'symbol': ticker, 'metricId': metric,
                'value': amount, 'unit': 'USD (SimFin US dataset)',
                'period': report_date, 'period_end': report_date,
                'scope': 'vendor-normalized; verify reporting scope', 'status': 'third_party_normalized',
                'evidence': [{'source': 'SimFin '+section+' annual dataset',
                              'source_type': 'third_party_aggregation',
                              'url': 'https://www.simfin.com/en/fundamental-data-download/',
                              'as_of': report_date, 'published_at': published,
                              'dataset_metric': source_field}],
            })
    return records


def company_statements(ticker: str):
    """Only explicit US tickers; licensed data is not persisted to shared DB."""
    ticker = str(ticker).upper().strip()
    if not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,11}', ticker):
        raise ValueError('Provide one US-listed ticker symbol (not a company name or URL)')
    if not settings.simfin_enabled:
        return {'available': False, 'symbol': ticker, 'records': [],
                'reason': 'SimFin is disabled; enable it only for permitted internal research or licensed use.'}
    if not settings.simfin_bulk_downloads_allowed:
        return {'available': False, 'symbol': ticker, 'records': [], 'error_code': 'license_confirmation_required',
                'reason': 'SimFin bulk download/cache permissions have not been confirmed; downloads are blocked.'}
    if not settings.simfin_api_key:
        return {'available': False, 'symbol': ticker, 'records': [],
                'reason': 'SIMFIN_API_KEY is not configured.'}
    try:
        import simfin as sf
    except ImportError:
        return {'available': False, 'symbol': ticker, 'records': [],
                'reason': 'Optional SimFin package is not installed. Install the backend simfin extra.'}
    try:
        with _LOCK:
            sf.set_api_key(settings.simfin_api_key)
            _DATA_DIR.mkdir(parents=True, exist_ok=True)
            sf.set_data_dir(str(_DATA_DIR))
            frames = {'income': sf.load_income(variant='annual', market='us'),
                      'balance': sf.load_balance(variant='annual', market='us'),
                      'cashflow': sf.load_cashflow(variant='annual', market='us')}
        records = [record for section, frame in frames.items()
                   for record in _normalize_frame(frame, ticker, section)]
    except Exception as exc:
        return {'available': False, 'symbol': ticker, 'records': [],
                'error_type': type(exc).__name__,
                'reason': 'SimFin statements unavailable or not authorized by the account plan.'}
    return {'available': bool(records), 'symbol': ticker, 'records': records,
            'fetched_at': datetime.now(timezone.utc).isoformat(),
            'reason': '' if records else 'No US annual statements for this exact ticker in the accessible dataset.',
            'limitations': ['Third-party US annual dataset, not an issuer-certified annual-report PDF.',
                            'Free data may be delayed or have limited history and company coverage.',
                            'Verify source reports and currency before using for investment valuation.',
                            'No SimFin raw dataset redistribution without appropriate permission.']}
