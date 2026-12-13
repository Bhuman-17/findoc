"""Idempotent synchronization with installed Langfuse 4.17.0 SDK."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'backend'))


def sync():
    from app.services.langfuse_service import get_client
    path=ROOT/'evaluation/datasets/financial_intelligence_100.v1.json'
    data=json.loads(path.read_text(encoding='utf-8'));client=get_client()
    if client is None:raise RuntimeError('Existing Langfuse configuration unavailable')
    client.create_dataset(name=data['dataset_name'],description='Fixed 100-case financial intelligence evaluation; 20 protected holdout cases. Synthetic statements are labelled.',
        metadata={'version':data['version'],'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'holdout_items':20})
    def create(case):
        return client.create_dataset_item(dataset_name=data['dataset_name'],id=str(uuid.uuid5(uuid.NAMESPACE_URL,data['version']+'/'+case['id'])),
            input=case,expected_output=case['required_facts_or_behavior'],metadata={'case_id':case['id'],'partition':case['partition'],
                'category':case['category'],'version':data['version'],'rubric_version':'financial-quality-rubric/1.0.0'})
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(create,data['items']))
    remote=client.get_dataset(data['dataset_name'],fetch_items_page_size=100)
    actual={i.metadata['case_id'] for i in remote.items}
    assert len(remote.items)==100 and actual=={i['id'] for i in data['items']},'Remote dataset content/count mismatch'
    result={'sdk':'4.17.0','dataset':remote.name,'dataset_id':remote.id,'items':len(remote.items),'holdout':sum(i.metadata['partition']=='holdout' for i in remote.items),
        'verified_at':datetime.now(timezone.utc).isoformat(),'version':data['version'],'dataset_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    out=ROOT/'.findoc/intelligence-20261027';out.mkdir(exist_ok=True)
    (out/'dataset-sync.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))


if __name__=='__main__':sync()
