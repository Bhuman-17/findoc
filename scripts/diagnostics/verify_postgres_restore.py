"""Read-only source backup and restore into a uniquely owned disposable local DB.

Never restore into the source database. Credentials stay in subprocess environment,
not arguments or receipts. The private dump belongs under ignored .findoc only.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
import uuid

import psycopg
from psycopg import sql
from app.db.session import engine


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--pg-bin',type=Path,required=True)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[2]
    target='findoc_qa_restore_'+uuid.uuid4().hex[:12]
    url=engine.url
    if url.host not in ('127.0.0.1','localhost') or not url.database or target==url.database:
        raise RuntimeError('This diagnostic permits local source databases only.')
    if not re.fullmatch(r'findoc_qa_restore_[0-9a-f]{12}',target):
        raise RuntimeError('Disposable database identifier failed validation.')
    dump_exe=(args.pg_bin/'pg_dump.exe').resolve()
    restore_exe=(args.pg_bin/'pg_restore.exe').resolve()
    if not dump_exe.is_file() or not restore_exe.is_file():
        raise RuntimeError('Matching installed PostgreSQL client tools are required.')
    out=root/'.findoc'/'platform-20261025'/'restore-check'
    out.mkdir(parents=True,exist_ok=True)
    dump=out/(target+'.dump')
    receipt={'mode':'consistent read-only source snapshot; restore into a uniquely named local disposable database',
        'source_unchanged_by_diagnostic':True,'test_database':target,'restored':False,'cleanup':False}
    environment={**os.environ,'PGPASSWORD':url.password or '', 'PGCLIENTENCODING':'UTF8'}
    connection={'host':url.host,'port':url.port or 5432,'user':url.username,'password':url.password,'connect_timeout':10}
    common=['--host',url.host,'--port',str(url.port or 5432),'--username',url.username,'--no-password']
    created=False
    def counts(conn):
        names=[r[0] for r in conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name")]
        return {name:conn.execute(sql.SQL('SELECT count(*) FROM public.{}').format(sql.Identifier(name))).fetchone()[0] for name in names}
    try:
        with psycopg.connect(dbname=url.database,autocommit=True,**connection) as source:
            source.execute('BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            snapshot=source.execute('SELECT pg_export_snapshot()').fetchone()[0]
            receipt['source_table_counts']=counts(source)
            receipt['source_version']=source.execute('SHOW server_version').fetchone()[0]
            with (out/'dump.log').open('wb') as log:
                subprocess.run([str(dump_exe),*common,'--dbname',url.database,'--format=custom','--snapshot',snapshot,'--file',str(dump)],
                    env=environment,stdout=log,stderr=log,check=True,timeout=300)
        with dump.open('rb') as raw:receipt['dump_sha256']=hashlib.file_digest(raw,'sha256').hexdigest()
        with psycopg.connect(dbname='postgres',autocommit=True,**connection) as control:
            if control.execute('SELECT 1 FROM pg_database WHERE datname=%s',(target,)).fetchone():
                raise RuntimeError('Disposable target already exists; refusing to reuse it.')
            control.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(target)))
            created=True
        with (out/'restore.log').open('wb') as log:
            subprocess.run([str(restore_exe),*common,'--dbname',target,'--no-owner','--no-privileges','--exit-on-error',str(dump)],
                env=environment,stdout=log,stderr=log,check=True,timeout=300)
        with psycopg.connect(dbname=target,**connection) as restored:
            if restored.execute('SELECT current_database()').fetchone()[0]!=target:
                raise RuntimeError('Restore connection is not the disposable database.')
            receipt['restored_table_counts']=counts(restored)
        receipt['restored']=receipt['restored_table_counts']==receipt['source_table_counts']
        if not receipt['restored']:raise RuntimeError('Restored table counts differ from the exported snapshot.')
    except Exception as exc:
        receipt['error_type']=type(exc).__name__
    finally:
        if created:
            # This identifier was generated and CREATEd by this execution only.
            # Source database equality and the exact QA prefix were checked above.
            try:
                with psycopg.connect(dbname='postgres',autocommit=True,**connection) as control:
                    control.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(target)))
                receipt['cleanup']=True
            except Exception as exc:receipt['cleanup_error_type']=type(exc).__name__
        (out/'receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    print(json.dumps({'restored':receipt['restored'],'cleanup':receipt['cleanup'],
        'tables_checked':len(receipt.get('source_table_counts',{})),'error_type':receipt.get('error_type')}))
    return 0 if receipt['restored'] and receipt['cleanup'] else 1


if __name__=='__main__':raise SystemExit(main())
