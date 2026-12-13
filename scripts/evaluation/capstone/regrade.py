"""Re-score captured answers without executing them; preserve originals and labels."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'backend'))
from scripts.evaluation.capstone.run import grade,slo_report,DATASET


def regrade(source,output):
    from sqlalchemy import create_engine,insert,text
    from app.db.base import Base
    from app.data.capstone import starter_rows,MODELS
    from app.db import capstone_models
    data=json.loads(DATASET.read_text(encoding='utf-8'));receipt=json.loads(source.read_text(encoding='utf-8'))
    assert receipt['dataset_sha256']==hashlib.sha256(DATASET.read_bytes()).hexdigest()
    engine=create_engine('sqlite://');Base.metadata.create_all(engine)
    with engine.begin() as c:
        for table,rows in starter_rows().items():c.execute(insert(MODELS[table]),[{'owner_sub':'capstone-offline-fixture',**row} for row in rows])
        for result in receipt['results']:
            case=result['case'];reference=[]
            if case['reference_sql']:
                reference=[dict(r) for r in c.execute(text(case['reference_sql']),{'owner':'capstone-offline-fixture'}).mappings()]
            if 'output' in result:
                result['reference_rows']=reference
                result['evaluation']=grade(case,result['output'],reference,result['evaluation']['elapsed_ms']/1000)
    engine.dispose()
    receipt['counts']={status:sum(r['evaluation']['status']==status for r in receipt['results']) for status in ('PASS','LIMITED','FAIL','BLOCKED')}
    import collections
    receipt['categories']={category:dict(collections.Counter(r['evaluation']['status'] for r in receipt['results'] if r['case']['category']==category)) for category in ('policy','sql','hybrid','high_risk','escalation')}
    receipt['official_slos']=slo_report(data,receipt['results'])
    receipt['regrade']={'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'reason':'Normalize numerically equal Decimal strings and Boolean SQL encodings; answers and questions unchanged',
        'grader_version':'capstone-objective/1.0.1','new_application_calls':0}
    if output.exists():raise ValueError('Do not overwrite existing experiment evidence')
    output.write_text(json.dumps(receipt,indent=2,ensure_ascii=False,default=str),encoding='utf-8')
    print(json.dumps({'counts':receipt['counts'],'categories':receipt['categories'],'new_application_calls':0},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();regrade(args.source,args.output)
