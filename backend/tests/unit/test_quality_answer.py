"""Financial answer contracts independent of the protected benchmark holdout."""
from copy import deepcopy
from app.investment.report import FinancialReport,EvidenceAssessment,render_report
from app.finance.statement_analysis import statement_analysis
from app.services.financial_intelligence import question_answer,contextual_research_symbols
from app.services.news_intent import news_intent


def report():
    rows=[{'entity':entity,'documentId':entity,'metricId':metric,'period':f'FY{year}',
        'value':value,'unit':'EUR million','scope':'consolidated','definition':metric,'status':'reported',
        'evidence':[{'documentId':entity,'page':page}]} for entity,factor in [('Alpha',1),('Beta',2)]
        for year,base in [(2024,100),(2025,120)] for metric,value,page in
        [('Total Revenue',base*factor,2),('Net Income',base*.1*factor,3),('Operating Cash Flow',base*.12*factor,4)]]
    ratios=statement_analysis({'records':rows})
    return render_report(FinancialReport(conclusion='Generic old conclusion',assessment=EvidenceAssessment(execution='verified',evidence='sufficient_for_scoped_research')),
        [('research','company_fundamentals',{'records':rows,'skill_results':[{'skill_id':'statement-ratios','available':True,'output':ratios}]})])


def test_short_lookup_retains_named_entity_requested_period_value_unit_and_source():
    answer=question_answer('What was Alpha revenue in FY2024?',report())
    assert '100 EUR million' in answer and 'FY2024' in answer and '[P' in answer
    assert 'Beta' not in answer and 'growth' not in answer.lower()


def test_comparison_answers_the_metric_instead_of_a_generic_growth_template():
    answer=question_answer('Compare Alpha and Beta FY2025 net income.',report())
    assert '12 EUR million' in answer and '24 EUR million' in answer
    assert 'FY2025' in answer and answer.count('[P')==2


def test_ratio_has_actual_formula_inputs_and_does_not_compute_in_presentation():
    r=report();before=deepcopy(r)
    answer=question_answer('Calculate Alpha FY2025 net profit margin using the source inputs.',r)
    assert '10.00 %' in answer and 'Derived' in answer and 'Formula:' in answer
    assert 'Net Income 12' in answer and 'Total Revenue 120' in answer
    assert r==before


def test_missing_metric_is_unverified_not_absent_or_filled_from_another_company():
    answer=question_answer('What was Alpha EPS in FY2025?',report())
    assert 'not extracted/verified' in answer and 'not proof' in answer
    assert 'Beta' not in answer


def test_growth_displays_both_source_periods_and_two_decimal_percentage():
    answer=question_answer('Compare Alpha and Beta revenue growth from FY2024 to FY2025.',report())
    assert 'FY2024 to FY2025' in answer and '20.00 %' in answer


def test_financial_report_does_not_fabricate_a_causal_story():
    answer=question_answer('Why did Alpha profitability change?',report())
    assert 'do not establish its causes' in answer
    assert 'pricing caused' not in answer.lower()


def test_comparison_pronoun_preserves_owned_prior_company():
    prior=[{'role':'assistant','payload':{'audit':{'scope_mode':'AUTO','public_symbols':['SUZLON']}}}]
    assert contextual_research_symbols('How does that compare with Tata Power?',prior)==['SUZLON','TATAPOWER']


def test_live_profitability_followup_keeps_public_scope_without_a_pronoun():
    prior=[{'role':'assistant','payload':{'audit':{'scope_mode':'AUTO','public_symbols':['SUZLON']}}}]
    assert contextual_research_symbols('What caused the change in profitability?',prior)==['SUZLON']
    prior.append({'role':'assistant','payload':{'audit':{'scope_mode':'CURRENT','document_scope':['private']}}})
    assert contextual_research_symbols('What caused the change in profitability?',prior)==[]


def test_public_statement_names_use_existing_categories_and_exclude_market_identity():
    r=report()
    for row in r['kpis']:
        if row['metric']=='Total Revenue':row['metric']='Revenue from Operations'
        if row['metric']=='Net Income':row['metric']='Net Profit including non-controlling interests'
    r['kpis'].append({'entity':'Alpha shares','metric':'Weekly adjusted close','period':'2026-10-27','scope':'market_reference','value':77,'unit':'EUR','evidence':[]})
    answer=question_answer('Analyze Alpha.',r)
    assert 'Revenue from Operations' in answer and 'Net Profit including non-controlling interests' in answer
    assert 'FY2025' in answer and 'FY2024 /' not in answer
    assert 'Alpha shares' not in answer and '77 EUR' not in answer


def test_live_comparison_preserves_the_owned_metric_without_copying_remote_text():
    from app.services.financial_intelligence import contextual_research_query
    prior=[{'role':'assistant','payload':{'audit':{'scope_mode':'AUTO','public_symbols':['SUZLON'],
        'original_query':'What caused the change in profitability?'}}}]
    assert contextual_research_query('How does that compare with Tata Power?',prior).endswith('(profitability comparison)')
    assert contextual_research_query('Compare Tata Power revenue.',prior)=='Compare Tata Power revenue.'
    prior[-1]['payload']['audit']['scope_mode']='CURRENT'
    assert contextual_research_query('How does that compare with Tata Power?',prior)=='How does that compare with Tata Power?'


def test_live_latest_developments_routes_to_both_owned_public_issuers():
    prior=[{'role':'assistant','payload':{'audit':{'scope_mode':'AUTO','public_symbols':['SUZLON','TATAPOWER']}}}]
    intent=news_intent('What are the latest developments affecting both?',prior)
    assert intent['kind']=='company' and intent['symbols']==['SUZLON','TATAPOWER']
    assert news_intent('What are the latest developments affecting both?',[]) is None
    assert news_intent('Using only the selected report, what developments affect both?',prior) is None


def test_live_comparison_answer_keeps_both_resolved_issuers_not_just_the_named_peer():
    answer=question_answer('How does that compare with Beta? (profitability comparison)',report())
    assert 'Alpha (consolidated, FY2025)' in answer and 'Beta (consolidated, FY2025)' in answer
    assert answer.count('10.00 %')==2
    assert '[P2] [P1]' in answer and '[P5] [P4]' in answer  # Both actual input pages per ratio.


def test_regional_sector_news_and_two_distinct_jio_issuers():
    intent=news_intent('Recent developments affecting Indian renewable energy stocks')
    assert intent['key']=='energy' and intent['region']=='india'
    assert news_intent('Compare Jio Platforms IPO and Jio Financial Services news')['symbols']==['JIOPLATFORMS','JIOFIN']


def test_quality_rubric_favorable_judge_cannot_override_false_numeric_or_source():
    from scripts.evaluation.quality100.rubric import calibrate
    assert all(calibrate().values())


def test_news_topic_indexes_are_discovery_not_original_articles(monkeypatch):
    from app.data import web_research as w
    import pytest
    monkeypatch.setattr(w,'safe_url',lambda url:url)
    def forbidden(*args,**kwargs):raise AssertionError('A topic index must be rejected before retrieval')
    monkeypatch.setattr(w.httpx,'Client',forbidden)
    for path in ('/topic/adani-green-energy-profit','/to%70ic/renewable-energy','/tags/global-news'):
        with pytest.raises(w.PublisherIndexError):w.original_page('https://economictimes.indiatimes.com'+path)
