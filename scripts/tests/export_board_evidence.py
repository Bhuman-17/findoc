"""Export selected authorized QA run observations, never tokens/config/logs/checkpoint bytes."""
import argparse,json
from pathlib import Path
from sqlalchemy import select
from app.db.session import SessionLocal
from app.investment.models import BoardRun
from app.investment.service import detail

parser=argparse.ArgumentParser();parser.add_argument('run_ids',nargs='+');parser.add_argument('--output',default='.findoc/evidence/langgraph');args=parser.parse_args()
target=Path(args.output);target.mkdir(parents=True,exist_ok=True)
for uid in args.run_ids:
    with SessionLocal() as db:
        row=db.scalar(select(BoardRun).where(BoardRun.run_id==uid))
        if not row:raise SystemExit('Requested QA run does not exist')
        owner=row.owner_sub
    payload=detail(owner,uid)
    payload['request'].pop('_read_all',None)
    (target/(uid+'.json')).write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'run_id':uid,'status':payload['status'],'events':len(payload['events']),'tools':len(payload['tools']),'checkpoints':payload['checkpoint_count'],'usage':payload['state'].get('usage',{})}))
