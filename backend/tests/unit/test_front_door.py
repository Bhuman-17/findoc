"""Phase 1: the LangGraph front door with LangChain tool calling.

Offline only: a fake chat model stands in for Azure GPT-5.4-mini; no paid calls.
"""
import asyncio
from types import SimpleNamespace as NS

import pytest

from app.core.settings import settings
from app.chat import models
from app.chat.router import decide_from_calls
from app.services import chat_agent
from app.services.chat_agent import AgentContext, AgentPlan, PlanCall


def call(name, **args):
    return {'name': name, 'args': args}


# --- routing decisions from tool calls ------------------------------------------

def test_concept_questions_are_answered_directly():
    d = decide_from_calls('What is investment?', [call('answer_directly', topic='investment')], document_labels=[])
    assert d.route == 'general' and d.plan.calls == []


def test_no_tool_call_falls_back_to_a_general_answer():
    assert decide_from_calls('Explain compounding', [], document_labels=[]).route == 'general'


def test_investment_decisions_go_to_the_board_even_with_data_calls():
    d = decide_from_calls('Should I put 10 lakh into banks or IT for 5 years?',
                          [call('market_data', query='share price of HDFC Bank'), call('investment_board', objective='Banks vs IT, 10 lakh, 5 years')],
                          document_labels=[])
    assert d.route == 'board' and d.board_objective == 'Banks vs IT, 10 lakh, 5 years'


def test_price_comparison_plans_one_call_per_company():
    d = decide_from_calls('Compare HDFC Bank and ICICI Bank share prices',
                          [call('market_data', query='share price of HDFC Bank'), call('market_data', query='share price of ICICI Bank')],
                          document_labels=[])
    assert d.route == 'research' and [c.tool for c in d.plan.calls] == ['market_data', 'market_data']


def test_document_only_plans_keep_the_tested_document_path():
    d = decide_from_calls('Key risks in my report?', [call('search_documents', query='key risks')], document_labels=['Northwind FY2025'])
    assert d.route == 'documents'
    assert decide_from_calls('Key risks?', [call('use_my_documents', question='key risks')], document_labels=['Northwind FY2025']).route == 'documents'


def test_document_route_without_uploads_becomes_a_general_answer():
    d = decide_from_calls('Key risks in my report?', [call('use_my_documents', question='risks')], document_labels=[])
    assert d.route == 'general'


def test_mixed_documents_and_public_data_is_research():
    d = decide_from_calls('How do my report margins compare with Infosys?',
                          [call('document_metrics', query='operating margin'), call('company_research', query='Infosys margins', symbols=['INFY'])],
                          document_labels=['Northwind FY2025'])
    assert d.route == 'research' and [c.tool for c in d.plan.calls] == ['document_metrics', 'company_research']


def test_document_tools_are_dropped_without_uploads():
    d = decide_from_calls('Compare my report with Infosys', [call('search_documents', query='x'), call('web_search', query='Infosys results')],
                          document_labels=[])
    assert [c.tool for c in d.plan.calls] == ['web_search']


def test_unknown_tools_and_bad_arguments_are_ignored():
    d = decide_from_calls('Gold?', [call('run_shell', cmd='rm'), call('web_search', query='gold outlook', recency='decade')], document_labels=[])
    assert [c.tool for c in d.plan.calls] == ['web_search'] and d.plan.calls[0].recency == 'month'


def test_unsupported_company_research_becomes_web_search():
    d = decide_from_calls('How is Zomato doing?', [call('company_research', query='Zomato', symbols=['ZOMATO'])], document_labels=[])
    assert [c.tool for c in d.plan.calls] == ['web_search']


def test_quarterly_questions_add_dated_web_search():
    d = decide_from_calls('How is Reliance doing this quarter?', [call('company_research', query='Reliance', symbols=['RELIANCE'])], document_labels=[])
    assert [c.tool for c in d.plan.calls] == ['company_research', 'web_search']


def test_fund_expense_ratio_adds_a_factsheet_search():
    d = decide_from_calls("What's the expense ratio of Parag Parikh Flexi Cap?", [call('fund_data', query='Parag Parikh Flexi Cap')], document_labels=[])
    assert [c.tool for c in d.plan.calls] == ['fund_data', 'web_search']
    assert 'factsheet' in d.plan.calls[1].query and d.plan.calls[1].recency == 'year'
    plain = decide_from_calls('Parag Parikh 3 year returns', [call('fund_data', query='Parag Parikh Flexi Cap')], document_labels=[])
    assert [c.tool for c in plain.plan.calls] == ['fund_data']


def test_tool_budget_is_enforced(monkeypatch):
    monkeypatch.setattr(settings, 'chat_agent_max_tools', 3)
    d = decide_from_calls('Compare five banks', [call('market_data', query=f'share price of bank {i}') for i in range(5)], document_labels=[])
    assert len(d.plan.calls) == 3


# --- the LangChain planning call ------------------------------------------------------

class FakeModel:
    def __init__(self, tool_calls=None, fail=False):
        self.tool_calls, self.fail, self.bound, self.seen, self.effort = tool_calls or [], fail, None, None, None

    def bind_tools(self, tools, **options):
        self.options = options
        self.bound = [t.__name__ for t in tools]
        return self

    def invoke(self, messages, config=None):
        if self.fail:
            raise TimeoutError('azure timeout')
        self.seen = messages
        return NS(tool_calls=self.tool_calls, usage_metadata={'input_tokens': 120, 'output_tokens': 30, 'total_tokens': 150})


@pytest.fixture
def fake(monkeypatch):
    holder = {'model': FakeModel()}

    def factory(effort):
        holder['model'].effort = effort
        return holder['model']
    models.set_model_factory(factory)
    yield holder
    models.set_model_factory(None)


def test_planner_offers_route_and_data_tools_and_records_usage(fake):
    from app.chat.router import decide
    from app.services.llm_service import llm_service
    fake['model'] = FakeModel([call('market_data', query='share price of Zomato')])
    token = llm_service.begin_usage_tracking()
    try:
        d = decide('What is Zomato share price?', document_labels=[])
        usage = llm_service.usage_snapshot()
    finally:
        llm_service.end_usage_tracking(token)
    assert d.route == 'research'
    assert 'investment_board' in fake['model'].bound and 'search_documents' not in fake['model'].bound
    assert fake['model'].effort == settings.chat_agent_planner_effort
    assert usage['total_tokens'] == 150


def test_planner_hides_the_board_after_it_declined(fake):
    from app.chat.router import decide
    fake['model'] = FakeModel([call('web_search', query='banks vs IT')])
    decide('Banks or IT?', document_labels=['Northwind FY2025'], allow_board=False)
    assert 'investment_board' not in fake['model'].bound and 'search_documents' in fake['model'].bound


def test_planner_outage_is_not_misrepresented_as_legacy_evidence(fake):
    from app.chat.router import decide
    fake['model'] = FakeModel(fail=True)
    from app.services.provider_health import ProviderUnavailable
    with pytest.raises(ProviderUnavailable):
        decide('Anything', document_labels=[])


def test_recent_conversation_is_passed_to_the_planner(fake):
    from app.chat.router import decide
    fake['model'] = FakeModel([call('answer_directly', topic='x')])
    decide('And for ICICI?', history=[{'role': 'user', 'content': 'HDFC Bank share price'}, {'role': 'assistant', 'content': 'HDFC is 1,650'}],
           document_labels=[])
    texts = [m.content for m in fake['model'].seen]
    assert 'HDFC Bank share price' in texts and texts[-1] == 'And for ICICI?'


# --- LangGraph flows ---------------------------------------------------------------

def test_front_door_graph_routes(fake):
    from app.chat.graph import front_door
    fake['model'] = FakeModel([call('answer_directly', topic='investment')])
    d = asyncio.run(front_door('What is investment?'))
    assert d.route == 'general'
    fake['model'] = FakeModel(fail=True)
    from app.services.provider_health import ProviderUnavailable
    with pytest.raises(ProviderUnavailable):
        asyncio.run(front_door('Anything'))


def test_research_graph_runs_tools_then_composes(monkeypatch):
    from app.chat.graph import research
    from app.services.llm_service import llm_service
    order = []

    async def market(q):
        order.append('tool')
        return {'available': True, 'source': 'Fixture', 'answer': 'ETERNAL.BSE 310', 'evidence': [{'metric': 'price', 'display_value': '310'}]}

    def complete(system, user, temperature=0.1, **kw):
        order.append('compose')
        return 'Eternal trades at 310 [M1].'
    monkeypatch.setattr(llm_service, 'complete', complete)
    ctx = AgentContext(has_documents=False, document_labels=[], document_evidence=lambda q: ([], []), document_metrics=lambda q: [],
                       market_data=market, company_research=lambda q, s: {}, web_search=lambda q, r: {'available': False})
    result, answer = asyncio.run(research('Zomato price?', AgentPlan(calls=[PlanCall(tool='market_data', query='share price of Zomato')]), ctx))
    assert order == ['tool', 'compose'] and answer.endswith('[M1].') and result.sources[0]['citation_id'] == 'M1'


# --- fast lanes and readiness --------------------------------------------------------

@pytest.mark.parametrize('message,fast', [
    ('USD to INR', True),
    ('gold price today', True),
    ('$AAPL price', True),
    ('How does inflation affect bond prices?', False),
    ('Should I buy gold now?', False),
    ('What is Zomato share price?', False),
])
def test_fast_lanes(message, fast):
    assert chat_agent.fast_lane(message) is fast


def test_front_door_readiness(fake, monkeypatch):
    from app.services.llm_service import llm_service
    monkeypatch.setattr(settings, 'chat_agent_enabled', True)
    monkeypatch.setattr(llm_service, 'client', object())
    ready = lambda m, **k: chat_agent.front_door_ready(m, scope_mode=k.get('scope', 'AUTO'), route_override='AUTO', scope_limitation=None,
                                                       has_scope=k.get('has_scope', False))
    assert ready('What is investment?')
    assert not ready('USD to INR')
    assert not ready('What are the risks?', has_scope=True), 'selected document, nothing public: tested document path'
    assert ready('How does this compare with the latest sector news?', has_scope=True)
    assert not ready('What is investment?', scope='CURRENT')


def test_front_door_off_in_default_tests():
    assert settings.chat_agent_enabled is False


# --- data fixes from the step-3 live run -------------------------------------------

def test_renamed_companies_resolve_to_the_listed_name(monkeypatch):
    from app.data import securities
    monkeypatch.setattr(securities, '_LOCAL', {})
    searched = []
    found = securities.resolve('share price of Zomato', search=lambda name: searched.append(name) or [
        {'symbol': 'ETERNAL', 'name': 'Eternal Ltd', 'exchange': 'NSE', 'country': 'India', 'type': 'Common Stock', 'quote_symbol': 'ETERNAL.BSE'}])
    assert searched == ['Eternal'] and found[0]['symbol'] == 'ETERNAL'
    assert securities.canonical_name('Paytm') == 'One 97 Communications'
    assert securities.canonical_name('Zomatoish Foods') == 'Zomatoish Foods'


def test_fund_cache_hit_is_reported(monkeypatch):
    from datetime import date
    from app.data import mutual_funds
    from app.services import cache_service
    rows = [{'code': '122639', 'name': 'Parag Parikh Flexi Cap Fund - Direct Plan - Growth', 'nav': 93.9483, 'nav_date': '2026-11-06', 'fund_house': 'PPFAS Mutual Fund'}]
    monkeypatch.setattr(cache_service, 'get', lambda kind, identity, owner=None: {'returns': {'1y': {'value_pct': 0.18}}, 'meta': {}})
    out = mutual_funds.fund_data('Parag Parikh Flexi Cap', scheme_rows=rows)
    assert out['cache_hit'] is True and out['returns']['1y']['value_pct'] == 0.18


def test_own_documents_exclude_shared_failed_and_other_users(monkeypatch):
    from app.services import orchestrator_service as orch
    rows = [NS(document_uid='mine', owner_sub='auth0|a', status='processed'), NS(document_uid='demo', owner_sub='demo-public', status='processed'),
            NS(document_uid='broken', owner_sub='auth0|a', status='failed'), NS(document_uid='theirs', owner_sub='auth0|b', status='processed')]
    monkeypatch.setattr(orch, '_latest_document_records', lambda user_sub=None, allow_all=False: rows)
    monkeypatch.setattr(orch, '_document_labels', lambda ids: {i: f'Label {i}' for i in ids})
    assert orch._own_documents('auth0|a') == [('mine', 'Label mine')]
    assert orch._own_documents('auth0|a', allow_all=True) == [] and orch._own_documents(None) == []


@pytest.mark.parametrize('text', ['Hii', 'hello!', 'How are you?', 'thank you so much', 'good morning', 'what can you do?'])
def test_small_talk_is_detected(text):
    assert chat_agent.is_small_talk(text)


@pytest.mark.parametrize('text', ["Hi, what is Reliance's price?", 'How are you calculating CAGR?', 'What is a P/E ratio?',
                                  'thanks, now compare TCS and Infosys', ''])
def test_real_questions_are_not_small_talk(text):
    assert not chat_agent.is_small_talk(text)


def test_no_sources_uses_conversational_prompt_not_evidence_template(monkeypatch):
    from app.services import llm_service as llm_mod, prompt_contracts
    seen = {}
    monkeypatch.setattr(prompt_contracts, 'resolve', lambda name, fallback: name + ':' + fallback)
    def fake_complete(system, user, temperature, **kw):
        seen.update(system=system, user=user)
        return 'Hi! Ask me about a stock, a fund or your report.'
    monkeypatch.setattr(llm_mod.llm_service, 'complete', fake_complete)
    out = chat_agent.compose('Hii', chat_agent.AgentResult())
    assert out.startswith('Hi!')
    assert seen['system'].startswith('findoc-greeting-rules:') and 'Evidence ledger' not in seen['user'] and seen['user'] == 'Hii'


def test_with_sources_keeps_evidence_template(monkeypatch):
    from app.services import llm_service as llm_mod, prompt_contracts
    seen = {}
    monkeypatch.setattr(prompt_contracts, 'resolve', lambda name, fallback: name)
    monkeypatch.setattr(llm_mod.llm_service, 'complete', lambda system, user, t, **kw: seen.update(user=user) or 'ok')
    res = chat_agent.AgentResult(sources=[{'citation_id': 'W1', 'title': 'x', 'source_type': 'WEB', 'excerpt': 'y'}])
    chat_agent.compose('Latest Reliance news', res)
    assert 'Evidence ledger' in seen['user']


# --- live-run follow-ups (Phase 1.1) -------------------------------------------------

def test_named_companies_include_renamed_brands():
    assert chat_agent.named_companies('Compare HDFC Bank and ICICI Bank share prices') == ['HDFC Bank', 'ICICI Bank']
    assert chat_agent.named_companies("What is Zomato's share price?") == ['Eternal']
    assert chat_agent.named_companies('What is investment?') == []


def test_general_answer_with_company_and_time_cue_gets_a_search():
    d = decide_from_calls('How is Reliance doing this quarter?', [call('answer_directly', topic='Reliance')], document_labels=[])
    assert d.route == 'research' and 'web_search' in [c.tool for c in d.plan.calls]
    for concept in ('What is investment?', 'How does inflation affect bond prices?', 'Explain P/E ratio with an example'):
        assert decide_from_calls(concept, [call('answer_directly', topic='x')], document_labels=[]).route == 'general', concept


def test_comparison_gets_one_quote_per_company_even_if_planner_forgets():
    d = decide_from_calls('Compare HDFC Bank and ICICI Bank share prices', [call('market_data', query='share price of HDFC Bank')], document_labels=[])
    assert [c.query for c in d.plan.calls if c.tool == 'market_data'] == ['share price of HDFC Bank', 'share price of ICICI Bank']
    z = decide_from_calls("What is Zomato's share price?", [call('market_data', query='share price of Zomato')], document_labels=[])
    assert [c.query for c in z.plan.calls] == ['share price of Zomato'], 'alias already covered: no duplicate quote'


def test_follow_up_keeps_the_previous_question():
    h = [{'role': 'user', 'content': 'Compare HDFC Bank and ICICI Bank share prices'}, {'role': 'assistant', 'content': 'HDFC 808'}]
    q = chat_agent.with_followup_context('And what about ICICI?', h)
    assert q.startswith('And what about ICICI?') and 'Compare HDFC Bank' in q
    assert chat_agent.with_followup_context('What is a P/E ratio?', h) == 'What is a P/E ratio?'
    d = decide_from_calls(q, [], document_labels=[])
    assert d.route == 'research' and 'share price of ICICI Bank' in [c.query for c in d.plan.calls]


def test_small_talk_skips_the_planning_call(fake):
    from app.chat.router import decide
    fake['model'] = FakeModel(fail=True)
    d = decide('Hii', document_labels=['Northwind FY2025'])
    assert d is not None and d.route == 'general' and d.plan.calls == [] and d.reason == 'Small talk'


def test_explicit_scope_still_lets_public_companies_through(fake, monkeypatch):
    from app.services.llm_service import llm_service
    monkeypatch.setattr(settings, 'chat_agent_enabled', True)
    monkeypatch.setattr(llm_service, 'client', object())
    ready = lambda m: chat_agent.front_door_ready(m, scope_mode='AUTO', route_override='AUTO', scope_limitation=None, has_scope=True)
    assert ready("How do my report's margins compare with Infosys?")
    assert ready('Hii')
    assert not ready('What are the key risks in the report?')


def test_renamed_company_note_reaches_the_composer():
    prompt = chat_agent.compose_prompt("What is Zomato's share price?", chat_agent.AgentResult())
    assert 'former or brand name of Eternal' in prompt
    assert 'NOT DISCLOSED' in chat_agent.COMPOSER_RULES and 'Do not use audit labels' in chat_agent.COMPOSER_RULES


def test_domain_gate_allows_everyday_investing_words():
    from app.services.guardrails.financial import FinancialGuardrails
    g = FinancialGuardrails
    for text in ('how does a sip work', 'what is investment', 'best index funds for beginners', 'should i get term insurance'):
        assert g.finance_words.search(text), text
    assert not g.finance_words.search('gossip about cats')


def test_off_topic_web_pages_are_dropped():
    from app.data.open_web import off_topic
    assert off_topic('Daily Horoscope: Aries, Taurus...', 'https://example.com/astro/today')
    assert off_topic('Today', 'https://example.com/rashifal-11-november-2026')
    assert not off_topic('Infosys Q2 results: profit rises', 'https://example.com/markets/infosys-q2')


def test_singular_report_reference_means_the_open_own_report():
    # Live eval: "What are the key risks in the report?" with Northwind open went general 2 of 3 runs.
    import app.services.orchestrator_service as orch
    own = {"mine"}
    assert orch._means_open_report("What are the key risks in the report?", "mine", own)
    assert orch._means_open_report("How do my report's margins compare with Infosys?", "mine", own)
    assert not orch._means_open_report("Compare these reports", "mine", own)          # plural: not one open report
    assert not orch._means_open_report("What is investment?", "mine", own)            # no reference
    assert not orch._means_open_report("Summarise the report", "shared-demo", own)    # open file is not the user's
    assert not orch._means_open_report("Summarise the report", None, own)


def test_plain_ticker_with_a_stock_cue_gets_live_data():
    # Live run: "ups and downs of TMPV shares" went general (TMPV is not in the curated list).
    from app.services.chat_agent import listed_tickers, live_fallback_calls
    calls = live_fallback_calls("Show me the chart that explains the ups and downs of TMPV shares")
    assert [c.tool for c in calls] == ["market_data"] and ("TMPV" in calls[0].query or "Tata Motors" in calls[0].query)
    for text in ("What is the EMI on a home loan?", "How does the RBI repo rate affect SIP returns?", "What is NAV?",
                 "Explain EBITDA growth", "TMPV"):
        assert listed_tickers(text) == []


def test_ticker_quote_is_added_to_any_plan():
    from app.services.chat_agent import PlanCall, finalize_calls
    out = finalize_calls("Show me the chart that explains the ups and downs of TMPV shares",
                         [PlanCall(tool="web_search", query="TMPV shares", recency="month")], [])
    assert [c.tool for c in out] == ["market_data", "web_search"] and ("TMPV" in out[0].query or "Tata Motors" in out[0].query)


def test_named_fund_scheme_always_gets_amfi_data():
    # Live run: "Is Parag Parikh Flexi Cap a good fund?" was answered from news only (no fund card).
    from app.services.chat_agent import PlanCall, finalize_calls
    web = lambda q: [PlanCall(tool="web_search", query=q, recency="month")]
    q = "Is Parag Parikh Flexi Cap a good fund?"
    assert [c.tool for c in finalize_calls(q, web(q), [])] == ["fund_data", "web_search"]
    assert finalize_calls(q, [], []) == []                          # a general answer stays general
    q = "What is a mutual fund?"
    assert [c.tool for c in finalize_calls(q, web(q), [])] == ["web_search"]
    q = "Evaluate the Global Growth Fund"                         # a sample portfolio, not a scheme
    assert all(c.tool != "fund_data" for c in finalize_calls(q, web(q), []))


def test_current_policy_rates_use_dated_web_search_not_the_quote_tool():
    # Live eval 2026-11-12: "What is the current RBI repo rate?" went to market_data and asked "shall I fetch it?".
    from app.services.chat_agent import PlanCall, finalize_calls
    out = finalize_calls("What is the current RBI repo rate?", [PlanCall(tool="market_data", query="RBI repo rate")], [])
    assert [c.tool for c in out] == ["web_search"] and out[0].recency == "month"
    assert finalize_calls("What is a repo rate?", [], []) == []          # a concept stays an explanation
