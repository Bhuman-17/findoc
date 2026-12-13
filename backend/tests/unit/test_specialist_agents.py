"""Phase 2: specialist agents (LangGraph Send fan-out) and the critic agent.

Offline only: fixture callables stand in for providers; llm_service.complete is patched.
"""
import asyncio

import pytest

from app.chat import critic
from app.chat.graph import SPECIALISTS, _OWNER, research
from app.services import chat_agent
from app.services.chat_agent import AgentContext, AgentPlan, AgentResult, PlanCall


def _ctx(**kw):
    async def market(q):
        name = 'ICICI Bank' if 'ICICI' in q else 'HDFC Bank'
        price = '1,402.50' if 'ICICI' in q else '808.70'
        return {'available': True, 'source': 'Fixture quotes', 'answer': f'{name} last price {price} INR',
                'evidence': [{'metric': f'{name} price', 'display_value': f'{price} INR'}]}
    base = dict(has_documents=False, document_labels=[], document_evidence=lambda q: ([], []), document_metrics=lambda q: [],
                market_data=market, company_research=lambda q, s: {},
                web_search=lambda q, r: {'available': True, 'sources': [{'title': 'Bank results', 'url': 'https://example.com/a',
                                                                          'excerpt': 'Net interest income rose 9%.', 'publisher': 'Example',
                                                                          'publication_date': '2026-11-10', 'tier': 'web'}]})
    base.update(kw)
    return AgentContext(**base)


def test_every_tool_has_exactly_one_specialist():
    tools = [t for ts in SPECIALISTS.values() for t in ts]
    assert len(tools) == len(set(tools))
    for tool in ('market_data', 'fund_data', 'company_research', 'web_search', 'documents', 'document_metrics'):
        assert tool in _OWNER


def test_specialists_run_in_parallel_and_labels_follow_plan_order(monkeypatch):
    from app.services.llm_service import llm_service
    monkeypatch.setattr(llm_service, 'complete', lambda system, user, t=0.1, **kw: 'HDFC 808.70 [M1], ICICI 1,402.50 [M2]; NII up 9% [W1].')
    plan = AgentPlan(calls=[PlanCall(tool='market_data', query='share price of HDFC Bank'),
                            PlanCall(tool='web_search', query='bank results', recency='week'),
                            PlanCall(tool='market_data', query='share price of ICICI Bank')])
    result, answer = asyncio.run(research('Compare HDFC Bank and ICICI Bank', plan, _ctx(), revise=False))
    assert [s['citation_id'] for s in result.sources] == ['M1', 'W1', 'M2']
    assert 'ICICI' in result.sources[2]['title'] or 'ICICI' in result.sources[2]['excerpt']
    assert result.review['ok'] is True and result.review['revised'] is False


def test_failed_specialist_becomes_a_limitation(monkeypatch):
    from app.services.llm_service import llm_service
    monkeypatch.setattr(llm_service, 'complete', lambda *a, **k: 'Only the news was available [W1].')
    async def down(q):
        raise TimeoutError('provider down')
    plan = AgentPlan(calls=[PlanCall(tool='market_data', query='share price of HDFC Bank'), PlanCall(tool='web_search', query='HDFC news')])
    result, _ = asyncio.run(research('HDFC news and price', plan, _ctx(market_data=down), revise=False))
    assert any('market_data' in n for n in result.notes) and result.sources[0]['citation_id'] == 'W1'


def test_critic_revises_once_when_numbers_are_ungrounded(monkeypatch):
    from app.services.llm_service import llm_service
    calls = []

    def complete(system, user, t=0.1, **kw):
        calls.append(user)
        if '<previous_draft>' in user:
            return 'HDFC Bank last traded at 808.70 INR [M1].'
        return 'HDFC Bank trades at 808.70 INR [M1] with a P/E of 19.4 [W7]. ICICI: NOT DISCLOSED.'
    monkeypatch.setattr(llm_service, 'complete', complete)
    plan = AgentPlan(calls=[PlanCall(tool='market_data', query='share price of HDFC Bank')])
    result, answer = asyncio.run(research('HDFC Bank price?', plan, _ctx(), revise=True))
    assert len(calls) == 2 and answer == 'HDFC Bank last traded at 808.70 INR [M1].'
    assert result.review['ok'] is False and result.review['revised'] is True and result.review['after_revision']['ok'] is True
    assert '19.4' in result.review['ungrounded'] and result.review['stripped_labels'] == ['W7']


def test_conversational_answers_skip_the_critic(monkeypatch):
    from app.services.llm_service import llm_service
    monkeypatch.setattr(llm_service, 'complete', lambda *a, **k: 'Hi! A P/E of 20 means investors pay 20 for 1 of earnings.')
    result, answer = asyncio.run(research('Hii', AgentPlan(calls=[]), _ctx(), revise=True))
    assert answer.startswith('Hi!') and result.review.get('skipped')


@pytest.mark.parametrize('text,expected', [
    ('Price 361.10 [M1] on 2026-11-11', ['361.10']),
    ('Over 1, 3 and 5 years in FY2025 and 2024', []),
    ('Gold at 4,019.30 and 18%', ['4,019.30', '18']),
])
def test_critic_number_extraction(text, expected):
    assert [raw for raw, _, _ in critic.numbers(text)] == expected


def test_critic_accepts_rounding_and_percent_conversions():
    r = AgentResult(sources=[{'citation_id': 'F1', 'title': 'AMFI', 'excerpt': '3y CAGR 13.41%; 1y return 0.0048'}])
    assert critic.review('q', '3-year CAGR about 13.4% and 1-year 0.48% [F1].', r)['ok']


def test_collect_keeps_plan_order_when_results_arrive_out_of_order():
    from app.chat.graph import _collect
    calls = [PlanCall(tool='web_search', query='a'), PlanCall(tool='web_search', query='b')]
    web = lambda t: (None, {'available': True, 'sources': [{'title': t, 'url': 'https://e.com/' + t, 'excerpt': t * 90}]})
    out = _collect({'plan': AgentPlan(calls=calls), 'outcomes': [(1, web('b')), (0, web('a'))]})
    assert [s['title'] for s in out['result'].sources] == ['a', 'b']
