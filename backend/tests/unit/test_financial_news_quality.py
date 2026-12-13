"""Public narrative identity/dates and conversation isolation; no live searches."""
from datetime import date
from copy import deepcopy
from app.data.news_quality import article_identity,publication_status,issuer_excerpt
from app.services.financial_explanations import explain_concept,news_followup,direct_portfolio_query
from app.services.financial_explanations import saved_source_scope_notice


def test_tracking_dedup_preserves_meaningful_query_identity():
    assert article_identity('https://example.com/story?utm_source=x&id=1')==article_identity('https://example.com/story?id=1#fragment')
    assert article_identity('https://example.com/story?id=1')!=article_identity('https://example.com/story?id=2')


def test_publisher_dates_never_inferred_from_search_or_retrieval():
    today=date(2026,10,25)
    assert publication_status(None,today=today)['recency']=='unverified'
    assert publication_status('not a date',today=today)['recency']=='unverified'
    assert publication_status('2026-10-26T00:00:00Z',today=today)['recency']=='future_metadata'
    assert publication_status('2025-10-25',today=today)['recency']=='older_context'
    assert publication_status('2026-10-23T10:00:00+05:30',today=today)['age_days']==2


def test_issuer_specific_sentence_wins_over_multi_company_intro():
    text='Investors watch Tata Power, Senco Gold and other firms after order wins, earnings and results. Tata Power : The company announced a floating solar partnership in India. Senco Gold : Revenue increased.'
    assert issuer_excerpt('TATAPOWER','Tata Power',{'excerpt':text}).startswith('Tata Power :')


def test_news_risk_followup_retains_actual_sources_without_new_search():
    report={'conclusion':'News','news':[{'symbol':'SUZLON','symbols':['SUZLON'],'title':'Dated results announcement','url':'https://www.suzlon.com/fixture','publication_date':'2026-10-23'}],'sources':[{'url':'https://www.suzlon.com/fixture'}]}
    turn={'role':'assistant','payload':{'audit':{'research_kind':'news','scope_mode':'AUTO','public_symbols':['SUZLON']},'financial_report':report}}
    r=news_followup('How could those announcements affect its risks?',[turn])
    assert r['financial_report']['news']==report['news'] and 'No new search' in r['financial_report']['conclusion']
    private=deepcopy(turn);private['payload']['audit']['scope_mode']='CURRENT'
    assert news_followup('Explain the risks',[private]) is None
    assert news_followup('Explain financial risks for Tata Power',[turn]) is None
    summary=deepcopy(turn);summary['payload']['audit']['research_kind']='company-summary'
    assert news_followup('How could those announcements affect its risks?',[summary])['financial_report']['news']==report['news']


def test_concept_definitions_do_not_replace_company_specific_calculations():
    assert 'fifth percentile' in explain_concept('What is historical value at risk?')
    assert explain_concept('What is its value at risk?') is None
    assert explain_concept('Explain Suzlon value at risk') is None
    assert direct_portfolio_query('Analyze historical portfolio risk for 50% Suzlon Energy and 50% Tata Power')['assumptions']['weights']=={'SUZLON':50,'TATAPOWER':50}
    assert direct_portfolio_query('Recommend investing 50% Suzlon Energy and 50% Tata Power') is None


def test_reopened_public_analysis_cannot_be_rewritten_into_restricted_report_facts():
    turns=[{'role':'assistant','content':'Source-backed public figures','payload':{'audit':{'scope_mode':'AUTO','public_symbols':['SUZLON']}}}]
    for mode in ('CURRENT','COMPARE','ALL'):
        assert 'Choose Smart Context' in saved_source_scope_notice('How could those announcements affect its risks?',turns,mode)
    assert saved_source_scope_notice('Explain its risks',turns,'AUTO') is None
    assert saved_source_scope_notice('Explain risks in the selected report',turns,'CURRENT') is None
    turns[0]['payload']['audit']['scope_mode']='CURRENT'
    assert saved_source_scope_notice('Explain its risks',turns,'CURRENT') is None
