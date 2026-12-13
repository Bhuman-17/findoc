"""Phase 3: scoring for the Ask FinDoc gold set (offline, no model calls)."""
from app.services.evaluation import chat_eval


def test_gold_set_is_well_formed():
    gold = chat_eval.load_gold()
    ids = [c['id'] for c in gold['cases']]
    assert len(ids) == len(set(ids)) >= 25
    routes = {'general', 'research', 'documents', 'board', 'fast_lane', 'guardrail', 'any'}
    for case in gold['cases']:
        assert case['route'] in routes, case['id']
        assert not case.get('after') or case['after'] in ids


def test_route_mapping_from_payloads():
    assert chat_eval.route_of({'route': 'GUARDRAIL', 'audit': {}}) == 'guardrail'
    assert chat_eval.route_of({'route': 'CHAT', 'audit': {'next_action': 'investment_board'}}) == 'board'
    assert chat_eval.route_of({'route': 'HYBRID', 'audit': {'front_door': {'route': 'research'}}}) == 'research'
    assert chat_eval.route_of({'route': 'MCP', 'audit': {}}) == 'fast_lane'
    assert chat_eval.route_of({'route': 'RAG', 'audit': {'document_scope': ['A']}}) == 'documents'


def test_scoring_catches_wrong_route_missing_tool_labels_and_slowness():
    case = {'id': 'quote-2', 'route': 'research', 'tools_all': ['market_data'], 'min_tool_calls': {'market_data': 2}, 'latency_budget_s': 10}
    good = {'id': 'quote-2', 'route': 'research', 'tools': ['market_data', 'market_data'], 'answer': 'HDFC 808 [M1], ICICI 1402 [M2]', 'latency_s': 7.2}
    bad = {'id': 'quote-2', 'route': 'research', 'tools': ['market_data'], 'answer': 'ICICI Bank: NOT DISCLOSED', 'latency_s': 14.0}
    defaults = {'forbid_phrases': ['NOT DISCLOSED']}
    assert chat_eval.score_case(case, good, defaults)['passed']
    out = chat_eval.score_case(case, bad, defaults)
    assert not out['passed'] and not out['checks']['min:market_data>=2'] and not out['checks']['plain_language'] and not out['checks']['latency']


def test_errors_fail_the_case():
    out = chat_eval.score_case({'id': 'x', 'route': 'general'}, {'id': 'x', 'error': 'TimeoutError'})
    assert out['passed'] is False and out['checks'] == {'no_error': False}


def test_summary_and_markdown():
    gold = {'version': 't', 'defaults': {}, 'cases': [{'id': 'a', 'route': 'general'}, {'id': 'b', 'route': 'research', 'tools_all': ['web_search']}]}
    records = [{'id': 'a', 'route': 'general', 'tools': [], 'answer': 'Hi', 'latency_s': 2.0},
               {'id': 'b', 'route': 'general', 'tools': [], 'answer': 'x', 'latency_s': 4.0, 'critic': {'revised': True}}]
    s = chat_eval.summarize(gold, records)
    assert s['passed'] == 1 and s['route_accuracy'] == 0.5 and s['latency_median_s'] == 3.0 and s['critic_revisions'] == 1
    assert '| b | FAIL |' in chat_eval.markdown(s)


def test_offline_smoke_routes_the_deterministic_cases():
    by_id = {r['id']: r for r in chat_eval.offline_records()}
    assert by_id['greet-1']['route'] == 'general' and by_id['fast-1']['route'] == 'fast_lane'
    assert by_id['news-2']['route'] == 'research' and 'web_search' in by_id['news-2']['tools']
    assert 'market_data' in by_id['quote-2']['tools'] and by_id['quote-2']['tools'].count('market_data') == 2
