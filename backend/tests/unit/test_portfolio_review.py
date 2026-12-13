"""Release 9: Portfolio Review (offline; storage is exercised through pure functions and fakes)."""
import io
from decimal import Decimal

import pytest

from app.chat.router import decide_from_calls
from app.services import chat_agent
from app.services import portfolio_review as pr
from app.services.chat_agent import PlanCall

GGF = {'portfolio_id': 1, 'name': 'Global Growth Fund', 'manager': 'Arjun Mehta', 'risk_category': 'High',
       'total_value': Decimal(250000000), 'benchmark': 'MSCI World'}
GGF_HOLDINGS = [{'asset_name': 'Apple Inc', 'asset_type': 'Equity', 'sector': 'Technology', 'allocation_percentage': Decimal('8.5'), 'market_value': Decimal(21250000)},
                {'asset_name': 'Microsoft Corp', 'asset_type': 'Equity', 'sector': 'Technology', 'allocation_percentage': Decimal('7.2'), 'market_value': Decimal(18000000)}]
RISKS = [{'asset_name': 'Apple Inc', 'risk_type': 'Market Risk', 'risk_score': 45, 'escalation_flag': False, 'assessment_date': '2025-01-10'},
         {'asset_name': 'Emerging Market ETF', 'risk_type': 'Market Risk', 'risk_score': 78, 'escalation_flag': True, 'assessment_date': '2025-01-15'}]


def call(name, **args):
    return {'name': name, 'args': args}


def test_sample_portfolio_breaches_the_single_company_limit():
    r = pr.evaluate(GGF, GGF_HOLDINGS, RISKS)
    assert r['breaches'] == 2 and r['needs_human_review'] and r['automatic_approval'] is False
    assert [c['issuer_limit_pct'] for c in r['checks']] == [5.0, 5.0]
    assert r['risk'][0]['asset'] == 'Apple Inc' and r['risk'][0]['tier'] == 2 and r['escalations'] == []
    assert r['sectors'][0] == {'name': 'Technology', 'pct': 15.7}
    assert any('84.3% is not in the data' in g for g in r['gaps']) and any('Microsoft Corp' in g for g in r['gaps'])
    text = pr.summary(r)
    assert 'Apple Inc is 8.5% against a 5% single-company limit (over by 3.5 points' in text and 'Human review required.' in text


def test_medium_risk_portfolio_uses_the_10_percent_limit():
    r = pr.evaluate({**GGF, 'risk_category': 'Medium'}, GGF_HOLDINGS, [])
    assert r['breaches'] == 0 and r['needs_human_review'] is False


def test_csv_parsing_handles_loose_headers_values_and_totals():
    csv_bytes = ('Holding,Sector,Asset Class,Market Value (Rs)\nHDFC Bank,Financials,Equity,"4,00,000"\n'
                 'TCS,Technology,Equity,"3,00,000"\nGilt fund,Government,Debt,"3,00,000"\nTotal,,,"10,00,000"\n').encode()
    out = pr.parse_holdings('mine.csv', csv_bytes)
    assert [h['asset_name'] for h in out['holdings']] == ['HDFC Bank', 'TCS', 'Gilt fund']
    assert [h['allocation_percentage'] for h in out['holdings']] == [Decimal('40.00'), Decimal('30.00'), Decimal('30.00')]
    assert 'calculated from market values' in out['notes'][0]


def test_fraction_weights_and_semicolon_csv():
    out = pr.parse_holdings('w.csv', 'Asset;Weight\nA;0.6\nB;0.4\n'.encode())
    assert [h['allocation_percentage'] for h in out['holdings']] == [Decimal('60.0'), Decimal('40.0')]


@pytest.mark.parametrize('name,data,message', [
    ('x.pdf', b'%PDF', r'Excel \(\.xlsx\) or CSV'),
    ('x.csv', b'foo,bar\n1,2\n', 'Could not find a holdings table'),
    ('x.csv', b'Asset,Sector\nA,Tech\n', 'Could not find a holdings table'),
])
def test_bad_files_get_a_plain_message(name, data, message):
    with pytest.raises(pr.PortfolioFileError, match=message):
        pr.parse_holdings(name, data)


def test_xlsx_parsing():
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook(); sheet = book.active
    sheet.append(['My holdings']); sheet.append(['Security', 'Weight %', 'Sector'])
    sheet.append(['Infosys', 12, 'Technology']); sheet.append(['ITC', 8, 'Consumer'])
    buf = io.BytesIO(); book.save(buf)
    out = pr.parse_holdings('h.xlsx', buf.getvalue())
    assert [(h['asset_name'], h['allocation_percentage']) for h in out['holdings']] == [('Infosys', Decimal(12)), ('ITC', Decimal(8))]


def test_agent_picks_the_named_portfolio(monkeypatch):
    mine = [{'portfolio_id': 1, 'name': 'Global Growth Fund', 'manager': 'Arjun Mehta', 'uploaded': False},
            {'portfolio_id': 2, 'name': 'Balanced Income Fund', 'manager': 'Priya Nair', 'uploaded': False},
            {'portfolio_id': 100, 'name': 'My portfolio', 'manager': 'You (uploaded)', 'uploaded': True}]
    seen = []
    monkeypatch.setattr(pr, 'list_portfolios', lambda owner: mine)
    monkeypatch.setattr(pr, 'review', lambda owner, pid: seen.append(pid) or pr.evaluate(GGF, GGF_HOLDINGS, RISKS))
    assert pr.for_agent('auth0|a', 'Evaluate the Global Growth Fund')['available'] and seen == [1]
    seen.clear(); pr.for_agent('auth0|a', "What's risky in Priya Nair's portfolio?"); assert seen == [2]
    seen.clear(); pr.for_agent('auth0|a', 'gaps in my portfolio'); assert seen == [100]
    monkeypatch.setattr(pr, 'list_portfolios', lambda owner: [])
    assert pr.for_agent('auth0|a', 'x')['available'] is False


def test_review_becomes_labelled_evidence_and_a_card():
    rv = pr.evaluate(GGF, GGF_HOLDINGS, RISKS)
    c = PlanCall(tool='portfolio_review', query='Global Growth Fund')
    result = chat_agent.collect([c], [(c, {'available': True, 'reviews': [rv]})])
    src = result.sources[0]
    assert src['citation_id'] == 'R1' and src['card']['type'] == 'portfolio' and src['card']['breaches'] == 2
    assert chat_agent.check_labels('Apple is over the limit [R1].', result)['verified']
    from app.chat.cards import build_cards
    assert build_cards(result)[0]['type'] == 'portfolio'


def test_routing_reviews_but_never_builds_portfolios():
    d = decide_from_calls('Evaluate the Global Growth Fund', [call('investment_board', objective='x')], document_labels=[])
    assert d.route == 'research' and d.plan.calls[0].tool == 'portfolio_review'
    d = decide_from_calls('What are the gaps in my portfolio?', [call('answer_directly', topic='x')], document_labels=[])
    assert d.plan.calls[0].tool == 'portfolio_review'
    d = decide_from_calls('Build me a conservative portfolio for retirement', [call('investment_board', objective='x')], document_labels=[])
    assert d.route == 'board'
    d = decide_from_calls('Review my portfolio', [call('review_portfolio', portfolio='my uploaded portfolio')], document_labels=[])
    assert d.plan.calls[0].tool == 'portfolio_review' and d.plan.calls[0].query == 'my uploaded portfolio'
