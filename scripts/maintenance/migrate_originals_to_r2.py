"""Non-destructive original-file migration; dry-run by default.

Manifest is private operational metadata under .findoc/, not a source artifact.
Copies are checksum-verified before owner-bound metadata updates. No ingestion,
IDs, chunks, vectors, source files or R2 objects are deleted, including rollback.
"""
import argparse
import json
from pathlib import Path
import sys
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))


def save_manifest(path,entries):
    path=Path(path).resolve()
    if not path.is_relative_to((ROOT/'.findoc').resolve()):raise ValueError('Private migration manifests belong under .findoc')
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps({'schema':1,'updated_at':datetime.now(timezone.utc).isoformat(),'entries':entries},indent=2)+'\n',encoding='utf-8')
    temp.replace(path)


def plan(*,limit=20,include_shared=False):
    from app.services import object_storage as storage
    from app.db.models import DocumentRecord
    from app.db.session import SessionLocal
    from app.db.scope import database_scope
    from sqlalchemy import select
    entries=[];skips=0
    with database_scope(system=True),SessionLocal() as db:
        rows=db.scalars(select(DocumentRecord).order_by(DocumentRecord.id))
        for row in rows:
            if storage.is_remote(row.stored_path):continue
            if not row.owner_sub or (row.owner_sub=='demo-public' and not include_shared):continue
            try:
                path=storage._safe_local(row.stored_path)
                if path.stat().st_size>storage.MAX_BYTES:raise ValueError('Oversized original')
                entries.append({'document_id':row.document_uid,'owner':row.owner_sub,'local_path':str(path),
                    'original_reference':row.stored_path,'sha256':storage.checksum(path),'bytes':path.stat().st_size,'state':'planned'})
            except (FileNotFoundError,PermissionError,ValueError):skips+=1
            if len(entries)>=limit:break
    return entries,skips


def migrate_entry(entry,*,rollback=False):
    from app.services import object_storage as storage
    from app.db.models import DocumentRecord,IngestionJob
    from app.db.session import SessionLocal
    from app.db.scope import database_scope
    from sqlalchemy import select,update
    owner=entry['owner'];local=storage._safe_local(entry['local_path'])
    if storage.checksum(local)!=entry['sha256']:raise ValueError('Local original changed; metadata left untouched')
    # Shared-policy writes require explicit maintenance; ordinary files use their
    # own scope. CLI is an administrative maintenance operation, not an API grant.
    with database_scope(owner,system=owner=='demo-public'):
        remote=entry.get('remote_reference')
        if not rollback:
            if not remote:
                from app.services.storage_lifecycle import upload
                remote=upload(local,owner,kind='migration')
                entry['remote_reference']=remote;entry['state']='uploaded'
            with storage.materialize(remote,owner) as restored:
                if storage.checksum(restored)!=entry['sha256']:raise ValueError('Remote checksum mismatch')
        elif not remote:
            return 'unchanged'
        expected=remote if rollback else entry['original_reference']
        destination=entry['original_reference'] if rollback else remote
        with SessionLocal() as db:
            row=db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid==entry['document_id'],
                DocumentRecord.owner_sub==owner).with_for_update())
            if not row:raise ValueError('Document owner/identity changed')
            if row.stored_path==destination:
                entry['state']='rolled_back' if rollback else 'verified';return 'unchanged'
            if row.stored_path!=expected:raise ValueError('Reference changed concurrently; refusing overwrite')
            # Avoid changing the input contract of a queued/running worker.
            active=db.scalar(select(IngestionJob.id).where(IngestionJob.user_sub==owner,
                IngestionJob.stored_path==expected,IngestionJob.status.in_(('queued','running'))))
            if active:raise ValueError('Active ingestion must complete before migration')
            row.stored_path=destination
            db.execute(update(IngestionJob).where(IngestionJob.user_sub==owner,
                IngestionJob.stored_path==expected).values(stored_path=destination))
            db.commit()
        entry['state']='rolled_back' if rollback else 'verified'
        return 'changed'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,default=ROOT/'.findoc/storage-migration/manifest.json')
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--rollback',action='store_true',help='With --apply, restore checksum-matching local references; retain R2 copies')
    parser.add_argument('--include-shared',action='store_true')
    parser.add_argument('--limit',type=int,default=20)
    args=parser.parse_args()
    if not 1<=args.limit<=100:parser.error('Limit must be 1..100')
    path=args.manifest.resolve()
    if not path.is_relative_to((ROOT/'.findoc').resolve()):parser.error('Manifest must be under .findoc/')
    if path.exists():entries=json.loads(path.read_text(encoding='utf-8'))['entries'];skips=0
    else:
        if args.rollback:parser.error('Rollback requires an existing migration manifest')
        entries,skips=plan(limit=args.limit,include_shared=args.include_shared)
    if not args.apply:
        print(json.dumps({'mode':'DRY RUN','eligible':len(entries),'unavailable_or_unsafe':skips,
            'local_files_deleted':0,'database_writes':0,'cloud_calls':0}));return
    save_manifest(path,entries)
    counts={'changed':0,'unchanged':0,'failed':0}
    for entry in entries:
        try:counts[migrate_entry(entry,rollback=args.rollback)]+=1;entry.pop('error_type',None)
        except Exception as exc:
            counts['failed']+=1;entry['error_type']=type(exc).__name__
        finally:save_manifest(path,entries)
    print(json.dumps({'mode':'ROLLBACK' if args.rollback else 'COPY AND VERIFY',**counts,'local_files_deleted':0,'r2_objects_deleted':0}))
    if counts['failed']:sys.exit(1)


if __name__=='__main__':main()
