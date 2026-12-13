"""Step 3: any-company resolution, mutual fund NAV/returns, shared web-search cache.

Offline only: fake providers, fake AMFI file, fake NAV history, fake Redis.
"""
import asyncio
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest

from app.core.settings import settings
from app.data import securities, mutual_funds, open_web


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(securities, '_LOCAL', {})
    monkeypatch.setattr(mutual_funds, '_SCHEMES', None)
    monkeypatch.setattr(open_web, '_CACHE', {})


class FakeRedis:
    def __init__(self, admit=True):
        self.store, self.puts, self.allow = {}, [], admit

    def get(self, kind, identity, owner=None):
        return self.store.get((kind, repr(sorted(identity.items()))))

    def put(self, kind, identity, value, ttl, owner=None):
        self.store[(kind, repr(sorted(identity.items())))] = value
        self.puts.append((kind, ttl))
        return True

    def admit(self, bucket, limit, seconds):
        return self.allow


@pytest.fixture
def redis(monkeypatch):
    from app.services import cache_service
    fake = FakeRedis()
    for name in ('get', 'put', 'admit'):
        monkeypatch.setattr(cache_service, name, getattr(fake, name))
    return fake


# --- any company -> exchange listing ------------------------------------------------

ROWS = [
    {'symbol': 'ETERNAL', 'name': 'Eternal Ltd (formerly Zomato)', 'exchange': 'NSE', 'country': 'India', 'type': 'Common Stock', 'currency': 'INR', 'quote_symbol': 'ETERNAL.BSE', 'source': 'fixture'},
    {'symbol': 'ZMT', 'name': 'Zomato Holdings ADR', 'exchange': 'NYSE', 'country': 'United States', 'type': 'Common Stock', 'currency': 'USD', 'quote_symbol': 'ZMT', 'source': 'fixture'},
]


def test_curated_companies_resolve_without_a_provider_call(redis):
    found = securities.resolve('share price of HDFC Bank', search=lambda name: pytest.fail('no provider call'))
    assert found and found[0]['symbol'] == 'HDFCBANK' and found[0]['source'] == 'FinDoc verified universe'


def test_any_company_resolves_and_prefers_indian_listings(redis):
    calls = []
    search = lambda name: calls.append(name) or list(reversed(ROWS))
    found = securities.resolve('share price of Zomato', search=search)
    # Phase 1: noise words are stripped and the renamed brand maps to its listed name.
    assert calls == ['Eternal'], 'noise words stripped; Zomato searched as Eternal'
    assert found[0]['exchange'] == 'NSE' and found[0]['quote_symbol'] == 'ETERNAL.BSE'
    again = securities.resolve('Zomato stock price today', search=lambda name: pytest.fail('cached'))
    assert again[0]['symbol'] == 'ETERNAL' and redis.puts == [('symbol-search', 7 * 86400)]


def test_quote_query_rewrites_names_but_never_explicit_tickers(redis):
    query, listing = securities.quote_query('share price of Zomato', search=lambda name: ROWS)
    assert query == 'share price of $ETERNAL.BSE' and listing['name'].startswith('Eternal')
    assert securities.quote_query('share price of $AAPL', search=lambda n: pytest.fail('explicit'))[0] == 'share price of $AAPL'
    assert securities.quote_query('share price of Nonexistent Widgets', search=lambda n: []) == ('share price of Nonexistent Widgets', None)


def test_symbol_search_respects_the_shared_budget(redis):
    redis.allow = False
    assert securities.resolve('Zomato', search=lambda n: pytest.fail('over budget')) == []


def test_provider_errors_fail_closed_to_no_match(redis):
    def broken(name):
        raise RuntimeError('provider down')
    assert securities.resolve('Zomato', search=broken) == []


def test_twelve_data_rows_are_normalised(monkeypatch):
    from app.data import transport
    monkeypatch.setattr(transport, 'read_json', lambda url, **k: {'data': [
        {'symbol': 'TATAMOTORS', 'instrument_name': 'Tata Motors Ltd', 'exchange': 'NSE', 'country': 'India', 'instrument_type': 'Common Stock', 'currency': 'INR'},
        {'symbol': 'NIFTYBEES', 'instrument_name': 'Nippon India ETF Nifty 50 BeES', 'exchange': 'NSE', 'country': 'India', 'instrument_type': 'ETF', 'currency': 'INR'},
        {'bad': 'row'}]})
    rows = securities._twelve('Tata Motors')
    assert [r['quote_symbol'] for r in rows] == ['TATAMOTORS.BSE', 'NIFTYBEES.BSE'] and rows[1]['type'] == 'ETF'


def test_alpha_vantage_rows_are_normalised(monkeypatch):
    from app.data import transport
    monkeypatch.setattr(settings, 'alpha_vantage_api_key', 'fixture')
    monkeypatch.setattr(transport, 'read_json', lambda url, **k: {'bestMatches': [
        {'1. symbol': 'TATAMOTORS.BSE', '2. name': 'Tata Motors Limited', '3. type': 'Equity', '4. region': 'India/Bombay', '8. currency': 'INR'},
        {'1. symbol': 'TTM', '2. name': 'Tata Motors ADR', '3. type': 'Equity', '4. region': 'United States', '8. currency': 'USD'}]})
    rows = securities._alpha('Tata Motors')
    assert rows[0]['quote_symbol'] == 'TATAMOTORS.BSE' and rows[0]['country'] == 'India' and rows[1]['quote_symbol'] == 'TTM'


def test_fx_and_gold_requests_are_not_quote_requests():
    from app.services.mcp_service import financial_mcp
    assert financial_mcp._tool_kind('USD to INR') == 'fx'
    assert financial_mcp._tool_kind('gold price today') == 'gold'
    assert financial_mcp._tool_kind('share price of Zomato') == 'market'


# --- mutual funds ---------------------------------------------------------------------

NAVALL = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Flexi Cap Fund)

PPFAS Mutual Fund

122639;INF879O01027;-;Parag Parikh Flexi Cap Fund - Direct Plan - Growth;92.1234;06-Nov-2026
122640;INF879O01019;-;Parag Parikh Flexi Cap Fund - Regular Plan - Growth;85.4321;06-Nov-2026
122641;INF879O01035;INF879O01043;Parag Parikh Flexi Cap Fund - Direct Plan - IDCW;30.0000;06-Nov-2026
HDFC Mutual Fund
118989;INF179K01XQ0;-;HDFC Mid-Cap Opportunities Fund - Direct Plan - Growth;210.5000;06-Nov-2026
bad;row;that;is;not;valid
"""


def test_amfi_file_is_parsed_with_fund_house():
    rows = mutual_funds.parse_navall(NAVALL)
    assert len(rows) == 4 and rows[0] == {'code': '122639', 'name': 'Parag Parikh Flexi Cap Fund - Direct Plan - Growth',
                                          'nav': 92.1234, 'nav_date': '2026-11-06', 'fund_house': 'PPFAS Mutual Fund'}
    assert rows[3]['fund_house'] == 'HDFC Mutual Fund'


@pytest.mark.parametrize('query,code', [
    ('Parag Parikh Flexi Cap returns', '122639'),              # default Direct + Growth
    ('Parag Parikh Flexi Cap regular plan NAV', '122640'),
    ('Parag Parikh Flexi Cap IDCW', '122641'),
    ('HDFC mid-cap opportunities fund', '118989'),
])
def test_scheme_search_picks_the_right_plan(query, code):
    assert mutual_funds.search(query, mutual_funds.parse_navall(NAVALL))[0]['code'] == code


def test_scheme_search_requires_every_distinctive_word():
    rows = mutual_funds.parse_navall(NAVALL)
    assert mutual_funds.search('Parag Parikh small cap', rows) == []
    assert mutual_funds.search('mutual fund returns', rows) == []


def _history(end=date(2026, 11, 6), start_nav=50.0, end_nav=92.1234, years=6):
    days = [end - timedelta(days=i) for i in range(0, years * 366, 1)]
    # linear NAV path is irrelevant: returns use only the two endpoints
    span = (end - days[-1]).days
    return [(d, start_nav + (end_nav - start_nav) * (1 - (end - d).days / span)) for d in days]


def test_point_to_point_returns_are_exact():
    hist = [(date(2021, 11, 5), 40.0), (date(2023, 11, 6), 60.0), (date(2025, 11, 6), 80.0), (date(2026, 11, 6), 100.0)]
    out = mutual_funds.point_to_point(hist)
    assert out['1y']['value_pct'] == 25.0 and out['1y']['method'] == 'absolute'
    assert out['3y']['value_pct'] == round(((100 / 60) ** (1 / 3) - 1) * 100, 2) and out['3y']['method'] == 'CAGR'
    assert out['5y']['start_date'] == '2021-11-05', 'nearest NAV on or before the anniversary'


def test_returns_need_a_nav_within_seven_days_of_the_anniversary():
    hist = [(date(2025, 10, 20), 80.0), (date(2026, 11, 6), 100.0)]
    assert mutual_funds.point_to_point(hist) == {}


def test_leap_day_anniversary():
    hist = [(date(2027, 2, 28), 90.0), (date(2028, 2, 29), 100.0)]
    assert mutual_funds.point_to_point(hist)['1y']['start_date'] == '2027-02-28'


def test_fund_data_end_to_end(redis):
    hist = [(date(2025, 11, 6), 80.0), (date(2026, 11, 6), 92.1234)]
    out = mutual_funds.fund_data('Parag Parikh Flexi Cap returns', scheme_rows=mutual_funds.parse_navall(NAVALL),
                                 history=lambda code: (hist, {'category': 'Equity Scheme - Flexi Cap Fund'}))
    assert out['available'] and out['scheme']['code'] == '122639' and out['scheme']['category'].endswith('Flexi Cap Fund')
    assert out['returns']['1y']['value_pct'] == round((92.1234 / 80 - 1) * 100, 2)
    assert any('past performance' in l for l in out['limitations']) and out['sources'][0]['url'].startswith('https://www.amfiindia.com')
    assert {a['code'] for a in out['alternatives']} == {'122640', '122641'}


def test_fund_data_when_amfi_is_down(monkeypatch, redis):
    def down(url):
        raise RuntimeError('unreachable')
    monkeypatch.setattr(mutual_funds, '_fetch_text', down)
    assert mutual_funds.fund_data('Parag Parikh')['available'] is False


def test_amfi_mirror_is_tried_when_primary_fails():
    seen = []

    def fetch(url):
        seen.append(url)
        if 'portal' not in url:
            raise RuntimeError('primary down')
        return NAVALL + '\n'.join(f'{900000+i};x;-;Filler Fund {i} - Direct Plan - Growth;10;06-Nov-2026' for i in range(120))
    assert len(mutual_funds.schemes(fetch=fetch)) > 100 and seen == list(mutual_funds.AMFI_URLS)


# --- agent: fund and resolved-quote sources -------------------------------------------

def test_agent_labels_fund_sources_and_keeps_formulas():
    from app.services import chat_agent
    from app.services.chat_agent import AgentContext, AgentPlan, PlanCall
    fund = mutual_funds.fund_data('Parag Parikh Flexi Cap', scheme_rows=mutual_funds.parse_navall(NAVALL),
                                  history=lambda code: ([(date(2025, 11, 6), 80.0), (date(2026, 11, 6), 92.1234)], {}))

    async def market(q):
        return {'available': True, 'source': 'Alpha Vantage', 'answer': 'ETERNAL.BSE 310', 'evidence': [{'metric': 'ETERNAL.BSE price', 'display_value': '310'}],
                'resolved_listing': {'name': 'Eternal Ltd', 'quote_symbol': 'ETERNAL.BSE', 'exchange': 'NSE'}}
    ctx = AgentContext(has_documents=False, document_labels=[], document_evidence=lambda q: ([], []), document_metrics=lambda q: [],
                       market_data=market, company_research=lambda q, s: {}, web_search=lambda q, r: {'available': False},
                       fund_data=lambda q: fund)
    plan = AgentPlan(calls=[PlanCall(tool='fund_data', query='Parag Parikh'), PlanCall(tool='market_data', query='share price of Zomato')])
    result = asyncio.run(chat_agent.execute(plan, ctx))
    assert [s['citation_id'] for s in result.sources] == ['F1', 'M1']
    assert 'Eternal Ltd (ETERNAL.BSE, NSE)' in result.sources[1]['title']
    returns = [e for e in result.evidence if e.get('formula')]
    assert returns and returns[0]['formula'] == 'end_nav / start_nav - 1'
    assert chat_agent.check_labels('NAV was 92.12 [F1]; Eternal trades at 310 [M1].', result)['verified']
    assert any('past performance' in n for n in result.notes)


# --- shared web-search cache and budget ----------------------------------------------

def _fixtures():
    discover = lambda provider, plan: {'provider_accepted': True, 'results': [{'url': 'https://www.reuters.com/a', 'title': 'A'}]}
    fetch = lambda url: {'url': url, 'publisher': 'www.reuters.com', 'excerpt': 'q' * 200}
    return discover, fetch


def test_web_results_are_shared_through_redis(monkeypatch, redis):
    monkeypatch.setattr(settings, 'tavily_api_key', 'fixture')
    discover, fetch = _fixtures()
    first = open_web.web_search('Infosys guidance', recency='week', discover=discover, fetch=fetch)
    assert first['available'] and redis.puts == [('open-web', 900)]
    monkeypatch.setattr(open_web, '_CACHE', {})                     # another API process
    second = open_web.web_search('Infosys guidance', recency='week', discover=lambda p, q: pytest.fail('shared hit'), fetch=fetch)
    assert second['cache_layer'] == 'redis' and second['sources'] == first['sources']


def test_annual_topics_cache_longer(monkeypatch, redis):
    monkeypatch.setattr(settings, 'tavily_api_key', 'fixture')
    discover, fetch = _fixtures()
    open_web.web_search('Infosys annual report 2025', recency='year', discover=discover, fetch=fetch)
    assert redis.puts == [('open-web', 6 * 3600)]


def test_shared_budget_stops_provider_calls(monkeypatch, redis):
    monkeypatch.setattr(settings, 'tavily_api_key', 'fixture')
    redis.allow = False
    out = open_web.web_search('anything new', discover=lambda p, q: pytest.fail('over budget'), fetch=lambda u: {})
    assert out['available'] is False and 'budget' in out['reason']


def test_provider_quota_is_configurable(monkeypatch):
    from app.data import research_providers as providers
    monkeypatch.setattr(settings, 'tavily_api_key', 'fixture')
    monkeypatch.setattr(settings, 'provider_requests_per_minute', 2)
    monkeypatch.setattr(providers, '_REQUESTS', {'Tavily': [providers.time.perf_counter()] * 2})
    out = providers.discover('Tavily', {'query': 'q', 'time_range': 'week', 'include_domains': [], 'topic': 'news', 'search_depth': 'basic', 'max_results': 5})
    assert out['attempted'] is False and 'quota' in out['reason']


# Live AMFI NAVAll.txt (Nov 2026) splits the name into Scheme Name;Plan;Option: 8 fields.
NAVALL_8_FIELDS = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Flexi Cap Fund)

PPFAS Mutual Fund

122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct Plan;Growth;93.9483;06-Nov-2026
122640;INF879O01019;-;Parag Parikh Flexi Cap Fund;Regular Plan;Growth;85.5091;06-Nov-2026
"""


def test_parse_navall_reads_current_eight_field_amfi_layout():
    from app.data import mutual_funds
    rows = mutual_funds.parse_navall(NAVALL_8_FIELDS)
    assert [(r['code'], r['name'], r['nav'], r['nav_date']) for r in rows] == [
        ('122639', 'Parag Parikh Flexi Cap Fund - Direct Plan - Growth', 93.9483, '2026-11-06'),
        ('122640', 'Parag Parikh Flexi Cap Fund - Regular Plan - Growth', 85.5091, '2026-11-06')]
    assert rows[0]['fund_house'] == 'PPFAS Mutual Fund'
    assert mutual_funds.search('Parag Parikh Flexi Cap Direct Growth', rows)[0]['code'] == '122639'
