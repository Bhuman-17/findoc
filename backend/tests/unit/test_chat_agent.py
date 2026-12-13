"""Ask FinDoc manager agent and open web search. Offline: fake model, tools and network."""
import asyncio
import json
import socket
from types import SimpleNamespace as NS

import pytest

from app.core.settings import settings
from app.services import chat_agent
from app.services.chat_agent import AgentContext, AgentPlan, PlanCall
from app.data import open_web


@pytest.fixture
def model(monkeypatch):
    """Fake GPT-5.4-mini: returns queued replies and records prompts."""
    from app.services.llm_service import llm_service
    from app.services import langfuse_service as telemetry
    monkeypatch.setattr(telemetry, 'get_client', lambda: None)
    calls = []
    replies = []

    def complete(system, user, temperature=0.1, **kw):
        calls.append({'system': system, 'user': user, **kw})
        return replies.pop(0) if replies else ''
    monkeypatch.setattr(llm_service, 'complete', complete)
    monkeypatch.setattr(llm_service, 'client', object())
    return NS(calls=calls, replies=replies)


# --- planning ------------------------------------------------------------------

def test_plan_validates_tools_and_downgrades_unknown_symbols(model):
    model.replies.append(json.dumps({'calls': [
        {'tool': 'company_research', 'query': 'Reliance results', 'symbols': ['RELIANCE', 'NOTREAL']},
        {'tool': 'company_research', 'query': 'Zomato results', 'symbols': ['ZOMATO']},
        {'tool': 'documents', 'query': 'risk factors'},
        {'tool': 'web_search', 'query': 'Reliance Q2 results news', 'recency': 'week'}], 'reason': 'Needs public data'}))
    plan = chat_agent.plan('How are Reliance and Zomato doing?', document_labels=[])
    assert plan.tools == ['company_research', 'web_search', 'web_search']
    assert plan.calls[0].symbols == ['RELIANCE']
    assert plan.calls[1].query == 'Zomato results', 'unsupported symbol falls back to open web search'
    assert model.calls[0]['reasoning_effort'] == settings.chat_agent_planner_effort == 'minimal'


def test_plan_caps_tool_calls(model, monkeypatch):
    monkeypatch.setattr(settings, 'chat_agent_max_tools', 2)
    model.replies.append(json.dumps({'calls': [{'tool': 'web_search', 'query': f'q{i}'} for i in range(5)]}))
    assert len(chat_agent.plan('news', document_labels=[]).calls) == 2


@pytest.mark.parametrize('reply', ['not json', '{"calls":[{"tool":"shell","query":"rm -rf"}]}', '[]'])
def test_invalid_plans_fall_back_to_legacy_routing(model, reply):
    model.replies.append(reply)
    assert chat_agent.plan('anything', document_labels=[]) is None


def test_managed_prompt_with_braces_does_not_break_planning(model, monkeypatch):
    from app.services import prompt_contracts
    monkeypatch.setattr(prompt_contracts, 'resolve', lambda name, fallback: 'Managed {not_a_field} prompt. Symbols: {symbols}. Docs: {documents}')
    model.replies.append('{"calls":[]}')
    assert chat_agent.plan('What is EBITDA?', document_labels=['Northstar 2025']) is not None
    assert 'Docs: Northstar 2025' in model.calls[0]['system']


def test_private_document_text_is_not_in_the_planning_prompt(model):
    model.replies.append('{"calls":[]}')
    chat_agent.plan('Summarise risks', document_labels=['Northstar 2025'], history=[{'role': 'user', 'content': 'hello'}])
    assert 'Northstar 2025' in model.calls[0]['system'] and 'chunk' not in model.calls[0]['user']


def test_documents_only_plan_keeps_the_tested_legacy_path():
    docs_only = AgentPlan(calls=[PlanCall(tool='documents', query='risks'), PlanCall(tool='document_metrics', query='revenue')])
    assert not docs_only.needs_agent(has_documents=True)
    assert AgentPlan(calls=[PlanCall(tool='web_search', query='news')]).needs_agent(True)
    assert AgentPlan(calls=[]).needs_agent(False) and not AgentPlan(calls=[]).needs_agent(True)


@pytest.mark.parametrize('kwargs,expected', [
    ({'route': 'RAG', 'confidence': .93, 'has_documents': False}, True),
    ({'route': 'RAG', 'confidence': .93, 'has_documents': True}, False),
    ({'route': 'RAG', 'confidence': .70, 'has_documents': True}, True),
    ({'route': 'MCP', 'confidence': .99, 'has_documents': False}, False),
    ({'route': 'CHAT', 'confidence': .99, 'has_documents': False}, False),
    ({'route': 'RAG', 'confidence': .93, 'has_documents': False, 'scope_mode': 'CURRENT'}, False),
    ({'route': 'RAG', 'confidence': .93, 'has_documents': False, 'route_override': 'SQL'}, False),
])
def test_candidate_gate(model, monkeypatch, kwargs, expected):
    monkeypatch.setattr(settings, 'chat_agent_enabled', True)
    args = {'scope_mode': 'AUTO', 'route_override': 'AUTO', 'scope_limitation': None, **kwargs}
    assert chat_agent.is_candidate('Explain the margin trend', **args) is expected


def test_public_cues_send_document_questions_to_the_agent(model, monkeypatch):
    monkeypatch.setattr(settings, 'chat_agent_enabled', True)
    assert chat_agent.is_candidate('How does this compare with the latest sector news?', route='RAG', confidence=.93,
                                   scope_mode='AUTO', route_override='AUTO', has_documents=True, scope_limitation=None)


def test_agent_is_off_by_default_in_tests(model):
    assert settings.chat_agent_enabled is False
    assert not chat_agent.is_candidate('news today', route='RAG', confidence=.5, scope_mode='AUTO', route_override='AUTO',
                                       has_documents=False, scope_limitation=None)


# --- execution -----------------------------------------------------------------

def _ctx(**overrides):
    async def market(q):
        return {'available': True, 'source': 'Fixture market', 'answer': 'INFY 1,500 INR', 'tool': 'get_market_quote',
                'evidence': [{'metric': 'INFY quote', 'display_value': '1,500.00 INR', 'raw_value': 1500.0, 'period': '2026-11-06', 'source': 'Fixture'}]}
    base = dict(
        has_documents=True, document_labels=['Northstar 2025'],
        document_evidence=lambda q: ([{'citation_id': 'S1', 'title': 'Northstar.pdf', 'page_number': 4, 'excerpt': 'Revenue EUR 180mn', 'document_id': 'N'}], [{'chunk_uid': 'c1'}]),
        document_metrics=lambda q: [{'metric': 'Revenue', 'display_value': 'EUR 180mn', 'period': 'FY2025', 'source': 'findoc_document_metrics'}],
        market_data=market,
        company_research=lambda q, s: {'financial_report': {'conclusion': 'Official statements show growth.', 'kpis': [
            {'metric': 'Revenue', 'value': 1000.0, 'unit': 'INR crore', 'period': 'FY2025', 'evidence': [{'source': 'Annual report'}]}]}},
        web_search=lambda q, r: {'available': True, 'sources': [{'title': 'Results story', 'publisher': 'www.reuters.com', 'url': 'https://www.reuters.com/x',
                                 'excerpt': 'Net profit rose 12%.', 'publication_date': '2026-11-05', 'tier': 'major_news', 'provider': 'Tavily'}]},
    )
    base.update(overrides)
    return AgentContext(**base)


def test_execute_runs_tools_and_labels_every_source_family():
    plan = AgentPlan(calls=[PlanCall(tool=t, query='q', symbols=['INFY'] if t == 'company_research' else [])
                            for t in ('documents', 'document_metrics', 'market_data', 'company_research', 'web_search')])
    result = asyncio.run(chat_agent.execute(plan, _ctx()))
    assert [s['citation_id'] for s in result.sources] == ['S1', 'M1', 'P1', 'W1']
    assert {e['metric'] for e in result.evidence} == {'Revenue', 'INFY quote'}
    assert result.web[0]['publication_date'] == '2026-11-05' and all(t['ok'] for t in result.tool_log)


def test_tools_run_in_parallel():
    import threading, time
    barrier = threading.Barrier(2, timeout=2)

    def slow_docs(q):
        barrier.wait(); return [], []

    def slow_web(q, r):
        barrier.wait(); return {'available': False, 'reason': 'none'}
    plan = AgentPlan(calls=[PlanCall(tool='documents', query='q'), PlanCall(tool='web_search', query='q')])
    started = time.perf_counter()
    asyncio.run(chat_agent.execute(plan, _ctx(document_evidence=slow_docs, web_search=slow_web)))
    assert time.perf_counter() - started < 2, 'a sequential run would deadlock on the barrier'


def test_failing_or_slow_tools_become_limitations(monkeypatch):
    import time
    monkeypatch.setattr(settings, 'chat_agent_tool_timeout_s', 0.2)

    def boom(q, r):
        raise RuntimeError('provider down with secret token abc')

    def slow(q):
        time.sleep(1); return [], []
    plan = AgentPlan(calls=[PlanCall(tool='web_search', query='q'), PlanCall(tool='documents', query='q')])
    result = asyncio.run(chat_agent.execute(plan, _ctx(web_search=boom, document_evidence=slow)))
    assert not result.sources and len(result.notes) == 2
    assert 'timed out' in ' '.join(result.notes) and 'secret' not in json.dumps(result.tool_log)


def test_unavailable_market_data_is_not_cited():
    async def down(q):
        return {'available': False, 'evidence': [], 'answer': 'Provider unavailable'}
    result = asyncio.run(chat_agent.execute(AgentPlan(calls=[PlanCall(tool='market_data', query='share price of INFY')]), _ctx(market_data=down)))
    assert not result.sources and result.notes


# --- composing and checking ------------------------------------------------------

def test_compose_prompt_marks_sources_untrusted_and_dated():
    result = asyncio.run(chat_agent.execute(AgentPlan(calls=[PlanCall(tool='web_search', query='q')]), _ctx()))
    prompt = chat_agent.compose_prompt('Latest results?', result)
    assert '<untrusted_sources>' in prompt and 'published 2026-11-05' in prompt and '[W1]' in prompt


def test_compose_without_sources_forbids_current_numbers():
    prompt = chat_agent.compose_prompt('What is EBITDA?', chat_agent.AgentResult())
    assert 'do not state any specific current number' in prompt


def test_compose_streams_with_chat_effort(model):
    seen = []
    model.replies.append('Net profit rose 12% [W1].')
    result = asyncio.run(chat_agent.execute(AgentPlan(calls=[PlanCall(tool='web_search', query='q')]), _ctx()))
    assert chat_agent.compose('Latest results?', result, on_text=seen.append) == 'Net profit rose 12% [W1].'
    # The evidence composer has its own effort (default "minimal", 2026-11-12: mixed-1 25 s -> 12 s); the
    # deterministic critic still checks every number and label, and conversation answers keep chat effort.
    assert model.calls[-1]['on_text'] == seen.append and model.calls[-1]['reasoning_effort'] == settings.chat_agent_composer_effort


@pytest.mark.parametrize('answer,ok', [
    ('Profit rose [W1] and revenue was EUR 180mn [S1].', True),
    ('Profit rose [W1; M1].', True),
    ('Profit rose [W9].', False),
    ('Profit rose 12%.', False),
])
def test_label_check(answer, ok):
    result = asyncio.run(chat_agent.execute(AgentPlan(calls=[PlanCall(tool=t, query='q') for t in ('documents', 'market_data', 'web_search')]), _ctx()))
    assert chat_agent.check_labels(answer, result)['verified'] is ok


# --- open web ----------------------------------------------------------------------

@pytest.mark.parametrize('url', ['http://www.reuters.com/a', 'https://u:p@www.reuters.com/', 'https://www.reuters.com:8443/',
                                 'https://www.reuters.com/a?api_key=1', 'https://localhost/', 'https://intranet.local/', 'ftp://x.com'])
def test_unsafe_urls_are_rejected(url):
    with pytest.raises(open_web.UnsafeURL):
        open_web.safe_public_url(url, resolve=False)


def test_private_addresses_are_rejected(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: [(None, None, None, None, ('10.0.0.5', 443))])
    with pytest.raises(open_web.UnsafeURL):
        open_web.safe_public_url('https://looks-public.example.com/')
    with pytest.raises(open_web.UnsafeURL):
        open_web.safe_public_url('https://169.254.169.254/latest/meta-data')


def test_trust_tiers():
    assert open_web.trust_tier('www.sebi.gov.in') == 'regulator_exchange'
    assert open_web.trust_tier('www.reuters.com') == 'major_news'
    assert open_web.trust_tier('www.ril.com', {'www.ril.com'}) == 'issuer'
    assert open_web.trust_tier('random-blog.example') == 'web'


def _discover(results):
    sent = []

    def discover(provider, plan):
        sent.append((provider, dict(plan)))
        return {'provider_accepted': True, 'results': results, 'usage': [{'provider': provider}]}
    return discover, sent


def test_web_search_dedupes_ranks_by_trust_and_reads_pages(monkeypatch):
    monkeypatch.setattr(settings, 'tavily_api_key', 'fixture')
    monkeypatch.setattr(open_web, '_CACHE', {})
    discover, sent = _discover([
        {'url': 'https://blog.example.com/reliance', 'title': 'Blog'},
        {'url': 'https://www.reuters.com/reliance/', 'title': 'Reuters', 'published_date': '2026-11-04'},
        {'url': 'https://www.reuters.com/reliance', 'title': 'Reuters duplicate'},
        {'url': 'https://www.bseindia.com/filing', 'title': 'Filing'},
        {'url': 'http://insecure.example.com/', 'title': 'Insecure'}])
    read = []

    def fetch(url):
        read.append(url)
        return {'url': url, 'publisher': url.split('/')[2], 'title': 'T', 'excerpt': 'x' * 200, 'publication_date': None}
    result = open_web.web_search('Reliance quarterly results', recency='week', max_pages=2, discover=discover, fetch=fetch)
    assert [s['tier'] for s in result['sources']] == ['regulator_exchange', 'major_news']
    assert result['candidates'] == 3 and not any('insecure' in u for u in read)
    assert result['sources'][1]['publication_date'] == '2026-11-04' and result['sources'][1]['date_basis'] == 'Search provider date'
    assert sent[0][1]['query'] == 'Reliance quarterly results' and sent[0][1]['include_domains'] == []


def test_web_search_caches_and_reports_missing_provider(monkeypatch):
    monkeypatch.setattr(open_web, '_CACHE', {})
    monkeypatch.setattr(settings, 'tavily_api_key', '')
    monkeypatch.setattr(settings, 'exa_api_key', '')
    assert open_web.web_search('anything')['available'] is False
    monkeypatch.setattr(settings, 'tavily_api_key', 'fixture')
    discover, sent = _discover([{'url': 'https://www.reuters.com/a', 'title': 'A'}])
    fetch = lambda url: {'url': url, 'publisher': 'www.reuters.com', 'excerpt': 'y' * 200}
    first = open_web.web_search('Infosys guidance', discover=discover, fetch=fetch)
    second = open_web.web_search('Infosys guidance', discover=discover, fetch=fetch)
    assert first['available'] and second['cache_hit'] and len(sent) == 1


def test_parse_html_strips_scripts_and_keeps_date():
    html = b"""<html><head><title>Q2 results</title><meta property="article:published_time" content="2026-11-05T09:00:00Z">
    <script>steal()</script></head><body><nav>Menu Menu Menu Menu Menu Menu Menu Menu</nav><h1>Infosys Q2 results beat estimates</h1>
    <p>Infosys reported net profit growth of 12 percent year on year, according to the company filing.</p></body></html>"""
    page = open_web.parse_html(html, 'https://www.reuters.com/x')
    assert page['title'].startswith('Infosys Q2') and page['publication_date'].startswith('2026-11-05')
    assert 'steal' not in page['excerpt'] and 'net profit growth' in page['excerpt']


def test_fetch_page_rejects_a_redirect_to_a_private_host(monkeypatch):
    httpx = pytest.importorskip('httpx')
    monkeypatch.setattr(socket, 'getaddrinfo', lambda host, *a, **k: [(None, None, None, None,
                        ('10.1.1.1' if host == 'internal.example.com' else '93.184.216.34', 443))])

    def handler(request):
        return httpx.Response(302, headers={'location': 'https://internal.example.com/admin'})
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    with pytest.raises(open_web.UnsafeURL):
        open_web.fetch_page('https://public.example.com/story', client=client)
