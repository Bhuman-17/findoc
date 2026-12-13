"""Isolated news transports plus real Board tools/graph/checkpoints; no live calls."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import pytest
from sqlalchemy import select,func
from app.data import web_research as web
from app.investment import tools,agents
from app.investment.models import BoardRun,BoardToolCall,BoardCheckpoint
from app.investment.schemas import BoardRequest,MarketPreferences
from app.investment.report import build_report
from app.investment.summary import user_summary
from test_investment_board import board_db,drive
from test_indian_market import history


def request():
    return BoardRequest(objective='Evaluate INR 50000 in ITC for three years using recent Tavily financial news.',
        source_mode='indian_market',financial_evidence_choice='price_only',
        market_preferences=MarketPreferences(symbols=['ITC'],investment_amount=50000,horizon_months=36)).model_dump()|{'_financial_evidence_version':3}


def article():
    return {'symbol':'ITC','url':'https://itcportal.com/media-centre/press-releases/controlled-fixture.html',
        'title':'ITC controlled news fixture','publisher':'itcportal.com','publication_date':datetime.now(timezone.utc).isoformat(),
        'retrieved_at':datetime.now(timezone.utc).isoformat(),'excerpt':'Explicit controlled original-publisher narrative; not real financial news.',
        'classification':'Untrusted narrative, not financial-statement metrics.'}


def seed(db_factory):
    r=request()
    with db_factory() as db:
        db.add(BoardRun(run_id='run',owner_sub='alice',request_json=r,state_json={},status='running'));db.commit()
    return r


def test_news_is_mandatory_only_in_the_authorized_existing_market_role():
    r=request()
    assert tools.required_tools(r,'market')==['market_history','market_news']
    assert 'market_news' not in tools.required_tools(r,'fundamental')
    assert tools.required_tools(r|{'objective':'Evaluate ITC over three years'},'market')==['market_history']
    assert 'market_news' not in tools.required_tools(r|{'scope_mode':'CURRENT'},'market')
    assert 'market_news' not in tools.required_tools({'source_mode':'reports','objective':'Latest ITC news','allow_market':False},'market')


@pytest.mark.parametrize('available',[True,False])
def test_real_graph_receives_one_owned_news_snapshot_and_retains_charts_and_limits(board_db,monkeypatch,available):
    r=seed(board_db);calls=[]
    from app.finance import market_analysis
    monkeypatch.setattr(market_analysis,'weekly_history',lambda *a:history('ITC')|{'url':'https://example.invalid/controlled-weekly-history'})
    def search(symbol,**kwargs):
        calls.append((symbol,kwargs))
        return {'available':available,'attempted':True,'provider_request_made':True,'provider':'Tavily',
            'provider_accepted':available,'http_status':200 if available else 429,
            'sources':[article()] if available else [],'reason':'' if available else 'Controlled HTTP429 quota response'}
    monkeypatch.setattr(web,'search_company',search)
    state=drive(r)
    assert state['status']=='limited' and state['critique']['approved']
    assert all(f['validated'] for f in state['findings'].values())
    news=state['findings']['market']['observations']['market_news']
    assert news['provider_requests']==1 and news['available']==available
    assert calls==[('ITC',{'fresh':True})]  # Verification never searches again.
    with board_db() as db:
        assert db.scalar(select(func.count()).select_from(BoardToolCall).where(BoardToolCall.tool=='market_news'))==1
        assert db.scalar(select(func.count()).select_from(BoardCheckpoint))>=20
    report=build_report(r,state)
    assert len(report['charts'])==3 and len(report['kpis'])==1
    assert any(c['title']=='ITC - historical weekly tail returns' for c in report['charts'])
    assert len(report['tail_risk'])==1
    assert len(report['news'])==int(available) and report['news_status']['provider_requests']==1
    assert any('operating cash flow' in gap for gap in report['assessment']['material_gaps'])
    summary=user_summary(r,state,'limited')
    if available:
        assert any(s.get('source_type')=='PUBLIC_NEWS' for s in summary['sources'])
        assert 'Market News' in summary['answer']
        assert not any('market_news:' in gap for gap in report['assessment']['material_gaps'])
    else:
        assert any('market_news:' in gap for gap in report['assessment']['material_gaps'])
        assert 'could not be verified' in summary['answer']
    canonical=tools.BoardTools('alice','run',r)._invoke('market_news',{},state)
    assert canonical==news and len(calls)==1


def test_news_tool_rechecks_owner_scope_and_agent_allowlist_before_search(board_db,monkeypatch):
    r=seed(board_db)
    monkeypatch.setattr(web,'search_company',lambda *a,**k:pytest.fail('Unauthorized request reached Tavily'))
    with pytest.raises(PermissionError):tools.BoardTools('bob','run',r)._invoke('market_news',{}, {})
    with pytest.raises(PermissionError):tools.BoardTools('alice','run',r|{'scope_mode':'CURRENT'})._invoke('market_news',{}, {})
    with pytest.raises(ValueError):tools.BoardTools('alice','run',r).execute('fundamental','market_news',{})


def test_missing_or_changed_news_cannot_pass_market_verification(board_db,monkeypatch):
    from app.investment.verify import verify_task
    from types import SimpleNamespace
    r=request();history_obs={'available':False,'reason':'Controlled history gap'}
    state={'current':'market','tasks':{'market':{'status':'checking','dependencies':[]}},
        'findings':{'market':{'observations':{'market_history':history_obs},'validated':False}}}
    monkeypatch.setattr('app.investment.verify.event',lambda *a,**k:None)
    mock=SimpleNamespace(_invoke=lambda name,*a:history_obs if name=='market_history' else {'available':False})
    result=verify_task(state,mock,r,'alice','run')
    assert result['status']=='correcting' and any('not executed' in s for s in result['issues'])
    state['findings']['market']['observations']['market_news']={'available':True,'sources':[article()]}
    result=verify_task(state,mock,r,'alice','run')
    assert result['status']=='correcting' and any('owned source snapshot' in s for s in result['issues'])


def test_missing_stale_and_undated_news_stay_material_even_with_other_verified_evidence():
    from test_financial_research_report import checked
    s=checked();r=request();s['request']=r
    missing=build_report(r,s)
    assert any('news was not attempted' in gap for gap in missing['assessment']['material_gaps'])
    item=article();item['publication_date']='2020-01-01'
    s['findings']['market']['observations']['market_news']={'available':True,'sources':[item]}
    for date in ('2020-01-01',None,'2099-01-01'):
        item['publication_date']=date
        report=build_report(r,s)
        assert any('past thirty-one days' in gap for gap in report['assessment']['material_gaps'])
        assert report['news'] and not any(k['metric']=='ITC controlled news fixture' for k in report['kpis'])


def test_forced_new_run_search_bypasses_short_cache_but_honors_quota(monkeypatch):
    monkeypatch.setattr(web.settings,'tavily_api_key','private-controlled-key')
    monkeypatch.setattr(web,'_CACHE',{});monkeypatch.setattr(web,'_REQUESTS',[])
    calls=[]
    def search(*a):calls.append(a);return {'available':True,'attempted':True,'sources':[article()]}
    monkeypatch.setattr(web,'_search_company',search)
    assert web.search_company('ITC')['provider_request_made']
    assert not web.search_company('ITC')['provider_request_made']
    assert web.search_company('ITC',fresh=True)['provider_request_made']
    assert len(calls)==2
    monkeypatch.setattr(web,'_REQUESTS',[web.time.monotonic()]*5)
    assert not web.search_company('ITC',fresh=True)['attempted']


@pytest.mark.parametrize('status',[200,401,429])
def test_itc_search_transport_uses_canonical_public_identity_and_precise_provider_status(monkeypatch,status):
    class Response:
        status_code=status
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def iter_bytes(self):yield json.dumps({'results':[{'url':article()['url']}],'request_id':'controlled-provider-request'}).encode()
    class Client:
        def __init__(self,**kwargs):assert kwargs['follow_redirects'] is False
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def stream(self,method,url,**kwargs):
            assert method=='POST' and url=='https://api.tavily.com/search'
            args=kwargs['json'];assert 'ITC Limited ITC' in args['query'] and set(args['include_domains'])==set(web.ISSUER_HOSTS['ITC'])|web.NEWS_HOSTS
            return Response()
    monkeypatch.setattr(web.settings,'tavily_api_key','private-controlled-key')
    monkeypatch.setattr(web.httpx,'Client',Client)
    monkeypatch.setattr(web,'original_page',lambda url:article())
    result=web._search_company('ITC')
    assert result['attempted'] and result['http_status']==status
    assert result['provider_accepted']==(status==200) and result['available']==(status==200)
    assert 'private-controlled-key' not in json.dumps(result)


def test_original_article_extracts_publisher_date_and_content_without_navigation(monkeypatch):
    html=b'<html><head><script type="application/ld+json">{"datePublished":"2026-10-22"}</script></head><body><nav>Unrelated navigation</nav><h1>ITC controlled release</h1><p>Controlled original article.</p></body></html>'
    class Response:
        status_code=200;headers={'content-type':'text/html'}
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def iter_bytes(self):yield html
    class Client:
        def __init__(self,**k):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def stream(self,*a,**k):return Response()
    monkeypatch.setattr(web,'safe_url',lambda url:url);monkeypatch.setattr(web.httpx,'Client',Client)
    result=web.original_page(article()['url'])
    assert result['publisher']=='itcportal.com' and result['publication_date']=='2026-10-22'
    assert 'Controlled original article.' in result['excerpt'] and 'Unrelated navigation' not in result['excerpt']
    with pytest.raises(web.PublisherIndexError):
        web.original_page('https://economictimes.indiatimes.com/itc-ltd/stocksupdate/companyid-13554.cms')
