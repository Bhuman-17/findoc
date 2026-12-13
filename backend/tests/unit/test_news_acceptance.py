"""Defects observed in the live public benchmark, reproduced without networking."""
import pytest
from app.data.news_quality import is_static_quote_page


@pytest.mark.parametrize('title,excluded',[
    ('Example Financial Services Share Price',True),
    ('Example stock price today',True),
    ('Example share price falls after quarterly earnings',False),
    ('Earnings lift Example share price',False),
    ('Example announces a dividend after results',False),
])
def test_quote_landing_pages_are_not_financial_news(title,excluded):
    assert is_static_quote_page(title) is excluded


def test_retrieved_static_quote_is_excluded_even_with_publisher_date(monkeypatch):
    from app.data import web_research as web,research_providers as providers
    url='https://www.motilaloswal.com/fixture'
    monkeypatch.setattr(providers,'discover',lambda *a:{'provider_accepted':True,'results':[{'url':url}],
        'usage':[],'provider_latency_ms':1})
    monkeypatch.setattr(web,'original_page',lambda *a:{'url':url,'title':'Motilal Oswal Financial Services Share Price',
        'excerpt':'Motilal Oswal quote information','publication_date':'2026-11-07'})
    result=web._search_company('MOTILALOFS',provider='Exa')
    assert not result['available'] and result['sources']==[]
    assert result['source_attempts'][0]['reason_code']=='static_quote_page_not_news'
