"""B-31/B-36 (offline): gold/silver get a commodity view, never a stock plan; the Board never proposes a mix that
breaks its own single-holding cap."""
from app.data import instruments
from app.investment import agents
from app.investment.commodity import commodity_subject, commodity_view
from app.investment.v2.agents import Ctx, enforce_caps


def _history(symbol, days=366):
    return {'available': True, 'source': 'Yahoo Finance', 'unit': 'USD per troy ounce',
            'series': [{'date': '2025-11-27', 'close': 2000.0}, {'date': '2026-05-27', 'close': 2600.0},
                       {'date': '2026-11-26', 'close': 2400.0}]}


def test_commodity_subject_detects_gold_and_silver_only():
    assert commodity_subject('Shall I invest in gold looking at the current scenario?') == 'gold'
    assert commodity_subject('Is silver a good investment now?') == 'silver'
    assert commodity_subject('Should I take a gold loan?') is None
    assert commodity_subject('Should I invest 5 lakh in TCS?') is None


def test_commodity_view_has_history_caps_and_no_prediction():
    text = commodity_view('gold', history_fn=_history)
    assert '2,000.00' in text and '2,400.00' in text and '+20.0%' in text
    assert '45%' in text and 'never proposed' in text
    assert "can't tell you whether gold will go up or down" in text
    assert 'not personalised investment advice' in text
    assert 'Reliance' not in text


def test_commodity_view_without_history_shows_no_figures():
    text = commodity_view('gold', history_fn=lambda *a, **k: {'available': False})
    assert 'unavailable' in text and '%' in text  # only the policy caps are numbers


def test_board_classify_gold_never_becomes_a_stock_plan(monkeypatch):
    monkeypatch.setattr(instruments, 'history', _history)
    docs = [{'document_id': 'd1', 'company': 'Reliance Industries Limited'}]
    previous = {'source_mode': 'indian_market', 'market_preferences': {'symbols': ['RELIANCE']}, 'document_ids': []}
    result = agents.classify('Shall I invest in gold looking at the current scenario?', docs, previous)
    assert result.clarification.startswith('**Gold')
    assert result.market_preferences is None and not result.document_ids
    assert 'Reliance' not in result.clarification


def _ctx(objective, symbols, weights=None):
    return Ctx(owner='u', run_id='r', request={'objective': objective, 'market_preferences': {'weights': weights or {}}},
               symbols=symbols, names={s: s.title() for s in symbols}, sectors={}, amount=100000, months=60, risk='balanced')


def test_over_cap_holding_the_user_did_not_ask_for_is_replanned():
    mix, notes = enforce_caps(_ctx('Shall I invest in gold?', ['RELIANCE']),
                              [{'symbol': 'RELIANCE', 'label': 'Reliance', 'pct': 100.0}])
    assert max(m['pct'] for m in mix if m['symbol'] != 'CASH') <= 45
    assert next(m['pct'] for m in mix if m['symbol'] == 'CASH') == 55
    assert notes and '45% single-holding cap' in notes[0]


def test_within_cap_mix_and_users_own_single_stock_are_unchanged():
    mix = [{'symbol': 'TCS', 'label': 'TCS', 'pct': 40.0}, {'symbol': 'INFY', 'label': 'Infosys', 'pct': 40.0},
           {'symbol': 'CASH', 'label': 'Cash', 'pct': 20.0}]
    assert enforce_caps(_ctx('Invest 5 lakh in TCS and Infosys', ['TCS', 'INFY']), mix) == (mix, [])
    own = [{'symbol': 'TCS', 'label': 'TCS', 'pct': 100.0}]
    assert enforce_caps(_ctx('Should I invest 5 lakh in TCS for 3 years?', ['TCS']), own) == (own, [])
