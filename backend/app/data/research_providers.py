"""Bounded public discovery transports; publisher verification lives in web_research.

No provider-generated answer/text becomes evidence. No prompt, document, owner,
credential or raw error response is written to the local operational usage ledger.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math
import re
import threading
import time
import uuid

import httpx
from app.core.settings import PROJECT_ROOT, settings

_LOCK=threading.RLock()
_REQUESTS={}
_CIRCUITS={}
LEDGER=PROJECT_ROOT/'.findoc/research/provider-usage.jsonl'


def offline_usage(provider,status,elapsed,data=None,error_type=None):
    """Explicit transport-fixture receipt: no ledger write or remote trace."""
    return {'provider':provider,'http_status':status,'provider_requests':0,
        'elapsed_ms':round(elapsed*1000,1),'request_id':None,
        'provider_reported_estimated_cost_usd':0,'tavily_basic_credits':0,
        'execution_tier':'offline_fixture','billing_basis':'Offline fixture; no provider request'}


def usage_summary():
    """Local operations read model; later revisions supersede the same event ID."""
    events={}
    if LEDGER.exists():
        with LEDGER.open(encoding='utf-8') as stream:
            for line in stream:
                try:
                    row=json.loads(line)
                    if row.get('event_id'):events[row['event_id']]=row
                except (ValueError,AttributeError):continue
    return {provider:{'provider_requests':sum(r.get('provider_requests',0) for r in events.values() if r.get('provider')==provider),
        'provider_reported_estimated_cost_usd':sum(r.get('provider_reported_estimated_cost_usd') or 0 for r in events.values() if r.get('provider')==provider),
        'unpriced_requests':sum(r.get('provider_requests',0) for r in events.values() if r.get('provider')==provider and r.get('provider_reported_estimated_cost_usd') is None),
        'tavily_basic_credits':sum(r.get('tavily_basic_credits') or 0 for r in events.values() if r.get('provider')==provider)} for provider in ('Exa','Tavily')}


def _amount(value):
    return float(value) if type(value) in (int,float) and math.isfinite(value) and value>=0 else None


def _record(provider,status,elapsed,data=None,error_type=None):
    data=data if isinstance(data,dict) else {}
    cost=data.get('costDollars')
    estimate=_amount(cost.get('total')) if isinstance(cost,dict) else None
    request_id=data.get('requestId') or data.get('request_id')
    request_id=request_id if isinstance(request_id,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',request_id) else None
    row={'event_id':uuid.uuid4().hex,'timestamp':datetime.now(timezone.utc).isoformat(),
        'execution_tier':'live_provider',
        'provider':provider,'http_status':status,'provider_requests':1,
        'elapsed_ms':round(elapsed*1000,1),'request_id':request_id,
        'provider_reported_estimated_cost_usd':estimate,
        'billing_basis':'Provider cost estimate; invoice not verified' if estimate is not None else 'Dollar charge not reported; not assumed zero',
        'tavily_basic_credits':1 if provider=='Tavily' and status==200 else None,
        'error_type':error_type}
    try:
        from app.services.langfuse_service import start_trace
        trace=start_trace('research.provider_usage',metadata=row)
        row['trace_id']=trace.trace_id
        row['trace_export_attempted']=trace.span is not None
        trace.end()
    except Exception:row['trace_export_attempted']=False
    # Accounting is append-only and best effort; telemetry failure must not stop research.
    try:
        with _LOCK:
            LEDGER.parent.mkdir(parents=True,exist_ok=True)
            with LEDGER.open('a',encoding='utf-8') as stream:stream.write(json.dumps(row)+'\n')
        row['ledger_recorded']=True
    except OSError:row['ledger_recorded']=False
    return row


from app.services.performance import timed

@timed('provider_discovery')
def discover(provider,plan):
    """One HTTP request, no retries, no paid synthesis or content endpoints."""
    key=settings.exa_api_key if provider=='Exa' else settings.tavily_api_key
    if not key:return {'attempted':False,'provider_accepted':False,'results':[],
        'reason':provider+' is not configured.','usage':[]}
    with _LOCK:
        now=time.perf_counter()
        requests=_REQUESTS.setdefault(provider,[])
        requests[:]=[stamp for stamp in requests if now-stamp<60]
        # Per process and provider; raise PROVIDER_REQUESTS_PER_MINUTE with your provider plan.
        if _CIRCUITS.get(provider,0)>now or len(requests)>=settings.provider_requests_per_minute:
            return {'attempted':False,'provider_accepted':False,'results':[],'usage':[],
                'reason':provider+' local quota/cooldown reached; retry after one minute.'}
        requests.append(now)
    if provider=='Exa':
        days={'week':7,'month':31,'year':366}[plan['time_range']]
        payload={'query':plan['query'],'type':'auto','numResults':5,
            'includeDomains':plan['include_domains'],
            'startPublishedDate':(datetime.now(timezone.utc)-timedelta(days=days)).isoformat(),
            'endPublishedDate':datetime.now(timezone.utc).isoformat()}
        # Full source contents are fetched and verified locally, never accepted
        # from provider snippets. Search is retrieval, not an alternative LLM.
        url='https://api.exa.ai/search';headers={'x-api-key':key}
    else:
        payload={'api_key':key,'query':plan['query'],'max_results':5,'topic':plan['topic'],
            'time_range':plan['time_range'],'include_domains':plan['include_domains'],
            'search_depth':'basic','include_answer':False,'include_raw_content':False}
        url='https://api.tavily.com/search';headers={}
    started=time.perf_counter();status=None;data={};error=None
    try:
        raw=bytearray();deadline=time.monotonic()+12
        with httpx.Client(timeout=httpx.Timeout(8,connect=3),follow_redirects=False) as client:
            with client.stream('POST',url,json=payload,headers=headers) as response:
                status=response.status_code
                if status==200:
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw)>1024*1024 or time.monotonic()>deadline:raise ValueError('Discovery budget exceeded')
                    data=json.loads(raw)
                    if not isinstance(data,dict) or not isinstance(data.get('results'),list):raise ValueError('Invalid discovery schema')
        if status in (401,402,403,429):
            with _LOCK:_CIRCUITS[provider]=time.perf_counter()+60
    except Exception as exc:
        # Never return exception text, headers, response bodies or credentials.
        error=type(exc).__name__
    usage=_record(provider,status,time.perf_counter()-started,data,error)
    accepted=status==200 and not error
    results=[]
    if accepted:
        for item in data['results'][:5]:
            if isinstance(item,dict) and isinstance(item.get('url'),str):
                results.append({'url':item['url'],'title':str(item.get('title',''))[:240],
                    'published_date':item.get('publishedDate') if provider=='Exa' else item.get('published_date')})
    return {'attempted':True,'provider_accepted':accepted,'http_status':status,
        'results':results,'usage':[usage],'request_id':usage['request_id'],
        'provider_latency_ms':usage['elapsed_ms'],'search_result_count':len(results),
        'error_type':error,'reason':None if accepted else provider+' discovery unavailable; HTTP '+str(status)+'. Provider details and credentials were withheld.'}


def research_search(symbol,kind,mode):
    """At most one request to each configured provider, with shared verification."""
    from app.data.web_research import _search_company
    if mode not in ('auto','tavily','exa','hybrid'):raise ValueError('Unknown research provider')
    route=settings.web_research_provider if mode=='auto' else mode
    # Explicit provider-only requests are useful for honest provider benchmarks.
    providers=['Exa'] if route=='exa' else ['Tavily','Exa'] if route=='hybrid' or mode=='auto' else ['Tavily']
    if mode=='auto' and route=='exa':providers=['Exa','Tavily']
    results=[];verified_pages={}
    for provider in providers:
        if results and route!='hybrid' and results[-1].get('available'):break
        if results and not (settings.exa_api_key if provider=='Exa' else settings.tavily_api_key):continue
        response=_search_company(symbol,kind) if provider=='Tavily' else _search_company(symbol,kind,provider=provider,verified_pages=verified_pages)
        response={'provider':provider,**response}
        results.append(response)
        from app.data.news_quality import article_identity
        verified_pages.update({article_identity(s['url']):s for s in response.get('sources',[])})
    result=deepcopy(results[-1]);sources=[];seen=set()
    from app.data.news_quality import article_identity
    for response in results:
        for source in response.get('sources',[]):
            identity=article_identity(source['url'])
            if identity not in seen:seen.add(identity);sources.append(source)
    result.update(sources=sources,available=bool(sources),
        provider=' + '.join(dict.fromkeys(r['provider'] for r in results)),
        attempted=any(r.get('attempted') for r in results),
        provider_accepted=any(r.get('provider_accepted') for r in results),
        usage=[u for r in results for u in r.get('usage',[])],
        provider_attempts=[{k:r.get(k) for k in ('provider','available','attempted','http_status','reason','search_plan','source_attempts','candidates')} for r in results],
        original_sources_retrieved=len(sources),fallback_used=len(results)>1 and route!='hybrid',
        research_mode=mode)
    if sources:result.pop('reason',None)
    return result
