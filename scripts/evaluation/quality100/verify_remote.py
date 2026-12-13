"""Read-only verification of the frozen remote dataset, run links and scores."""
import hashlib
import json
from pathlib import Path
import sys
import math

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'backend'))


def main():
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    from app.services.langfuse_service import get_client
    c=get_client()
    if c is None:raise RuntimeError('Existing Langfuse configuration unavailable')
    out=ROOT/'.findoc/intelligence-20261027'
    local_path=ROOT/'evaluation/datasets/financial_intelligence_100.v1.json'
    local=json.loads(local_path.read_text(encoding='utf-8'))
    dataset=c.get_dataset(local['dataset_name'],fetch_items_page_size=100)
    expected={i['id']:i for i in local['items']}
    actual={i.metadata['case_id']:i for i in dataset.items}
    assert len(dataset.items)==100 and set(actual)==set(expected)
    rounding=[]
    def same(a,b,path=''):
        if isinstance(a,dict) and isinstance(b,dict):return set(a)==set(b) and all(same(a[k],b[k],path+'/'+k) for k in a)
        if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(same(x,y,path+'/'+str(i)) for i,(x,y) in enumerate(zip(a,b)))
        if isinstance(a,(int,float)) and not isinstance(a,bool) and isinstance(b,(int,float)) and not isinstance(b,bool):
            if a!=b:rounding.append({'path':path,'absolute_delta':abs(a-b)})
            return math.isclose(a,b,rel_tol=1e-14,abs_tol=1e-14)
        return a==b
    assert all(same(actual[k].input,v,k) for k,v in expected.items()),'Remote inputs differ beyond JSON float round-trip precision'
    runs=[]
    for name in ('baseline-final','improved-release'):
        local_summary=json.loads((out/name/'summary.json').read_text(encoding='utf-8'))
        remote=c.get_dataset_run(dataset_name=local['dataset_name'],run_name=name)
        items=remote.dataset_run_items
        assert len(items)==100 and len({i.dataset_item_id for i in items})==100
        assert all(i.trace_id for i in items)
        rows=[{'dataset_item_id':i.dataset_item_id,'trace_id':i.trace_id,'scores':[]} for i in items]
        by_trace={r['trace_id']:r for r in rows};cursor=None
        for page in range(30):
            response=c.api.scores_v3.get_many_v3(trace_id=','.join(by_trace),limit=100,cursor=cursor,fields='subject',request_options={'timeout_in_seconds':35,'max_retries':0})
            for score in response.data:
                subject=score.subject
                trace_id=getattr(subject,'trace_id',None) or getattr(subject,'id',None)
                if trace_id in by_trace:by_trace[trace_id]['scores'].append({'name':score.name,'value':score.value,'type':type(score).__name__})
            cursor=response.meta.cursor
            print(name,'score_page',page+1,'scored_traces',sum(bool(r['scores']) for r in rows),flush=True)
            if not cursor:break
        else:raise RuntimeError('Score pagination exceeded bounded budget')
        assert all(any(s['name']=='quality_outcome' for s in r['scores']) for r in rows)
        runs.append({'name':name,'run_id':remote.id,'url':local_summary['dataset_run_url'],
                     'items':len(items),'scored_traces':len(rows),'score_records':sum(len(r['scores']) for r in rows),'rows':rows})
    traces=[]
    for filename in ('baseline-live.json','improved-live-initial.json','live-rag.json','seven-turn.json'):
        path=out/filename
        if not path.exists():continue
        blob=json.loads(path.read_text(encoding='utf-8'))
        records=blob.get('results',[blob])
        for row in records:
            result=row.get('result',{})
            if result.get('trace_id'):traces.append((row.get('case_id'),result['trace_id']))
    board=json.loads((out/'live-board.json').read_text(encoding='utf-8'))
    traces.append(('FI100-BOARD-01',board['state']['trace_id']))
    live=[]
    for case_id,trace_id in dict.fromkeys(traces):
        try:
            t=c.api.trace.get(trace_id)
            live.append({'case_id':case_id,'trace_id':trace_id,'retrieved':t.id==trace_id,
                'name':t.name,'observations':len(t.observations or []),
                'models':list({o.model for o in (t.observations or []) if getattr(o,'model',None)})})
        except Exception as exc:live.append({'case_id':case_id,'trace_id':trace_id,'retrieved':False,'error_type':type(exc).__name__})
    receipt={'dataset_id':dataset.id,'dataset_items':100,'remote_inputs_match_local_semantically':True,
        'float_serialization_tolerance':1e-14,'float_roundtrip_differences':rounding,
        'holdout_items':sum(i.input['partition']=='holdout' for i in dataset.items),
        'dataset_sha256':hashlib.sha256(local_path.read_bytes()).hexdigest(),'runs':runs,'live_traces':live}
    (out/'remote-verification.json').write_text(json.dumps(receipt,indent=2,default=str),encoding='utf-8')
    print(json.dumps({k:v if k not in ('runs','live_traces') else ([{a:b for a,b in r.items() if a!='rows'} for r in v] if k=='runs' else v) for k,v in receipt.items()}))


if __name__=='__main__':main()
