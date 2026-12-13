"""A fiscal-period / reporting-metric question is about the company's results, not its price chart."""
import pytest
from app.chat import company_results, memory

STATE = {'subjects': [{'symbol': 'TATACONSUM.NS', 'kind': 'stock', 'name': 'Tata Consumer Products'}],
         'tool': 'series', 'period': None}


@pytest.mark.parametrize('q', ['How did Tata Consumer Products perform in Q1 FY27?',
                               'How did Infosys perform in FY26?', 'How did HUL perform in H1 FY26?'])
def test_fiscal_period_performance_is_a_results_question(q):
    assert not memory.resolve(q, None).get('series')
    assert company_results.asks(q)


@pytest.mark.parametrize('q', ['what about its margins?', 'and its EBITDA?', 'what about segment growth?'])
def test_reporting_metric_followup_after_a_chart_is_not_another_chart(q):
    assert not memory.resolve(q, STATE).get('series')


@pytest.mark.parametrize('q', ['How has TCS performed over the last year?', 'How did Infosys do this week?'])
def test_price_performance_questions_still_get_the_series(q):
    assert memory.resolve(q, None).get('series')


def test_period_followup_after_a_chart_still_inherits_the_series():
    assert memory.resolve('and the last 1 year?', STATE).get('series')
