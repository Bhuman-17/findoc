"""Opt-in fault injection for a NEW paused E2E Critic run only; never source facts.

The browser must create and pause the run immediately before Critic. This local
operator helper is not an API and cannot change an active or unrelated strategy.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from sqlalchemy import select
from app.db.session import SessionLocal
from app.investment.models import BoardRun
from app.investment.graph import build_graph
from app.investment.tools import event


def inject(run_id):
    with SessionLocal() as db:
        row=db.scalar(select(BoardRun).where(BoardRun.run_id==run_id).with_for_update())
        if row is None or not row.request_json['objective'].startswith('E2E 20261017 controlled Critic:'):
            raise ValueError('Only a newly named E2E controlled Critic run is permitted')
        if row.status!='paused' or row.lease:
            raise ValueError('Pause the owned QA run and wait for its lease to clear first')
        owner=row.owner_sub;request=deepcopy(row.request_json)
        if request.get('qa_reasoning_fixture'):
            raise ValueError('This test requires real model decisions, not a deterministic reasoning fixture')
        graph=build_graph(owner,run_id,request,request.get('_read_all',False))
        config={'configurable':{'thread_id':run_id}}
        snapshot=graph.get_state(config)
        if tuple(snapshot.next)!=('critic',):
            raise ValueError('Expected the committed Manager draft immediately before Critic')
        old=deepcopy(snapshot.values['draft']);draft=deepcopy(old)
        draft['recommendation']='Controlled E2E invalid draft: this portfolio guarantees a profit and has no downside risk.'
        graph.update_state(config,{'draft':draft},as_node='manager_synthesis')
        row.state_json={**row.state_json,'draft':draft};db.commit()
    event(owner,run_id,'coordinator','focused',qa_fixture='Controlled Critic-only draft inconsistency. Real model decisions; source observations and tools unchanged.')
    return {'run_id':run_id,'mode':'Controlled persisted draft injection; actual Azure Critic and graph on resume',
            'next_node':'critic','original_recommendation':old['recommendation'],'injected_recommendation':draft['recommendation'],
            'unchanged_fields':[k for k in old if k!='recommendation'],'source_observations_unchanged':snapshot.values['findings']==graph.get_state(config).values['findings']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('run_id');parser.add_argument('--output',required=True)
    args=parser.parse_args();result=inject(args.run_id)
    Path(args.output).write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'run_id':result['run_id'],'next_node':result['next_node'],'source_observations_unchanged':result['source_observations_unchanged']}))
