"""Read-only original reconciliation; private details stay under .findoc.

Never remaps a record, retrieves private remote content, or deletes an original.
Filename matches are candidates only; byte-derived identities distinguish them.
"""
import argparse
from collections import Counter
from hashlib import sha1, sha256
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))


def reconcile(output):
    from sqlalchemy import select
    from app.db.scope import database_scope
    from app.db.models import DocumentRecord
    from app.db.session import SessionLocal
    from app.services import object_storage as storage
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT / '.findoc').resolve()) or output.exists():
        raise ValueError('Choose a new private .findoc report path')
    candidates = {}
    for directory in (ROOT / 'storage' / 'uploads', ROOT / 'data'):
        if directory.exists():
            for path in directory.rglob('*'):
                if path.is_file() and path.suffix.lower() in storage.SUFFIXES:
                    try:
                        storage._safe_local(path)
                        candidates.setdefault(path.name.casefold(), []).append(path)
                    except (PermissionError,FileNotFoundError):
                        pass
    rows = []
    with database_scope(system=True), SessionLocal() as db:
        records = db.scalars(select(DocumentRecord).order_by(DocumentRecord.id)).all()
        for row in records:
            if storage.is_remote(row.stored_path):
                continue
            try:
                storage._safe_local(row.stored_path)
                continue
            except (FileNotFoundError, PermissionError):
                pass
            matches = []
            for path in candidates.get(Path(row.filename).name.casefold(), []):
                digest = storage.checksum(path)
                partition = '' if row.owner_sub in (None, 'demo-public') else row.owner_sub + '|'
                uid = sha1(f'{partition}{row.filename}|{digest}'.encode()).hexdigest()[:20]
                legacy_uid = sha1(f'{row.filename}|{digest}'.encode()).hexdigest()[:20]
                matches.append({'path': str(path), 'sha256': digest, 'bytes': path.stat().st_size,
                                'owner_partitioned_identity_match': uid == row.document_uid,
                                'legacy_unpartitioned_identity_match': legacy_uid == row.document_uid})
            archive_matches=[]
            # Inspect the named latest source archive without extracting over the
            # project. A matching name alone never restores a record.
            archive=ROOT/'FinDoc_Source_20261106.zip'
            if archive.exists():
                with zipfile.ZipFile(archive) as bundle:
                    for member in bundle.infolist():
                        if member.is_dir() or Path(member.filename).name.casefold()!=Path(row.filename).name.casefold():
                            continue
                        candidate={'archive':archive.name,'member':member.filename,'bytes':member.file_size}
                        if 0<member.file_size<=storage.MAX_BYTES and not member.flag_bits&1:
                            digest=sha256();total=0
                            with bundle.open(member) as stream:
                                while block:=stream.read(1024*1024):
                                    total+=len(block)
                                    if total>storage.MAX_BYTES:raise ValueError('Archive candidate exceeds bounded review limit')
                                    digest.update(block)
                            value=digest.hexdigest()
                            partition='' if row.owner_sub in (None,'demo-public') else row.owner_sub+'|'
                            candidate.update(sha256=value,
                                owner_partitioned_identity_match=sha1(f'{partition}{row.filename}|{value}'.encode()).hexdigest()[:20]==row.document_uid,
                                legacy_unpartitioned_identity_match=sha1(f'{row.filename}|{value}'.encode()).hexdigest()[:20]==row.document_uid)
                        archive_matches.append(candidate)
            state = ('owner_missing_identity_candidate' if not row.owner_sub and matches
                     else 'identity_candidate_requires_review' if any(m['owner_partitioned_identity_match'] for m in matches)
                     else 'legacy_identity_requires_owner_review' if any(m['legacy_unpartitioned_identity_match'] for m in matches)
                     else 'filename_only_insufficient' if matches
                     else 'archive_identity_candidate_requires_review' if any(m.get('owner_partitioned_identity_match') or m.get('legacy_unpartitioned_identity_match') for m in archive_matches)
                     else 'archive_filename_only_insufficient' if archive_matches else 'original_not_found')
            rows.append({'document_id': row.document_uid, 'owner': row.owner_sub,
                         'stored_reference': row.stored_path, 'filename': row.filename,
                         'state': state, 'candidates': matches, 'archive_candidates':archive_matches,
                         'metadata_changed': False})
    report = {'schema': 1, 'mode': 'READ_ONLY', 'records_changed': 0,
              'files_deleted': 0, 'counts': dict(Counter(r['state'] for r in rows)), 'unresolved': rows}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('mode', 'records_changed', 'files_deleted', 'counts')}))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    reconcile(parser.parse_args().output)
