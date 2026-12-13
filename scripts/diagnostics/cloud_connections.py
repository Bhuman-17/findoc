"""Explicit live, synthetic-only R2/Redis roundtrip. Never prints connection data.

This does NOT replace authenticated Auth0 document/UI acceptance. Only objects
and keys created by this invocation are removed. Existing files remain untouched.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))


def run():
    from app.services import object_storage as storage,cache_service as cache
    from app.db.scope import database_scope
    from reportlab.pdfgen import canvas
    from tempfile import TemporaryDirectory
    result={'created_at':datetime.now(timezone.utc).isoformat(),'scope':'live transports; synthetic files and temporary cache values only',
            'authenticated_auth0_upload':'PENDING','r2':{},'redis':{}}
    owner='diagnostic-'+uuid.uuid4().hex
    with database_scope(owner),TemporaryDirectory(prefix='findoc-cloud-probe-') as temp:
        reference=None
        try:
            pdf=Path(temp)/'synthetic-statement.pdf'
            document=canvas.Canvas(str(pdf));document.drawString(50,790,'Synthetic QA Company - Financial Statement FY2025')
            document.drawString(50,765,'Revenue: INR 100 million. Expenses: INR 75 million. Operating profit: INR 25 million.')
            document.drawString(50,740,'Test evidence only. No actual company or private user data.');document.save()
            started=time.perf_counter();reference=storage.upload(pdf,owner,kind='diagnostics')
            result['r2']['upload_ms']=round((time.perf_counter()-started)*1000,3)
            result['r2']['exists']=storage.exists(reference,owner)
            started=time.perf_counter()
            with storage.materialize(reference,owner) as restored:
                result['r2']['checksum_matches']=storage.checksum(pdf)==storage.checksum(restored)
                import fitz
                with fitz.open(restored) as doc:
                    result['r2']['pdf_pages']=len(doc)
                    result['r2']['financial_text_preserved']='INR 100 million' in doc[0].get_text()
            result['r2']['download_ms']=round((time.perf_counter()-started)*1000,3)
            result['r2']['owner_listing_contains_object']=any(o['reference']==reference for o in storage.list_objects(owner)['objects'])
            with database_scope('other-diagnostic-owner'):
                try:storage.metadata(reference,owner)
                except PermissionError:result['r2']['cross_owner_denied_before_transport']=True
            result['r2']['status']='PASS' if all(result['r2'].get(k) for k in ('exists','checksum_matches','financial_text_preserved','owner_listing_contains_object','cross_owner_denied_before_transport')) else 'FAIL'
        except Exception as exc:
            result['r2'].update(status='FAIL',error_type=type(exc).__name__)
        finally:
            if reference:
                try:
                    storage.delete(reference,owner)
                    result['r2']['own_test_object_removed']=not storage.exists(reference,owner)
                except Exception as exc:result['r2']['cleanup_error_type']=type(exc).__name__
        identity={'nonce':uuid.uuid4().hex,'source_version':'synthetic-v1'}
        try:
            started=time.perf_counter();result['redis']['ping']=bool(cache.client().ping())
            result['redis']['ping_ms']=round((time.perf_counter()-started)*1000,3)
            started=time.perf_counter();written=cache.put('connection-test',identity,{'synthetic_value':42},ttl=60,owner=owner)
            result['redis']['write_read_matches']=written and cache.get('connection-test',identity,owner=owner)=={'synthetic_value':42}
            result['redis']['set_get_ms']=round((time.perf_counter()-started)*1000,3)
            with database_scope('other-diagnostic-owner'):
                try:cache.get('connection-test',identity,owner=owner)
                except PermissionError:result['redis']['cross_owner_denied_before_transport']=True
            result['redis']['status']='PASS' if result['redis']['ping'] and result['redis']['write_read_matches'] else 'FAIL'
        except Exception as exc:result['redis'].update(status='FAIL',error_type=type(exc).__name__)
        finally:
            try:
                cache.invalidate('connection-test',identity,owner=owner)
                result['redis']['own_test_key_removed']=cache.get('connection-test',identity,owner=owner) is None
            except Exception as exc:result['redis']['cleanup_error_type']=type(exc).__name__
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Explicit authorized real cloud I/O; synthetic payloads only')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not args.live:parser.error('Use --live for explicitly authorized connectivity testing')
    result=run()
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
    sys.exit(0 if all(result[k]['status']=='PASS' for k in ('r2','redis')) else 1)
