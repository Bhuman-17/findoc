"""Durable SQL queue consumer; uses existing rows and graph checkpoint identity.

Run from the project root with .\findoc.ps1 Worker. No new database schema.
"""
import argparse
import logging
from pathlib import Path
import signal
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select,or_,and_
from app.core.settings import settings,PROJECT_ROOT
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from .models import BoardRun
from .service import execute

STOP=threading.Event()
logger=logging.getLogger(__name__)

from app.db.scope import maintenance

@maintenance
def claim():
    """SKIP LOCKED serializes claims across workers; namespaces isolate installations."""
    with SessionLocal() as db:
        query=select(BoardRun).where(
            BoardRun.request_json['_execution_backend'].as_string()=='external',
            BoardRun.request_json['_worker_namespace'].as_string()==settings.board_worker_namespace,
            or_(and_(BoardRun.status=='queued',BoardRun.lease.is_(None)),
                and_(BoardRun.status=='running',BoardRun.heartbeat<time.time()-90))
        ).order_by(BoardRun.created_at).with_for_update(skip_locked=True)
        row=db.scalar(query.limit(1))
        if row is None:return None
        if row.pause_requested:
            row.status='paused';row.lease=None;db.commit();return None
        row.lease=uuid.uuid4().hex;row.heartbeat=time.time();row.status='running'
        result=(row.owner_sub,row.run_id,row.lease);db.commit();return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--workspace-root')
    args=parser.parse_args()
    if args.workspace_root and Path(args.workspace_root).resolve()!=PROJECT_ROOT.resolve():
        raise ValueError('Worker workspace mismatch')
    configure_logging('board-worker.log')
    for name in ('SIGINT','SIGTERM'):
        if hasattr(signal,name):signal.signal(getattr(signal,name),lambda *_:STOP.set())
    with ThreadPoolExecutor(max_workers=2,thread_name_prefix='board-worker') as pool:
        pending=set()
        while not STOP.is_set():
            pending={f for f in pending if not f.done()}
            job=None
            if len(pending)<2:
                try:job=claim()
                except Exception as exc:logger.warning('Queue temporarily unavailable: %s',type(exc).__name__)
            if job:
                logger.info('Claimed Board run %s',job[1])
                pending.add(pool.submit(execute,*job))
            if args.once:
                for future in pending:future.result()
                break
            STOP.wait(1 if job else 2)

if __name__=='__main__':main()
