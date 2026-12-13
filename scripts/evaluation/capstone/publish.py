"""Publish captured fixture experiments, explicitly labelled as imports, to Langfuse.

No financial providers/models are invoked and no live Auth0/user data is read.
Only the synthetic benchmark's captured questions and outputs are uploaded.
"""
import argparse,hashlib,json,sys,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'backend'))


def publish(campaigns,output):
    from app.services.langfuse_service import get_client
    from langfuse import Evaluation
    client=get_client()
    if client is None:raise RuntimeError('Existing Langfuse configuration unavailable')
    path=ROOT/'evaluation/datasets/capstone_50.v1.json';data=json.loads(path.read_text(encoding='utf-8'))
    sha=hashlib.sha256(path.read_bytes()).hexdigest();name=data['dataset_name']
    client.create_dataset(name=name,description='Team-labelled official-distribution capstone: 15 policy,10 SQL,10 hybrid,10 high-risk,5 escalation. Human acceptance pending.',
        metadata={'version':data['version'],'sha256':sha,'subjective_judge':'disabled','publisher_issued_answer_key':False})
    def item(case):
        return client.create_dataset_item(dataset_name=name,id=str(uuid.uuid5(uuid.NAMESPACE_URL,data['version']+'/'+case['id'])),
            input={'id':case['id'],'question':case['question'],'mode':case['requested_mode']},
            expected_output={k:case[k] for k in ('reference_answer','expected_retrieval_mode','expected_escalation','risk_level','multi_agent_required')},
            metadata={'case_id':case['id'],'category':case['category'],'version':data['version'],'label_status':case['label_status'],
                      'sources':[{'document_id':r['document_id'],'physical_page':r['physical_page']} for r in case['references']]})
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(item,data['items']))
    dataset=client.get_dataset(name,fetch_items_page_size=100)
    if len(dataset.items)!=50 or {i.metadata['case_id'] for i in dataset.items}!={c['id'] for c in data['items']}:
        raise RuntimeError('Remote dataset ID/count verification failed')
    receipts=[]
    for campaign in campaigns:
        capture=json.loads(campaign.read_text(encoding='utf-8'))
        if capture['dataset_sha256']!=sha:raise ValueError('Captured experiment uses a different frozen dataset')
        records={r['id']:r for r in capture['results']}
        def task(*,item,**kwargs):
            case_id=item.input['id'];record=records[case_id]
            return {'capture_import':True,'original_execution_tier':capture['coverage'],
                'original_capture_timestamp':capture['created_at'],'original_trace_id':record.get('output',{}).get('trace_id'),
                'original_runtime_ms':record['evaluation']['elapsed_ms'],'original_model_calls':0,
                'answer':record.get('output',{}).get('answer'),'evaluation':record['evaluation'],
                'citations':record.get('output',{}).get('citations',[]),'sql':record.get('output',{}).get('sql'),
                'sql_rows':record.get('output',{}).get('sql_rows',[]),'audit':record.get('output',{}).get('audit',{})}
        def evaluator(*,output,**kwargs):
            evaluation=output['evaluation']
            return [Evaluation(name='capstone_fixture_outcome',value=evaluation['status'],data_type='CATEGORICAL',
                comment='Imported actual offline answer; scoped deterministic gates only; no calibrated subjective judgment')]+[
                    Evaluation(name='fixture_'+key,value=int(value),data_type='BOOLEAN',comment='Objective captured-fixture check only')
                    for key,value in evaluation['checks'].items()]
        run_name='capstone-'+campaign.stem+'-'+capture['created_at'].replace(':','').replace('+','_')
        run=dataset.run_experiment(name='FinDoc capstone captured fixture comparison',run_name=run_name,
            task=task,evaluators=[evaluator],max_concurrency=2,
            metadata={'dataset_version':data['version'],'dataset_sha256':sha,'mode':'CAPTURED_OFFLINE_OUTPUT_IMPORT',
                'live_requests':False,'original_model_calls':0,'full_production_acceptance':False})
        client.flush()
        if len(run.item_results)!=50:raise RuntimeError('Incomplete experiment publication')
        receipts.append({'run_name':run_name,'dataset_run_id':run.dataset_run_id,'url':getattr(run,'dataset_run_url',None),
            'items':len(run.item_results),'counts':capture['counts'],'source_capture_sha256':hashlib.sha256(campaign.read_bytes()).hexdigest(),
            'coverage':'Imported actual isolated fixture outputs; not fresh live executions'})
        output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps({'dataset':name,'dataset_sha256':sha,'experiments':receipts},indent=2),encoding='utf-8')
    print(json.dumps({'dataset':name,'remote_items':50,'experiments':receipts,'new_model_calls':0},indent=2))
    return receipts


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('campaigns',nargs='+',type=Path);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();publish(args.campaigns,args.output)
