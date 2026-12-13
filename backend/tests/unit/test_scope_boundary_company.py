"""Selected-only boundary: refuse only when the question clearly names a DIFFERENT company."""
import pytest
from app.services.orchestrator_service import (
    _names_other_company,
    _source_scope_limitation,
)

TCPL = 'Tata Consumer Products Limited'
COMPANIES = {'Q1': TCPL, 'Q2': 'TATA CONSUMER PRODUCTS LTD.', 'TM': 'Tata Motors Limited',
             'INFY': 'Infosys Limited', 'MS': 'Marks & Spencer plc'}


@pytest.mark.parametrize('question', [
    'Who is the Managing Director & CEO of Tata Consumer Products?',
    'How many Starbucks stores does Tata Consumer Products Ltd have?',
    'When were the TATA CONSUMER PRODUCTS LIMITED results announced?',
    'What did Tata say about Tata Sampann growth?',
    'What is consolidated turnover?',
])
def test_same_company_other_report_never_blocks_selected_report(question):
    # Q2 is another report of the same company: never "outside the boundary".
    assert _source_scope_limitation(question, ['Q1'], ['Q1', 'Q2'], 'CURRENT', COMPANIES) is None


def test_group_word_alone_does_not_name_a_different_group_company():
    # "Tata" also matches Tata Motors, but no Tata Motors-specific word is present.
    q = 'Who is the CEO of Tata Consumer Products?'
    assert _source_scope_limitation(q, ['Q1'], ['Q1', 'TM'], 'CURRENT', COMPANIES) is None


@pytest.mark.parametrize('question,named', [
    ('What is the revenue of Tata Motors?', ['TM']),
    ('Using the selected report, give Infosys profit', ['Q1', 'INFY']),
])
def test_clearly_named_different_company_is_still_refused(question, named):
    assert _source_scope_limitation(question, ['Q1'], named, 'CURRENT', COMPANIES)


def test_normalisation_of_ampersand_and_suffixes():
    assert not _names_other_company('Marks and Spencer revenue', ['Marks & Spencer plc'], ['MARKS AND SPENCER'])
    assert _names_other_company('Infosys margin', [TCPL], ['Infosys Ltd'])


def test_smart_context_and_unknown_issuers_keep_existing_rules():
    assert _source_scope_limitation('Compare Tata Motors and Infosys', ['Q1'], ['TM', 'INFY'], 'AUTO', COMPANIES) is None
    # Issuer names unknown -> conservative document-identity rule (unchanged behaviour).
    assert _source_scope_limitation('Northstar risks', ['A'], ['N'], 'CURRENT', {})


def test_model_guessed_live_route_is_answered_from_the_selected_report():
    from app.services.orchestrator_service import _document_first
    from app.services.router_service import RouteDecision
    guessed = RouteDecision('MCP', 0.86, 'store counts change frequently', by_model=True)
    assert _document_first(guessed, ['Q1']).route == 'RAG'
    # Without a report in scope the model's choice stands.
    assert _document_first(guessed, []).route == 'MCP'
    # Deterministic market rules (gold/FX/live data) keep MCP even with a report selected.
    rule = RouteDecision('MCP', 0.98, 'Question requests a live foreign-exchange conversion')
    assert _document_first(rule, ['Q1']).route == 'MCP'


def test_deterministic_fx_rule_is_not_marked_as_model_choice():
    from app.services.router_service import query_router
    d = query_router.route('Convert 100 USD to INR')
    assert d.route == 'MCP' and d.by_model is False


def test_single_selected_report_keeps_top_passages_from_distinct_pages(monkeypatch):
    """A selected report is not cut to its single best RRF passage; multi-report search keeps the floor."""
    from app.services.rag_service import RAGService
    calls = []
    svc = RAGService()
    monkeypatch.setattr(svc.retriever, 'retrieve', lambda q, **kw: calls.append(kw) or [])
    svc.retrieve('net debt', document_id='R1', owner_sub='alice')
    svc.retrieve('net debt', owner_sub='alice')
    assert calls[0].get('apply_cutoff') is False
    assert 'apply_cutoff' not in calls[1]


def test_structured_answer_is_used_only_when_it_answers_the_question():
    from app.services.orchestrator_service import _sql_answers_question as ok
    margin = [{'metric': 'Net Margin'}, {'metric': 'Total Revenue'}]
    assert not ok('How many new launches were there in the quarter?', margin, '**Net Margin is 8.20%**')
    assert not ok('Who is the Managing Director & CEO?', margin, '**Net Margin is 8.20%**')
    assert not ok('How much did coffee revenue grow?', [{'metric': 'Total Revenue'}], 'Total Revenue was Rs 4,966 Crores')
    assert not ok('What was revenue from operations and its growth?', [{'metric': 'Total Revenue'}],
                  'Cannot calculate revenue growth: compatible inputs are missing')
    assert ok('What was group net profit?', [{'metric': 'Net Income'}], 'Net Income was Rs 407 crores')
    assert ok('What was total revenue?', [{'metric': 'Total Revenue'}], 'Total Revenue was Rs 4,966 Crores')
    assert ok('What was revenue growth?', [{'metric': 'Revenue Growth'}], 'Revenue grew 18%')


def test_smart_context_research_plan_reads_the_owned_report_unless_price_or_news():
    from types import SimpleNamespace
    from app.services.chat_agent import AgentPlan, PlanCall
    from app.services.orchestrator_service import _include_owned_reports
    front = SimpleNamespace(route='research', plan=AgentPlan(calls=[PlanCall(tool='market_data', symbols=['TATACONSUM'])]))
    _include_owned_reports(front, 'Who is the Managing Director & CEO of Tata Consumer Products?')
    assert front.plan.tools == ['documents', 'market_data']
    price = SimpleNamespace(route='research', plan=AgentPlan(calls=[PlanCall(tool='market_data')]))
    _include_owned_reports(price, 'What is the share price of Tata Consumer today?')
    assert price.plan.tools == ['market_data']
