"""Opt-in real provider comparison through FinDoc's shared research service.

Three fixed modes: two Exa requests and two Tavily requests maximum; cache repeat
adds no provider request. Outputs are public-only, under excluded runtime storage.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true',help='Explicitly spend configured provider credits')
    parser.add_argument('--output',type=Path,default=ROOT/'.findoc/research-provider-smoke')
    args=parser.parse_args()
    from app.core.settings import settings
    status={'exa_key_loaded':bool(settings.exa_api_key),'tavily_key_loaded':bool(settings.tavily_api_key),
        'primary_llm':settings.llm_model,'live':args.live}
    print(json.dumps(status),flush=True)
    if not args.live:return
    if not (settings.exa_api_key and settings.tavily_api_key):raise RuntimeError('Existing provider configuration incomplete; no new key requested or printed')
    out=args.output.resolve()
    if not out.is_relative_to(ROOT/'.findoc'):raise ValueError('Keep diagnostic output in excluded .findoc storage')
    out.mkdir(parents=True,exist_ok=True)
    if (out/'live-provider-comparison.json').exists():raise RuntimeError('Existing campaign preserved; choose a new output directory for a new paid run')
    from app.services.news_research import public_news_report
    from app.services.langfuse_service import get_client
    before=hashlib.sha256((ROOT/'.env').read_bytes()).hexdigest()
    rows=[]
    def persist():
        (out/'live-provider-comparison.json').write_text(json.dumps({'configuration':status,
            'query':'Latest global economy, inflation, central banks, interest rates and GDP news',
            'modes':rows,'model_calls':0,'private_document_content_sent':False,
            'root_env_unchanged':hashlib.sha256((ROOT/'.env').read_bytes()).hexdigest()==before},indent=2),encoding='utf-8')
    for mode in ('exa','tavily','hybrid'):
        started=time.perf_counter()
        result=public_news_report({'kind':'topic','key':'economy'},provider=mode)
        row={'mode':mode,'latency_ms':round((time.perf_counter()-started)*1000,1),'result':result}
        rows.append(row);persist()
        print(json.dumps({'mode':mode,'available':result['available'],
            'articles':len(result['financial_report']['news']),'latency_ms':row['latency_ms'],
            'http_statuses':[p.get('http_status') for p in result['web_search'].get('provider_attempts',[])],
            'provider_estimated_costs':[u.get('provider_reported_estimated_cost_usd') for u in result['web_search'].get('usage',[])]}),flush=True)
    repeated=public_news_report({'kind':'topic','key':'economy'},provider='exa')
    rows.append({'mode':'exa-cache-repeat','result':repeated});persist()
    print(json.dumps({'cache_hit':repeated['web_search'].get('cache_hit'),
        'repeat_provider_requests':len(repeated['web_search'].get('usage',[]))}),flush=True)
    client=get_client()
    if client:client.flush()


if __name__=='__main__':main()
