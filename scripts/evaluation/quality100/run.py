"""Versioned, replayable quality runs; zero model/provider calls by default."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import zipfile

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--name',required=True)
    p.add_argument('--source-root',type=Path,default=ROOT)
    p.add_argument('--include-holdout',action='store_true')
    p.add_argument('--publish',action='store_true')
    p.add_argument('--authorize-private-derived-export',action='store_true',help='Use only after explicit user approval of private-derived evaluation export')
    p.add_argument('--output-root',type=Path,default=ROOT/'.findoc/intelligence-20261027')
    args=p.parse_args()
    if args.publish:
        from scripts.evaluation.privacy import require_export_authorization
        require_export_authorization(args.authorize_private_derived_export)
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False)
    sys.path.insert(0,str(args.source_root.resolve()/'backend'))
    from scripts.evaluation.quality100.executor import Executor
    from scripts.evaluation.quality100.rubric import evaluate,calibrate,DIMENSIONS,VERSION
    path=ROOT/'evaluation/datasets/financial_intelligence_100.v1.json'
    data=json.loads(path.read_text(encoding='utf-8'))
    snapshot_path=ROOT/'evaluation/datasets/financial_news_snapshot.20261026.json'
    snapshot=json.loads(snapshot_path.read_text(encoding='utf-8'))['subjects'] if snapshot_path.exists() else {}
    executor=Executor(data,args.source_root.resolve(),snapshot)
    out=args.output_root.resolve();out.mkdir(parents=True,exist_ok=True)
    output_dir=out/args.name;output_dir.mkdir(exist_ok=True)
    app_file=args.source_root/'backend/app/services/financial_intelligence.py'
    codehash=hashlib.sha256(app_file.read_bytes()).hexdigest()
    version_files=['backend/app/services/financial_intelligence.py','backend/app/services/financial_answer.py',
        'backend/app/services/news_intent.py','backend/app/services/news_research.py','backend/app/data/web_research.py','backend/app/investment/prompts.py',
        'backend/app/services/financial_insights.py','backend/app/services/financial_methods.py','backend/app/api/analytics.py']
    version_hashes={name:hashlib.sha256((args.source_root/name).read_bytes()).hexdigest() if (args.source_root/name).exists() else None for name in version_files}
    records=[]
    def task(*,item,**kwargs):
        case=item.input if hasattr(item,'input') else item['input']
        started=time.perf_counter()
        if case['partition']=='holdout' and not args.include_holdout:
            result={'blocked_reason':'Protected holdout: not executed during iterative development.'}
        else:
            try:result=executor.run(case)
            except Exception as exc:result={'error':type(exc).__name__+': '+str(exc)[:350]}
        result.update(latency_ms=round((time.perf_counter()-started)*1000,2),model=None,
            token_usage={'input':0,'output':0,'model_calls':0},provider_usage={'live_requests':0},
            execution_tier='fixture-backed components / isolated API / controlled graph',
            prompt_version={'answer_assembly_sha256':codehash,'rubric':VERSION,'source_hashes':version_hashes},
            dataset_version=data['version'],case_id=case['id'])
        result['evaluation']=evaluate(case,result)
        record={'case_id':case['id'],'category':case['category'],'partition':case['partition'],
            'question':case['prompt'],'expected':case['required_facts_or_behavior'],'output':result,
            'trace_id':kwargs.get('trace_id')}
        records.append(record)
        (output_dir/'results.partial.json').write_text(json.dumps(records,indent=2,default=str),encoding='utf-8')
        print(case['id'],result['evaluation']['status'],flush=True)
        return result
    calibration=calibrate()
    run_info={}
    if not args.publish:
        os.environ['FINDOC_TELEMETRY_DISABLED']='1'
        for case in data['items']:task(item={'input':case})
    if args.publish:
        from app.services.langfuse_service import get_client
        from langfuse import Evaluation
        client=get_client()
        if client is None:raise RuntimeError('Configured Langfuse client unavailable')
        dataset=client.get_dataset(data['dataset_name'],fetch_items_page_size=100)
        order={v['id']:i for i,v in enumerate(data['items'])}
        dataset.items.sort(key=lambda i:order[i.metadata['case_id']])
        def evaluator(*,output,**kwargs):
            ev=output['evaluation']
            scores=[Evaluation(name='quality_outcome',value=ev['status'],data_type='CATEGORICAL',comment=ev.get('reason') or '; '.join(ev.get('failures',[])) or 'Scoped deterministic checks')]
            for name,value in ev['scores'].items():
                if value is not None:scores.append(Evaluation(name=name,value=float(value),comment=VERSION+'; only assessed dimensions'))
            if ev.get('hard_gate') is not None:scores.append(Evaluation(name='critical_gate',value=int(ev['hard_gate']),comment='Numeric/provenance/authorization gate; judge cannot override'))
            return scores
        result=dataset.run_experiment(name='Baseline - existing FinDoc' if args.name.startswith('baseline') else 'Accuracy and Answer Quality 1.1.0' if args.name.startswith('accuracy-') else 'Improved - Intelligence Quality 100',
            run_name=args.name,task=task,evaluators=[evaluator],max_concurrency=1,
            metadata={'version':data['version'],'rubric':VERSION,'mode':'fixture-backed, not 100 live requests','holdout_executed':str(args.include_holdout)})
        client.flush()
        run_info={'dataset_run_id':result.dataset_run_id,'dataset_run_url':getattr(result,'dataset_run_url',None)}
        traces={r.item.metadata['case_id']:r.trace_id for r in result.item_results}
        for record in records:record['trace_id']=traces.get(record['case_id'])
    outcomes=Counter(r['output']['evaluation']['status'] for r in records)
    categories={}
    for category in dict.fromkeys(i['category'] for i in data['items']):
        rows=[r for r in records if r['category']==category]
        categories[category]=dict(Counter(r['output']['evaluation']['status'] for r in rows))
    dimensions={}
    for dimension in DIMENSIONS:
        scores=[r['output']['evaluation']['scores'][dimension] for r in records if r['output']['evaluation']['scores'][dimension] is not None]
        dimensions[dimension]={'assessed':len(scores),'mean':sum(scores)/len(scores) if scores else None}
    summary={'name':args.name,'created_at':datetime.now(timezone.utc).isoformat(),'version':data['version'],
        'dataset_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'source_root':str(args.source_root),'answer_code_sha256':codehash,
        'items':len(records),'outcomes':dict(outcomes),'categories':categories,'dimensions':dimensions,'calibration':calibration,
        'coverage':{'executed':len(records)-outcomes['BLOCKED'],'live':0,'holdout_executed':args.include_holdout,
            'subjective_judge':'NOT EXECUTED','graph_models':'controlled fixtures'},
        'live_model_cost_usd':0,'live_provider_calls':0,**run_info}
    (output_dir/'results.json').write_text(json.dumps(records,indent=2,default=str),encoding='utf-8')
    (output_dir/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary))


if __name__=='__main__':main()
