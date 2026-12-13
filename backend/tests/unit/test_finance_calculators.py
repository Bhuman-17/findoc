"""Phase 5: governed personal-finance calculators and the calculator agent (offline)."""
import asyncio

import pytest

from app.chat.router import decide_from_calls
from app.finance import calculators as calc
from app.services import chat_agent
from app.services.chat_agent import AgentPlan, PlanCall


def call(name, **args):
    return {'name': name, 'args': args}


def test_sip_matches_standard_calculators():
    r = calc.run({'kind': 'sip', 'amount': 10000, 'rate_pct': 12, 'years': 15})
    assert round(r['value']) == 5045760 and r['invested'] == 1800000
    assert calc.inr(r['value']) == '50,45,760' and '50.46 lakh' in calc.summary(r)


def test_emi_and_totals():
    r = calc.run({'kind': 'emi', 'amount': 5000000, 'rate_pct': 8.5, 'years': 20})
    assert round(r['value']) == 43391 and round(r['total_interest']) == 5413879


@pytest.mark.parametrize('params,expected', [
    ({'kind': 'lumpsum', 'amount': 100000, 'rate_pct': 10, 'years': 2}, 121000.0),
    ({'kind': 'cagr', 'amount': 100, 'end_value': 200, 'years': 5}, 14.8698),
    ({'kind': 'goal_sip', 'target': 10000000, 'rate_pct': 12, 'years': 20}, 10008.6),
    ({'kind': 'real_value', 'amount': 10000000, 'rate_pct': 6, 'years': 20}, 3118047.3),
    ({'kind': 'emi', 'amount': 120000, 'rate_pct': 0, 'years': 1}, 10000.0),
])
def test_other_calculations(params, expected):
    assert calc.run(params)['value'] == pytest.approx(expected, rel=1e-4)


def test_step_up_sip_grows_faster():
    flat = calc.run({'kind': 'sip', 'amount': 10000, 'rate_pct': 12, 'years': 10})['value']
    step = calc.run({'kind': 'sip', 'amount': 10000, 'rate_pct': 12, 'years': 10, 'step_up_pct': 10})['value']
    assert step > flat * 1.3


@pytest.mark.parametrize('params', [{'kind': 'emi', 'amount': -5, 'rate_pct': 8, 'years': 2}, {'kind': 'sip', 'amount': 1000},
                                    {'kind': 'magic', 'amount': 1, 'rate_pct': 1, 'years': 1}, {'kind': 'sip', 'amount': 'abc', 'rate_pct': 1, 'years': 1},
                                    {'kind': 'emi', 'amount': 1e6, 'rate_pct': 8, 'years': 500}])
def test_bad_inputs_are_refused_not_guessed(params):
    out = calc.run(params)
    assert out['available'] is False and out['reason'].startswith('Calculator input problem')


@pytest.mark.parametrize('text,kind,amount', [
    ('What is the EMI on a 50 lakh home loan at 8.5% for 20 years?', 'emi', 5000000),
    ('If I invest 10000 a month in a SIP for 15 years at 12%, what will I have?', 'sip', 10000),
    ('If I invest 5 lakh for 10 years at 11%, how much?', 'lumpsum', 500000),
    ('Loan of Rs 2.5 crore at 9 percent for 25 yrs: EMI?', 'emi', 25000000),
])
def test_text_extraction(text, kind, amount):
    out = calc.from_text(text)
    assert out['kind'] == kind and out['amount'] == amount


def test_concepts_are_not_calculations():
    for text in ('What is a P/E ratio?', 'How does a SIP work?', 'What is the repo rate of 6.5%?'):
        assert calc.from_text(text) is None, text


def test_planner_calculator_call_becomes_a_calculator_plan():
    d = decide_from_calls('EMI on 50 lakh at 8.5% for 20 years', [call('calculator', kind='emi', amount=5000000, rate_pct=8.5, years=20)],
                          document_labels=[])
    assert d.route == 'research' and d.plan.calls[0].tool == 'calculator' and d.plan.calls[0].params['amount'] == 5000000


def test_rule_catches_a_calculation_the_planner_answered_directly():
    d = decide_from_calls('What is the EMI on a 50 lakh home loan at 8.5% for 20 years?', [call('answer_directly', topic='emi')], document_labels=[])
    assert d.route == 'research' and d.plan.calls[0].params == {'kind': 'emi', 'amount': 5000000.0, 'rate_pct': 8.5, 'years': 20.0}


def test_calculator_result_is_labelled_evidence():
    plan = [PlanCall(tool='calculator', query='sip', params={'kind': 'sip', 'amount': 10000, 'rate_pct': 12, 'years': 15})]
    result = chat_agent.collect(plan, [(plan[0], calc.run(plan[0].params))])
    assert result.sources[0]['citation_id'] == 'C1' and result.sources[0]['source_type'] == 'CALCULATION'
    ev = result.evidence[0]
    assert ev['metric'] == 'SIP maturity value' and round(ev['raw_value']) == 5045760 and ev['formula'].startswith('FV')
    assert chat_agent.check_labels('You will have ₹50,45,760 [C1].', result)['verified']


def test_calculator_runs_without_network(monkeypatch):
    plan = AgentPlan(calls=[PlanCall(tool='calculator', query='emi', params={'kind': 'emi', 'amount': 5000000, 'rate_pct': 8.5, 'years': 20})])
    ctx = chat_agent.AgentContext(has_documents=False, document_labels=[], document_evidence=None, document_metrics=None,
                                  market_data=None, company_research=None, web_search=None)
    result = asyncio.run(chat_agent.execute(plan, ctx))
    assert 'EMI ₹43,391' in result.sources[0]['excerpt']


def test_emi_yearly_interest_and_principal_reconcile():
    # Design v2 p8: interest vs principal in each loan year (₹50 lakh, 8.5%, 20 years).
    from app.finance import calculators
    r = calculators.emi(5_000_000, 8.5, 20)
    years = r['yearly']
    assert [y['year'] for y in years] == list(range(1, 21))
    assert abs(sum(y['principal'] for y in years) - 5_000_000) <= 20
    assert abs(sum(y['interest'] for y in years) - r['total_interest']) <= 20
    assert years[0]['interest'] > years[0]['principal'] and years[-1]['interest'] < years[-1]['principal']
    assert round(years[0]['interest'], -4) == 420_000 and round(years[-1]['principal'], -4) == 500_000


# ---- Step 2: FD, RD, PPF and India capital gains tax (rules dated 23 July 2024) -------------------

def test_fd_rd_ppf_match_published_bank_and_ppf_tables():
    from app.finance import calculators as c
    assert round(c.run({"kind": "fd", "amount": 100000, "rate_pct": 7, "years": 5})["value"]) == 141478
    assert round(c.run({"kind": "rd", "amount": 5000, "rate_pct": 7, "years": 1})["value"]) == 62311
    ppf = c.run({"kind": "ppf", "amount": 150000, "rate_pct": 7.1, "years": 15})
    assert round(ppf["value"]) == 4068209 and ppf["invested"] == 2250000 and not ppf["notes"]
    assert c.run({"kind": "ppf", "amount": 200000, "rate_pct": 7.1, "years": 15})["notes"]   # above the ₹1.5 lakh cap


def test_capital_gains_equity_long_and_short_term():
    from app.finance import calculators as c
    lt = c.run({"kind": "capital_gains", "amount": 500000, "end_value": 900000, "years": 2, "asset": "equity"})
    assert lt["term"] == "Long-term" and lt["value"] == (400000 - 125000) * 0.125 and lt["rule_date"] == "2024-07-23"
    st = c.run({"kind": "capital_gains", "amount": 500000, "end_value": 600000, "months": 6})
    assert st["term"] == "Short-term" and st["value"] == 20000
    prop = c.run({"kind": "capital_gains", "amount": 5e6, "end_value": 6e6, "months": 12, "asset": "property"})
    assert not prop["tax_known"] and "slab" in " ".join(prop["notes"])
    loss = c.run({"kind": "capital_gains", "amount": 9e5, "end_value": 8e5, "years": 3})
    assert loss["value"] == 0 and "loss" in " ".join(loss["notes"])
    card = c.card(lt, "C1")
    assert card["title"] == "Capital gains tax" and any("23 July 2024" in n for n in card["notes"])


def test_new_calculations_are_recognised_in_plain_text():
    from app.finance import calculators as c
    assert c.from_text("PPF maturity if I invest 1.5 lakh a year for 15 years at 7.1%")["kind"] == "ppf"
    assert c.from_text("FD of 2 lakh at 7.25% for 3 years")["kind"] == "fd"
    assert c.from_text("RD of 5000 a month at 7% for 2 years")["kind"] == "rd"
    cg = c.from_text("Capital gains tax on shares bought for 5 lakh and sold for 9 lakh after 2 years")
    assert cg == {"kind": "capital_gains", "amount": 500000.0, "end_value": 900000.0, "months": 24.0, "asset": "equity"}
