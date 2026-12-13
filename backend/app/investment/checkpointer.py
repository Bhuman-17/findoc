"""LangGraph saver backed by FinDoc's existing SQLAlchemy engine, never memory-only."""
import base64
import threading
from sqlalchemy import select
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple, WRITES_IDX_MAP
from app.db.session import SessionLocal
from .models import BoardRun, BoardCheckpoint

class OwnedCheckpointSaver(BaseCheckpointSaver):
    def __init__(self, owner, run_id, execution_lease=None):
        super().__init__()
        self.owner, self.run_id = owner, run_id
        self._lock=threading.RLock()
        self.execution_lease=execution_lease
    def _authorize(self, db, config):
        if config['configurable']['thread_id'] != self.run_id:
            raise PermissionError('Checkpoint thread mismatch')
        query=select(BoardRun).where(BoardRun.run_id==self.run_id,BoardRun.owner_sub==self.owner)
        row=db.scalar(query.with_for_update() if self.execution_lease else query)
        if row is None:raise PermissionError('Checkpoint not found')
        if self.execution_lease and row.lease!=self.execution_lease:raise PermissionError('Execution lease was replaced')
    def _encode(self, value):
        kind, raw = self.serde.dumps_typed(value)
        return {'type':kind,'data':base64.b64encode(raw).decode('ascii')}
    def _decode(self, value):
        return self.serde.loads_typed((value['type'],base64.b64decode(value['data'])))
    def _config(self, ns, cid):
        return {'configurable':{'thread_id':self.run_id,'checkpoint_ns':ns,'checkpoint_id':cid}}
    def _query(self, config):
        return select(BoardCheckpoint).where(BoardCheckpoint.run_id==self.run_id,BoardCheckpoint.owner_sub==self.owner,
            BoardCheckpoint.namespace==config['configurable'].get('checkpoint_ns',''))
    def get_tuple(self, config):
        with SessionLocal() as db:
            self._authorize(db,config)
            q=self._query(config)
            if cid:=config['configurable'].get('checkpoint_id'):
                q=q.where(BoardCheckpoint.checkpoint_id==cid)
            row=next((r for r in db.scalars(q.order_by(BoardCheckpoint.checkpoint_id.desc())) if r.checkpoint.get('type')),None)
            if not row: return None
            return CheckpointTuple(config=self._config(row.namespace,row.checkpoint_id),checkpoint=self._decode(row.checkpoint),
                metadata=self._decode(row.meta),parent_config=self._config(row.namespace,row.parent_id) if row.parent_id else None,
                pending_writes=[(v[0],v[1],self._decode(v[2])) for v in (row.writes or {}).values()])
    def list(self, config, *, filter=None, before=None, limit=None):
        config=config or {'configurable':{'thread_id':self.run_id}}
        with SessionLocal() as db:
            self._authorize(db,config)
            q=self._query(config)
            if before: q=q.where(BoardCheckpoint.checkpoint_id<before['configurable']['checkpoint_id'])
            rows=list(db.scalars(q.order_by(BoardCheckpoint.checkpoint_id.desc()).limit(limit or 100)))
            ids=[(r.namespace,r.checkpoint_id) for r in rows if r.checkpoint.get('type') and (not filter or all(self._decode(r.meta).get(k)==v for k,v in filter.items()))]
        for ns,cid in ids: yield self.get_tuple(self._config(ns,cid))
    def put(self, config, checkpoint, metadata, new_versions):
        ns=config['configurable'].get('checkpoint_ns','')
        with self._lock, SessionLocal() as db:
            self._authorize(db,config)
            row=db.scalar(self._query(config).where(BoardCheckpoint.checkpoint_id==checkpoint['id']))
            if row is None:
                row=BoardCheckpoint(run_id=self.run_id,owner_sub=self.owner,namespace=ns,checkpoint_id=checkpoint['id'],writes={})
                db.add(row)
            row.parent_id=config['configurable'].get('checkpoint_id')
            row.checkpoint=self._encode(checkpoint);row.meta=self._encode(metadata)
            db.commit()
        return self._config(ns,checkpoint['id'])
    def put_writes(self, config, writes, task_id, task_path=''):
        with self._lock, SessionLocal() as db:
            self._authorize(db,config)
            row=db.scalar(self._query(config).where(BoardCheckpoint.checkpoint_id==config['configurable']['checkpoint_id']).with_for_update())
            if row is None:
                # LangGraph may schedule pending writes before the corresponding checkpoint put.
                row=BoardCheckpoint(run_id=self.run_id,owner_sub=self.owner,namespace=config['configurable'].get('checkpoint_ns',''),checkpoint_id=config['configurable']['checkpoint_id'],checkpoint={},meta={},writes={})
                db.add(row)
            pending=dict(row.writes or {})
            for index,(channel,value) in enumerate(writes):
                idx=WRITES_IDX_MAP.get(channel,index);key=f'{task_id}:{idx}'
                if idx>=0 and key in pending: continue
                pending[key]=[task_id,channel,self._encode(value),task_path]
            row.writes=pending;db.commit()
