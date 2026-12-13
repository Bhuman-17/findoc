"""B-41 (offline): the same news article returned by two searches (or twice by one) is listed once."""
from app.services.chat_agent import PlanCall, collect


def _search(*sources):
    return ('web_search', {'available': True, 'sources': list(sources)})


def test_duplicate_articles_are_listed_once():
    a = {'url': 'https://www.livemint.com/market/gold-hits-record-11.html?utm=x', 'title': 'Gold hits a record high as dollar weakens', 'publisher': 'Mint'}
    a_amp = {'url': 'https://livemint.com/market/gold-hits-record-11.html/amp', 'title': 'Gold hits a record high as dollar weakens - Mint', 'publisher': 'Mint'}
    same_title = {'url': 'https://other.example/gold', 'title': 'Gold hits a record high as dollar weakens', 'publisher': 'Other'}
    b = {'url': 'https://www.reuters.com/markets/gold-etf-inflows', 'title': 'Gold ETF inflows rise in India', 'publisher': 'Reuters'}
    calls = [PlanCall(tool='web_search', query='gold news'), PlanCall(tool='web_search', query='gold price news')]
    out = collect(calls, [_search(a, a_amp, b), _search(same_title, b)])
    urls = [s['source_ref'] for s in out.sources]
    assert len(urls) == 2 and [s['citation_id'] for s in out.sources] == ['W1', 'W2']
    assert len(out.web) == 2


def test_distinct_articles_are_all_kept():
    rows = [{'url': f'https://site{i}.example/a', 'title': f'Gold story number {i} about prices'} for i in range(5)]
    out = collect([PlanCall(tool='web_search', query='gold')], [_search(*rows)])
    assert len(out.sources) == 5
