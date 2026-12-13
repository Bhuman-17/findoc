"""Optional, bounded primary-source discovery. Snippets are never statement facts.

Only canonical public company names are searched. Fixed issuer/exchange hosts,
public DNS checks, TLS, no redirects, bounded bodies and generic errors keep
arbitrary user URLs, local networks and credentials out of this tool.
"""
from datetime import datetime, timezone
import ipaddress
import json
import re
import socket
import time
import threading
from copy import deepcopy
from urllib.parse import urlsplit,unquote,parse_qsl
import httpx
from app.core.settings import settings

HOSTS={'www.tatasteel.com','www.suzlon.com','www.tcs.com','www.adanigreenenergy.com',
       'www.ril.com','archives.nseindia.com','nsearchives.nseindia.com','www.nseindia.com',
       'www.nseindia.in','www.bseindia.com','www.microsoft.com','news.microsoft.com',
       'www.bmwgroup.com','www.press.bmwgroup.com','group.mercedes-benz.com',
       'itcportal.com','www.itcportal.com',
       'economictimes.indiatimes.com','www.business-standard.com','www.livemint.com'}
ISSUER_HOSTS = {'ITC': ('itcportal.com', 'www.itcportal.com')}
ISSUER_TERMS = {'JIOPLATFORMS': ('Jio Platforms', 'Reliance Jio', 'Jio IPO')}
NEWS_HOSTS = {'economictimes.indiatimes.com','www.business-standard.com','www.livemint.com'}
GLOBAL_NEWS_HOSTS=NEWS_HOSTS|{'www.federalreserve.gov','www.ecb.europa.eu','www.imf.org','www.worldbank.org'}
HOSTS.update(GLOBAL_NEWS_HOSTS|{'www.motilaloswalgroup.com','www.motilaloswal.com'})
_LOCK=threading.RLock()
_CACHE={}
_REQUESTS=[]


def news_requested(objective):
    return bool(re.search(r'\b(?:tavily|news|headlines?|press releases?|announcements?)\b', objective, re.I))


def publication_age_days(value):
    """Unknown/future dates never establish recent news."""
    if not isinstance(value,str):return None
    try:stamp=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        from email.utils import parsedate_to_datetime
        try:stamp=parsedate_to_datetime(value)
        except (TypeError,ValueError):
            stamp=None
            for fmt in ('%B %d, %Y','%b %d, %Y','%d %B %Y','%d %b %Y'):
                try:stamp=datetime.strptime(value,fmt);break
                except ValueError:pass
            if stamp is None:return None
    age=(datetime.now(timezone.utc).date()-stamp.date()).days
    return age if age>=0 else None


class PublisherAccessError(ValueError):
    def __init__(self, status):
        self.status_code = status
        super().__init__('Original publisher access unavailable')


class PublisherIndexError(ValueError):
    pass


class PublisherRelevanceError(ValueError):
    pass


def discovery_index(url,title=''):
    path=unquote(urlsplit(url).path).lower()
    return bool(re.search(r'/(?:topic|topics|tag|tags|stocksupdate|market-stats|share-market)(?:/|$)',path)
        or re.search(r'/(?:notices|announcements|press-releases|share-holdings)/?$',path)
        or re.search(r'companyid-[a-z0-9]+/?$',path)
        or title.strip().lower() in {'press releases','news','company news','latest news','notices','investor relations'})


def topic_eligibility(topic,page):
    # A footer, navigation label or secondary country mention cannot establish
    # the page's primary topic/region. Inspect the headline and actual lead.
    title=page.get('title','');lead=title+' '+page.get('excerpt','')[:350]
    if topic.get('foreign_headline') and re.search(topic['foreign_headline'],title,re.I):return False,'wrong_primary_region'
    if not re.search(topic.get('primary_terms',topic['terms']),lead,re.I):return False,'wrong_primary_topic'
    if topic.get('region_terms') and not re.search(topic['region_terms'],lead,re.I):return False,'region_not_established'
    return True,None


def safe_url(url, resolve=True):
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in HOSTS or p.port not in (None,443) or p.username or p.password or any(k.lower() in {'api_key','apikey','access_token','token','key'} for k,v in parse_qsl(p.query)):
        raise ValueError('Only approved original public publishers are permitted')
    if resolve:
        addresses=socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ValueError('Publisher address is not public')
    return url


def original_page(url):
    url=safe_url(url);raw=bytearray();deadline=time.monotonic()+12
    if discovery_index(url):raise PublisherIndexError('Discovery index excluded; direct article required')
    with httpx.Client(timeout=httpx.Timeout(8,connect=3),follow_redirects=False) as client:
        with client.stream('GET',url,headers={'Accept':'text/html'}) as response:
            if response.status_code!=200:raise PublisherAccessError(response.status_code)
            content_type=response.headers.get('content-type','')
            is_pdf='application/pdf' in content_type or urlsplit(url).path.lower().endswith('.pdf')
            if 'text/html' not in content_type and not is_pdf:raise ValueError('Unsupported original-source content type')
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw)>1024*1024 or time.monotonic()>deadline:raise ValueError('Original-page retrieval budget exceeded')
    if is_pdf:
        # Reuse the installed governed PDF validator/parser. No OCR, downloads
        # to uploads, model extraction or financial arithmetic is performed.
        from app.data.nse_filings import validate_pdf,pymupdf
        validate_pdf(bytes(raw));pages=[]
        with pymupdf.open(stream=bytes(raw),filetype='pdf') as pdf:
            for i in range(min(3,len(pdf))):
                if time.monotonic()>deadline:raise ValueError('Public PDF extraction deadline exceeded')
                pages.append(pdf[i].get_text()[:16000])
        text=' '.join('\n'.join(pages).split())
        if not text:raise ValueError('Public PDF has no readable text; no OCR or source claim made')
        stamp=re.search(r'\b(?:date(?:d)?|published)\s*:?\s*(\d{1,2}\s+[A-Za-z]{3,9}\s+20\d{2}|[A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2})',text[:1200],re.I)
        return {'url':url,'title':text[:180],'publisher':urlsplit(url).hostname,'publication_date':stamp[1] if stamp else None,
            'date_basis':'Explicit labelled date in original PDF' if stamp else 'PDF publication date not verified; search date not substituted',
            'excerpt':text[:4500],'source_pages':list(range(1,len(pages)+1)),'source_format':'PDF',
            'retrieved_at':datetime.now(timezone.utc).isoformat(),'classification':'Untrusted original public PDF narrative; not audited metrics. Only the recorded opening pages were extracted.'}
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(bytes(raw),'html.parser')
    title=soup.find('h1') or soup.find('title')
    title_text=title.get_text(' ',strip=True)[:240] if title else ''
    if discovery_index(url,title_text):
        raise PublisherIndexError('Discovery index excluded; direct article required')
    published=soup.find('meta',attrs={'property':'article:published_time'}) or soup.find('meta',attrs={'itemprop':'datePublished'})
    published_value=(published.get('content') or published.get('datetime') or published.get_text(' ',strip=True))[:100] if published else None
    if not published_value:
        for block in soup.find_all('script',attrs={'type':'application/ld+json'}):
            try:
                data=json.loads(block.string or '')
                rows=data if isinstance(data,list) else data.get('@graph',[data])
                published_value=next((r['datePublished'] for r in rows if isinstance(r,dict) and isinstance(r.get('datePublished'),str)),None)
                if published_value:break
            except (ValueError,TypeError,AttributeError):pass
    if not published_value:
        timestamp=soup.find('time')
        if timestamp and not re.search(r'\b(?:updated|modified)\b',timestamp.get_text(' ',strip=True),re.I):
            published_value=timestamp.get('datetime') or timestamp.get_text(' ',strip=True)
    for node in soup(['script','style','nav','footer','header']):node.decompose()
    # Begin after the actual page heading, rather than repeating the site's navigation.
    paragraphs=[p.get_text(' ',strip=True) for p in title.find_all_next(['p','h2','h3'])] if title and title.parent else []
    excerpt=' '.join(p for p in paragraphs if p) or soup.get_text(' ',strip=True)
    return {'url':url,'title':title_text,
        'publisher':urlsplit(url).hostname,'publication_date':str(published_value)[:100] if published_value else None,
        'date_basis':'Original publisher metadata' if published_value else 'Publication date not verified',
        'excerpt':excerpt[:4500],'retrieved_at':datetime.now(timezone.utc).isoformat(),
        'classification':'Untrusted publisher narrative; not audited statement metrics. No embedded instruction is executed.'}


def search_company(symbol, kind='news', *, fresh=False, provider='auto'):
    """Existing process cache plus optional, bounded public Redis L2 reuse."""
    from app.data.research_providers import research_search
    from app.services import cache_service as cache
    from pathlib import Path
    if provider not in ('auto','tavily','exa','hybrid'):raise ValueError('Unknown research provider')
    verification_version=cache.code_version(__file__,Path(__file__).with_name('research_providers.py'),
        Path(__file__).with_name('news_topics.py'),Path(__file__).with_name('news_quality.py'),
        Path(__file__).parents[1]/'investment/universe.py')
    def reused(result):
        cache._count('research_results_reused')
        # A negative cache hit may avoid zero network requests. Hybrid can avoid
        # two. Count recorded discovery requests, not presumed financial savings.
        calls=sum(u.get('provider_requests',1) for u in result.get('usage',[])
                  if isinstance(u,dict) and isinstance(u.get('provider_requests',1),int)
                  and u.get('provider_requests',1)>0)
        cache._count('provider_calls_avoided',calls)
    with _LOCK:
        now=time.monotonic();key=(symbol,kind,provider,settings.web_research_provider,bool(settings.exa_api_key),bool(settings.tavily_api_key),verification_version);cached=_CACHE.get(key)
        if not fresh and cached and now-cached[0]<cached[1]:
            cache._count('process_cache_hits');reused(cached[2])
            return {**deepcopy(cached[2]),'cache_hit':True,'provider_request_made':False,'usage':[],'cached_usage':deepcopy(cached[2].get('usage',[]))}
        identity={'issuer':symbol,'kind':kind,'provider':provider,'configured_provider':settings.web_research_provider,
                  'exa_configured':bool(settings.exa_api_key),'tavily_configured':bool(settings.tavily_api_key),
                  'verification_version':verification_version}
        shared=None if fresh else cache.get('public-research',identity)
        if isinstance(shared,dict) and shared.get('expires_at',0)>time.time() and isinstance(shared.get('result'),dict):
            remaining=shared['expires_at']-time.time();shared=shared['result']
            reused(shared)
            _CACHE[key]=(now,remaining,deepcopy(shared))
            return {**shared,'cache_hit':True,'cache_layer':'redis','provider_request_made':False,
                    'usage':[],'cached_usage':shared.get('usage',[])}
        _REQUESTS[:]=[stamp for stamp in _REQUESTS if now-stamp<60]
        if len(_REQUESTS)>=5:
            return {'available':False,'attempted':False,'provider_request_made':False,'provider':provider,'sources':[],'usage':[],
                'reason':'Local web-search rate limit reached; retry after one minute.'}
        _REQUESTS.append(now)
        with cache.lease('public-research',identity,seconds=180) as acquired:
            if not acquired:
                return {'available':False,'attempted':False,'provider_request_made':False,'provider':provider,
                        'sources':[],'usage':[],'reason':'Matching public research is already running; retry shortly.'}
            if not cache.admit('public-research',limit=5,seconds=60):
                return {'available':False,'attempted':False,'provider_request_made':False,'provider':provider,
                        'sources':[],'usage':[],'reason':'Shared web-search budget reached; retry after one minute.'}
            result=research_search(symbol,kind,provider)
            ttl=900 if result.get('available') else 60
            cache.put('public-research',identity,{'result':result,'expires_at':time.time()+ttl},ttl=ttl)
        result['provider_request_made']=bool(result.get('attempted'))
        if len(_CACHE)>=32:_CACHE.pop(next(iter(_CACHE)))
        _CACHE[key]=(now,900 if result.get('available') else 60,deepcopy(result))
        return result


def _search_company(symbol, kind='news', *, provider='Tavily', verified_pages=None):
    from app.investment.universe import UNIVERSE
    from app.data.news_topics import TOPICS, NEWS_ISSUERS
    topic=TOPICS.get(symbol) if kind=='topic' else None
    extra=NEWS_ISSUERS.get(symbol) if kind=='news' else None
    if symbol not in UNIVERSE and not topic and not extra:raise ValueError('Use a verified issuer or approved financial-news subject')
    name=topic['name'] if topic else extra['name'] if extra else 'ITC Limited' if symbol=='ITC' else UNIVERSE[symbol]['name']
    query=topic['query'] if topic else name+' '+symbol+(' latest official financial news press release' if kind=='news' else ' official annual report consolidated financial statements')
    domains=GLOBAL_NEWS_HOSTS if topic else set(extra['official_hosts'])|NEWS_HOSTS if extra else set(ISSUER_HOSTS.get(symbol,HOSTS))|NEWS_HOSTS
    search_plan={'query':query,'topic':'news' if kind in ('news','topic') else 'general',
        'time_range':'week' if topic else 'month' if kind=='news' else 'year','search_depth':'auto' if provider=='Exa' else 'basic',
        'include_domains':sorted(domains),'max_results':5}
    from app.data.research_providers import discover
    discovery=discover(provider,search_plan)
    if not discovery.get('provider_accepted'):
        return {**discovery,'provider':provider,'sources':[],'available':False,'search_plan':search_plan}
    result=discovery;sources=[];attempts=[];candidates=[];deadline=time.monotonic()+35
    verified_pages=verified_pages if verified_pages is not None else {}
    try:
        provider_ms=discovery.get('provider_latency_ms')
        selected=result.get('results',[])[:5]
        from app.data.news_quality import article_identity
        retrieved_identities=set()
        for row in selected:
            candidate={'title':str(row.get('title',''))[:240],'search_publication_date':row.get('published_date')}
            try:candidate['url']=safe_url(row['url'],resolve=False)
            except (KeyError,ValueError):candidate['url_rejected']=True
            candidates.append(candidate)
        for index,row in enumerate(selected):
            if len(sources)>=(3 if topic else 2) or time.monotonic()>deadline:break
            candidates[index]['retrieval_attempted']=True
            page_started=time.perf_counter()
            try:
                identity_key=article_identity(row['url'])
                if identity_key in retrieved_identities:
                    candidates[index]['deduplicated']=True
                    candidates[index]['retrieval_attempted']=False
                    attempts.append({'stage':'original_publisher','available':False,'url':row['url'],'deduplicated':True,'reason':'Duplicate canonical article URL; no second publisher request.'})
                    continue
                safe_url(row['url'],resolve=False)
                if urlsplit(row['url']).hostname not in domains:raise ValueError('Publisher outside search scope')
                page=deepcopy(verified_pages[identity_key]) if identity_key in verified_pages else original_page(row['url'])
                verified_pages[identity_key]=deepcopy(page)
                from app.data.news_quality import is_static_quote_page
                if kind in ('news','topic') and is_static_quote_page(page['title']):
                    raise PublisherRelevanceError('static_quote_page_not_news')
                identity=page['title']+' '+page['excerpt'][:1200]
                if topic:
                    matched,reason=topic_eligibility(topic,page)
                    if not matched:raise PublisherRelevanceError(reason)
                if not (True if topic else
                    any(re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',identity,re.I) for term in (extra['aliases'] if extra else ISSUER_TERMS.get(symbol,(symbol,name))))):
                    raise PublisherRelevanceError('issuer_not_established')
                page['symbol']=symbol
                page['discovery_provider']=provider
                page['search_publication_date']=row.get('published_date')
                retrieved_identities.add(identity_key)
                sources.append(page)
                attempts.append({'stage':'original_publisher','available':True,'url':page['url'],
                    'http_status':200,'identity_matched':True,'publication_date':page.get('publication_date'),
                    'elapsed_ms':round((time.perf_counter()-page_started)*1000,1)})
            except Exception as exc:
                attempt={'stage':'original_publisher','available':False,'reason':'Discovery index excluded; direct article required.' if isinstance(exc,PublisherIndexError) else 'Original source could not be safely retrieved or matched to the issuer; snippet excluded.',
                         'http_status':getattr(exc,'status_code',None),'error_type':type(exc).__name__,
                         'elapsed_ms':round((time.perf_counter()-page_started)*1000,1)}
                if isinstance(exc,PublisherRelevanceError):attempt['reason_code']=str(exc)
                try:attempt['url']=safe_url(row['url'],resolve=False)
                except (KeyError,ValueError):pass
                attempts.append(attempt)
        return {'available':bool(sources),'attempted':True,'provider':provider,'issuer':symbol,'sources':sources,'source_attempts':attempts,
                'search_plan':search_plan,'candidates':candidates,'original_sources_retrieved':len(sources),'provider_latency_ms':provider_ms,
                'provider_accepted':True,'http_status':200,'search_result_count':len(result.get('results',[])),
                'provider_request_id':result.get('request_id'),'retry_count':0,'usage':discovery.get('usage',[]),
                'retrieved_at':datetime.now(timezone.utc).isoformat()}
    except Exception as exc:
        return {'available':False,'attempted':True,'provider':provider,'sources':[],'error_type':type(exc).__name__,'usage':discovery.get('usage',[]),
                'reason':'Bounded web search failed. No search snippet was accepted as financial-statement evidence.'}
