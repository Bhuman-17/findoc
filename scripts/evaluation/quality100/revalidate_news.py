"""Revalidate existing discovery snapshots; no new Tavily/model request.

Only original publisher GETs are live. Discovery responses are explicitly replayed
and remain timestamped; this must never be labelled a new live search.
"""
import json
import argparse
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'backend'))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=ROOT/'.findoc/intelligence-20261027/improved-live-initial.json')
    parser.add_argument('--output',type=Path,default=ROOT/'.findoc/intelligence-20261027/improved-live-revalidated.json')
    parser.add_argument('--max-cases',type=int,default=100)
    args=parser.parse_args()
    from app.data import web_research as w
    from app.data import research_providers as providers
    from app.services.news_intent import news_intent
    from app.services.news_research import public_news_report
    from app.services.financial_intelligence import company_news,research_symbols
    source=args.source
    data=json.loads(source.read_text(encoding='utf-8'));rows=[]
    original_client=w.httpx.Client
    for case in data['results'][:args.max_cases]:
        response=case['result'];discovery=response['audit']['web_search']
        # Earlier runs exposed only sources/failed attempts. Current runs expose
        # candidates explicitly. Both remain observations from that request.
        candidates=discovery.get('candidates') or [{'url':s['url'],'title':s.get('title',''),'published_date':s.get('search_publication_date')} for s in discovery.get('sources',[])]
        encoded=json.dumps({'results':candidates}).encode()
        class ReplayResponse:
            status_code=200
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def iter_bytes(self):yield encoded
        class Client:
            def __init__(self,**kwargs):self.real=original_client(**kwargs)
            def __enter__(self):self.real.__enter__();return self
            def __exit__(self,*args):return self.real.__exit__(*args)
            def stream(self,method,url,**kwargs):
                if url=='https://api.tavily.com/search':return ReplayResponse()
                return self.real.stream(method,url,**kwargs)
        intent=news_intent(case['prompt']);original_search=w._search_company
        with patch.object(w.httpx,'Client',Client),patch.object(providers,'_record',providers.offline_usage),patch.object(w,'search_company',lambda symbol,kind='news',**kw:original_search(symbol,kind)):
            result=public_news_report(intent) if intent else company_news(research_symbols(case['prompt']))
        rows.append({'case_id':case.get('case_id') or case.get('id'),'prompt':case['prompt'],'result':result,
            'mode':'Saved actual Tavily discovery replay; fresh original-publisher GET validation',
            'new_tavily_requests':0,'original_discovery_trace':response['trace_id']})
        args.output.write_text(json.dumps({'results':rows},indent=2),encoding='utf-8')
    print(json.dumps([{'id':r['case_id'],'accepted_articles':len(r['result']['financial_report']['news']),
        'new_tavily_requests':0,'rejected_indexes':sum(a.get('error_type')=='PublisherIndexError' for a in r['result']['web_search'].get('source_attempts',[]))} for r in rows]))


if __name__=='__main__':main()
