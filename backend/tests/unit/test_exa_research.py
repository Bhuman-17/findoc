"""Provider execution, fallback and billing boundaries; no external calls."""
from datetime import datetime,timezone
import json
import pytest
from app.data import research_providers as providers,web_research as web
from app.core.settings import settings

REAL_RECORD=providers._record
URL='https://www.ecb.europa.eu/press/blog/financial-markets.html'


def transport(monkeypatch,*,exa_status=200,tavily_status=200,urls=None):
    calls=[];pages=[]
    monkeypatch.setattr(settings,'exa_api_key','offline-exa-secret')
    monkeypatch.setattr(settings,'tavily_api_key','offline-tavily-secret')
    monkeypatch.setattr(web,'_CACHE',{});monkeypatch.setattr(web,'_REQUESTS',[])
    class Response:
        def __init__(self,status):self.status_code=status
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def iter_bytes(self):yield json.dumps({'results':[{'url':u,'title':'Global inflation and financial markets'} for u in (urls or [URL])],
            'costDollars':{'total':.007},'requestId':'fixture-request-id'}).encode()
    class Client:
        def __init__(self,**kw):assert not kw['follow_redirects']
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def stream(self,method,url,**kw):
            calls.append((url,kw));assert method=='POST'
            return Response(exa_status if 'exa.ai' in url else tavily_status)
    monkeypatch.setattr(providers.httpx,'Client',Client)
    def page(url):
        pages.append(url)
        return {'url':url,'title':'Global inflation and financial markets','excerpt':'Global central banks assess inflation and financing costs.',
            'publication_date':datetime.now(timezone.utc).isoformat(),'publisher':'www.ecb.europa.eu'}
    monkeypatch.setattr(web,'original_page',page)
    return calls,pages


def test_exa_real_transport_shape_is_public_bounded_and_verified(monkeypatch):
    calls,pages=transport(monkeypatch)
    r=web.search_company('global','topic',provider='exa')
    assert r['available'] and r['provider']=='Exa' and len(pages)==1
    url,sent=calls[0]
    assert url=='https://api.exa.ai/search' and sent['headers']['x-api-key']=='offline-exa-secret'
    assert sent['json']['type']=='auto' and sent['json']['numResults']==5
    assert 'startPublishedDate' in sent['json'] and 'endPublishedDate' in sent['json']
    assert 'contents' not in sent['json'] and 'outputSchema' not in sent['json']
    assert r['sources'][0]['discovery_provider']=='Exa'
    assert not any(key in json.dumps(r) for key in ('offline-exa-secret','offline-tavily-secret'))


def test_cache_hit_has_zero_new_usage_and_cannot_poison_cached_sources(monkeypatch):
    calls,_=transport(monkeypatch)
    first=web.search_company('global','topic',provider='exa')
    hit=web.search_company('global','topic',provider='exa')
    assert len(calls)==1 and hit['cache_hit'] and not hit['provider_request_made']
    assert hit['usage']==[] and len(hit['cached_usage'])==1
    hit['sources'][0]['title']='Modified browser copy'
    assert web.search_company('global','topic',provider='exa')['sources'][0]['title']==first['sources'][0]['title']


def test_auto_falls_back_after_tavily_429_without_retries(monkeypatch):
    calls,_=transport(monkeypatch,tavily_status=429)
    r=web.search_company('global','topic')
    assert r['available'] and r['fallback_used']
    assert [a['http_status'] for a in r['provider_attempts']]==[429,200]
    assert len(calls)==2 and len(r['usage'])==2


def test_automatic_exa_primary_can_fall_back_to_tavily(monkeypatch):
    calls,_=transport(monkeypatch,exa_status=402)
    monkeypatch.setattr(settings,'web_research_provider','exa')
    r=web.search_company('global','topic')
    assert r['available'] and r['fallback_used'] and r['sources'][0]['discovery_provider']=='Tavily'
    assert len(calls)==2


def test_explicit_exa_only_does_not_spend_tavily_credits(monkeypatch):
    calls,_=transport(monkeypatch,exa_status=401)
    r=web.search_company('global','topic',provider='exa')
    assert not r['available'] and len(calls)==1 and not r['fallback_used']
    # A circuit prevents another denied billable attempt, even with cache bypass.
    again=web.search_company('global','topic',provider='exa',fresh=True)
    assert not again['attempted'] and len(calls)==1


def test_hybrid_deduplicates_before_second_publisher_fetch(monkeypatch):
    calls,pages=transport(monkeypatch)
    r=web.search_company('global','topic',provider='hybrid')
    assert len(calls)==2 and len(pages)==1 and len(r['sources'])==1 and len(r['usage'])==2


@pytest.mark.parametrize('url',['http://127.0.0.1/private','https://www.ecb.europa.eu.attacker.example/financial','https://www.ecb.europa.eu/press/blog/financial?api_key=private'])
def test_exa_cannot_bypass_unsafe_url_policy(monkeypatch,url):
    calls,pages=transport(monkeypatch,urls=[url])
    r=web.search_company('global','topic',provider='exa')
    assert len(calls)==1 and not pages and not r['available']


def test_exa_source_cannot_switch_issuer_or_promote_snippet(monkeypatch):
    calls,pages=transport(monkeypatch,urls=['https://itcportal.com/news/release.html'])
    monkeypatch.setattr(web,'original_page',lambda u:{'url':u,'title':'Different issuer','excerpt':'No company identity established.'})
    r=web.search_company('ITC',provider='exa')
    assert not r['available'] and r['provider_accepted'] and not r['sources']


def test_unknown_symbol_cannot_transmit_private_query(monkeypatch):
    calls,_=transport(monkeypatch)
    with pytest.raises(ValueError):web.search_company('confidential private report user text',provider='exa')
    assert not calls


def test_cost_record_is_append_only_numeric_and_secret_free(monkeypatch,tmp_path):
    monkeypatch.setenv('FINDOC_TELEMETRY_DISABLED','1')
    ledger=tmp_path/'usage.jsonl';monkeypatch.setattr(providers,'LEDGER',ledger)
    a=REAL_RECORD('Exa',200,.1,{'costDollars':{'total':.007},'requestId':'fixture-request'})
    b=REAL_RECORD('Exa',503,.2)
    c=REAL_RECORD('Exa',200,.1,{'costDollars':{'total':float('nan')}})
    malformed=REAL_RECORD('Exa',200,.1,['invalid provider response'])
    assert a['provider_reported_estimated_cost_usd']==.007 and b['provider_reported_estimated_cost_usd'] is None
    assert c['provider_reported_estimated_cost_usd'] is None
    assert malformed['provider_reported_estimated_cost_usd'] is None
    assert a['ledger_recorded'] and len(ledger.read_text().splitlines())==4
    assert 'invoice not verified' in a['billing_basis'].lower()


def test_direct_service_uses_exa_without_another_llm(monkeypatch):
    transport(monkeypatch)
    from app.services.news_research import public_news_report
    r=public_news_report({'kind':'topic','key':'global'},provider='exa')
    assert r['available'] and r['web_search']['provider']=='Exa'
    assert '[P1]' in r['answer'] and r['financial_report']['sources'][0]['url']==URL


def test_provider_selection_is_validated():
    from pydantic import ValidationError
    from app.schemas.api import PublicResearchRequest
    with pytest.raises(ValidationError):PublicResearchRequest(message='financial news',research_provider='private-endpoint')


def test_offline_usage_never_writes_live_ledger_and_revisions_correct_totals(monkeypatch,tmp_path):
    ledger=tmp_path/'usage.jsonl';monkeypatch.setattr(providers,'LEDGER',ledger)
    receipt=providers.offline_usage('Tavily',200,.01)
    assert receipt['provider_requests']==0 and not ledger.exists()
    first={'event_id':'fixture-event','provider':'Tavily','provider_requests':1,'tavily_basic_credits':1}
    correction={**first,**receipt,'event_id':'fixture-event'}
    ledger.write_text(json.dumps(first)+'\n'+json.dumps(correction)+'\n')
    assert providers.usage_summary()['Tavily']['provider_requests']==0
    assert providers.usage_summary()['Tavily']['tavily_basic_credits']==0


def test_exa_transport_exception_does_not_expose_credentials(monkeypatch):
    transport(monkeypatch)
    class Client:
        def __init__(self,**kw):raise RuntimeError('offline-exa-secret in a private diagnostic')
    monkeypatch.setattr(providers.httpx,'Client',Client)
    result=web.search_company('global','topic',provider='exa')
    assert not result['available'] and result['attempted']
    assert 'offline-exa-secret' not in json.dumps(result) and 'private diagnostic' not in json.dumps(result)
