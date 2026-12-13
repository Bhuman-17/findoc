"""Phase 4: answer cards and follow-up suggestions (offline)."""
from app.chat.cards import build_cards, followups
from app.finance import calculators as calc
from app.services import chat_agent
from app.services.chat_agent import AgentResult, PlanCall


def _market(name, price):
    return {'available': True, 'source': 'Twelve Data', 'answer': f'{name} {price}',
            'resolved_listing': {'name': name, 'quote_symbol': name[:4].upper(), 'exchange': 'BSE'},
            'evidence': [{'metric': 'price', 'display_value': price, 'raw_value': float(price.replace(',', '')), 'unit': 'INR', 'period': '2026-11-11'}]}


def test_two_quotes_become_one_comparison_card():
    calls = [PlanCall(tool='market_data', query='share price of HDFC Bank'), PlanCall(tool='market_data', query='share price of ICICI Bank')]
    result = chat_agent.collect(calls, [(calls[0], _market('HDFC Bank', '808.70')), (calls[1], _market('ICICI Bank', '1,402.50'))])
    cards = build_cards(result)
    assert [c['type'] for c in cards] == ['comparison']
    assert [r['citation_id'] for r in cards[0]['rows']] == ['M1', 'M2'] and cards[0]['rows'][1]['display'] == '1,402.50'


def test_single_quote_card_uses_the_listing_name():
    calls = [PlanCall(tool='market_data', query='share price of Zomato')]
    result = chat_agent.collect(calls, [(calls[0], _market('Eternal', '361.10'))])
    card = build_cards(result)[0]
    assert card['type'] == 'quote' and card['name'] == 'Eternal' and card['as_of'] == '2026-11-11'
    assert 'Latest news on Eternal' in followups("What is Zomato's share price?", result, route='research')


def test_fund_card_has_returns_for_the_chart():
    data = {'available': True, 'scheme': {'name': 'Parag Parikh Flexi Cap Fund - Direct Plan - Growth', 'code': '122639', 'nav': 93.98, 'nav_date': '2026-11-09'},
            'returns': {'1y': {'method': 'absolute', 'value_pct': 0.48, 'start_date': '2025-11-09', 'end_date': '2026-11-09', 'start_nav': 93.5, 'end_nav': 93.98, 'formula': 'f'},
                        '3y': {'method': 'CAGR', 'value_pct': 13.41, 'start_date': '2023-11-09', 'end_date': '2026-11-09', 'start_nav': 64.0, 'end_nav': 93.98, 'formula': 'f'}},
            'sources': [{'url': 'https://www.amfiindia.com'}]}
    calls = [PlanCall(tool='fund_data', query='Parag Parikh Flexi Cap')]
    result = chat_agent.collect(calls, [(calls[0], data)])
    card = build_cards(result)[0]
    assert card['type'] == 'fund' and [r['period'] for r in card['returns']] == ['1y', '3y'] and card['citation_id'] == 'F1'
    asks = followups('How has Parag Parikh Flexi Cap done?', result)
    assert "What's the expense ratio of Parag Parikh Flexi Cap Fund?" in asks


def test_calc_card_has_growth_series_and_breakdown():
    params = {'kind': 'sip', 'amount': 10000, 'rate_pct': 12, 'years': 15}
    calls = [PlanCall(tool='calculator', query='sip', params=params)]
    result = chat_agent.collect(calls, [(calls[0], calc.run(params))])
    card = build_cards(result)[0]
    assert card['type'] == 'calc' and card['headline'].startswith('₹50,45,760') and len(card['series']) == 15
    assert card['series'][-1]['invested'] == 1800000 and dict(card['rows'])['Invested'].startswith('₹18,00,000')
    assert 'What if I increase my SIP by 10% every year?' in followups('SIP 10000 for 15 years at 12%', result)


def test_emi_card_has_principal_interest_split():
    params = {'kind': 'emi', 'amount': 5000000, 'rate_pct': 8.5, 'years': 20}
    card = calc.card(calc.run(params), 'C1')
    assert [s['name'] for s in card['split']] == ['Principal', 'Interest'] and card['headline'] == '₹43,391'


def test_news_card_lists_dated_sources_and_no_cards_without_sources():
    result = AgentResult(sources=[{'citation_id': 'W1', 'source_type': 'WEB', 'title': 'Infosys Q2', 'source_ref': 'https://e.com/a',
                                   'publisher': 'Mint', 'publication_date': '2026-11-10'}])
    card = build_cards(result)[0]
    assert card['type'] == 'news' and card['items'][0]['date'] == '2026-11-10'
    assert build_cards(AgentResult()) == [] and build_cards(None) == []


def test_small_talk_gets_starter_questions_and_answers_never_repeat_the_question():
    assert len(followups('Hii', AgentResult(), small_talk=True)) == 3
    out = followups('Latest news on Eternal', chat_agent.collect([PlanCall(tool='market_data', query='x')], [(None, _market('Eternal', '361.10'))]))
    assert 'Latest news on Eternal' not in out and len(out) <= 3
