"""Fixes from the first full live evaluation (22/28): comparison maths and fake citations (offline)."""
import asyncio

from app.chat import critic
from app.chat.graph import research
from app.services import chat_agent
from app.services.chat_agent import AgentContext, AgentPlan, AgentResult, PlanCall


def _market(name, price, as_of):
    return {'available': True, 'source': 'Alpha Vantage', 'answer': f'{name} {price}',
            'resolved_listing': {'name': name, 'quote_symbol': name[:4].upper() + '.BSE', 'exchange': 'BSE'},
            'evidence': [{'metric': 'price', 'display_value': f'{price:,.2f}', 'raw_value': price, 'unit': 'INR', 'period': as_of}]}


def _two_quotes():
    calls = [PlanCall(tool='market_data', query='share price of HDFC Bank'), PlanCall(tool='market_data', query='share price of ICICI Bank')]
    return chat_agent.collect(calls, [(calls[0], _market('HDFC Bank', 796.10, '2026-11-09')), (calls[1], _market('ICICI Bank', 1570.00, '2026-11-11'))])


def test_two_quotes_get_a_code_computed_comparison_source():
    result = _two_quotes()
    comp = next(s for s in result.sources if s['citation_id'] == 'C1')
    assert comp['source_type'] == 'CALCULATION' and 'ratio 1.97×' in comp['excerpt'] and 'different observation dates' in comp['excerpt']
    metrics = {e['metric']: e['raw_value'] for e in result.evidence if e.get('citation_id') == 'C1'}
    assert metrics['ICICI Bank vs HDFC Bank: price difference'] == 773.9 and metrics['ICICI Bank vs HDFC Bank: % higher/lower'] == 97.21


def test_no_comparison_for_a_single_quote_or_mixed_units():
    calls = [PlanCall(tool='market_data', query='x')]
    one = chat_agent.collect(calls, [(calls[0], _market('Infosys', 1153.9, '2026-11-09'))])
    assert not any(s['citation_id'].startswith('C') for s in one.sources)
    usd = _market('Apple', 230.0, '2026-11-10'); usd['evidence'][0]['unit'] = 'USD'
    calls2 = calls * 2
    mixed = chat_agent.collect(calls2, [(calls[0], _market('Infosys', 1153.9, '2026-11-09')), (calls[0], usd)])
    assert not any(s['citation_id'].startswith('C') for s in mixed.sources) and any('different currencies' in n for n in mixed.notes)


def test_comparison_numbers_are_grounded_for_the_critic():
    result = _two_quotes()
    answer = 'ICICI Bank (1,570.00 INR) [M2] is 1.97 times HDFC Bank (796.10 INR) [M1], a gap of 773.90 INR or 97.21% [C1].'
    assert critic.review('Compare HDFC Bank and ICICI Bank', answer, result)['ok']


def test_traceable_arithmetic_on_ledger_values_is_accepted_but_free_numbers_are_not():
    r = AgentResult(sources=[{'citation_id': 'M1', 'title': 't', 'excerpt': 'A 120, B 80'}],
                    evidence=[{'metric': 'a', 'raw_value': 120.0}, {'metric': 'b', 'raw_value': 80.0}])
    assert critic.review('q', 'A is 1.5 times B and 40 higher, 50% more [M1].', r)['ok']
    assert not critic.review('q', 'A trades at a P/E of 37.4 [M1].', r)['ok']


def test_fake_labels_are_stripped_by_code():
    assert critic.strip_unknown_labels('Gap 776.30 INR [C1]. Ratio [M1, C2].', ['C1', 'C2']) == 'Gap 776.30 INR. Ratio [M1].'
    assert critic.strip_unknown_labels('x [C2, M1] y', ['C2']) == 'x [M1] y'


def test_graph_strips_fake_labels_without_a_rewrite_call(monkeypatch):
    from app.services.llm_service import llm_service
    calls = []

    def complete(system, user, t=0.1, **kw):
        calls.append(user)
        return 'Infosys is at 1,153.90 INR [M1], up on the week [C1].'
    monkeypatch.setattr(llm_service, 'complete', complete)

    async def market(q):
        return _market('Infosys', 1153.9, '2026-11-09')
    ctx = AgentContext(has_documents=False, document_labels=[], document_evidence=lambda q: ([], []), document_metrics=lambda q: [],
                       market_data=market, company_research=lambda q, s: {}, web_search=lambda q, r: {'available': False})
    result, answer = asyncio.run(research('What is Infosys trading at?', AgentPlan(calls=[PlanCall(tool='market_data', query='share price of Infosys')]),
                                          ctx, revise=True))
    assert len(calls) == 1 and '[C1]' not in answer and result.review['stripped_labels'] == ['C1'] and result.review['ok']


def test_slow_answers_skip_the_rewrite(monkeypatch):
    from app.chat import graph
    from app.core.settings import settings
    monkeypatch.setattr(settings, 'chat_critic_revise_budget_s', 0.0)
    state = {'revise': True, 'review': {'ok': False, 'ungrounded': ['37.4']}, 'started': 0.0, 'result': AgentResult(review={'ok': False})}
    assert graph._after_critic(state) == 'done' and 'revise_skipped' in state['result'].review
