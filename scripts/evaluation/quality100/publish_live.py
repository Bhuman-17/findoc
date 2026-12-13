"""Associate existing authorized live traces with their actual dataset items.

No model/search execution. This publishes scoped review outcomes, never a
professional-quality judge score or a replay disguised as a fresh live request.
"""
import json
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'backend'))


def main():
    from app.services.langfuse_service import get_client
    c=get_client()
    if c is None:raise RuntimeError('Existing Langfuse configuration unavailable')
    out=ROOT/'.findoc/intelligence-20261027'
    data=json.loads((ROOT/'evaluation/datasets/financial_intelligence_100.v1.json').read_text(encoding='utf-8'))
    dataset=c.get_dataset(data['dataset_name'],fetch_items_page_size=100)
    items={i.metadata['case_id']:i.id for i in dataset.items}
    rows=[]
    for filename,run in [('baseline-live.json','selected-live-baseline-20261027'),('improved-live-initial.json','selected-live-initial-20261027')]:
        blob=json.loads((out/filename).read_text(encoding='utf-8'))
        for record in blob['results']:
            case_id=record['case_id'];status='LIMITED'
            reason='Actual search and publisher retrieval; full material-claim quality is not scored.'
            if case_id=='FI100-NEWS-03':
                status='FAIL'
                reason='Baseline routed the regional sector request too broadly.' if 'baseline' in run else 'Initial improved result accepted two topic indexes; later publisher revalidation is separate evidence.'
            rows.append((run,case_id,record['result']['trace_id'],status,reason))
    rag=json.loads((out/'live-rag.json').read_text(encoding='utf-8'))
    rows.append(('selected-live-verification-20261027',rag['case_id'],rag['result']['trace_id'],'PASS','Selected synthetic report: China-demand answer with page-4 citations; scoped execution/attribution check, not comprehensive faithfulness scoring.'))
    board=json.loads((out/'live-board.json').read_text(encoding='utf-8'))
    rows.append(('selected-live-verification-20261027','FI100-BOARD-01',board['state']['trace_id'],'LIMITED','Actual completed six-role graph, 20 checkpoints; subjective financial report quality remains unassessed.'))
    receipt=[]
    for run,case_id,trace_id,status,reason in rows:
        link=c.api.dataset_run_items.create(run_name=run,dataset_item_id=items[case_id],trace_id=trace_id,
            run_description='Selected actual FinDoc executions; not all 100 live; no recorded-output replay.',
            metadata={'version':data['version'],'execution_tier':'actual authenticated live FinDoc','quality_scope':'deterministic selected routing/source/graph checks only'})
        score=c.api.scores.create(id=str(uuid.uuid5(uuid.NAMESPACE_URL,run+'/'+case_id+'/review')),
            trace_id=trace_id,name='quality100_live_outcome',value=status,data_type='CATEGORICAL',comment=reason,
            metadata={'case_id':case_id,'version':data['version'],'dataset_item_id':items[case_id],'run_id':link.dataset_run_id})
        receipt.append({'run_name':run,'case_id':case_id,'dataset_run_item_id':link.id,'dataset_run_id':link.dataset_run_id,
            'trace_id':trace_id,'outcome':status,'reason':reason,'score_id':score.id})
        (out/'live-associations.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
        print(case_id,status,flush=True)
    print(json.dumps({'actual_live_links':len(receipt),'fresh_model_calls':0,'fresh_searches':0}))


if __name__=='__main__':main()
