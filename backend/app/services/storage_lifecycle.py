"""Owner-bound recovery ledger and conservative, non-destructive inventory.

No new table/permission bypass. Existing FORCE-RLS workspace artifacts hold
internal intents, which are never exposed as charts. No garbage collection is
performed: an unreferenced object is a review candidate, not proof of safe purge.
"""
from datetime import datetime, timezone
import uuid
from sqlalchemy import select
from app.db.models import DocumentRecord, FinWorkspaceArtifact, IngestionJob
from app.db.session import SessionLocal
from app.services import object_storage as storage

KIND = 'storage-intent'
INTERNAL_KINDS = ('stored-report', KIND, 'portfolio-checkup', 'company-compare', 'history-meta')   # page history is not a Fin widget
MIN_REVIEW_AGE_DAYS = 30


def _now():
    return datetime.now(timezone.utc)


def upload(path, owner, *, kind='uploads'):
    storage._owner(owner, write=True)

    def record(reference, digest, size):
        with SessionLocal() as db:
            db.add(FinWorkspaceArtifact(
                artifact_uid='STORE-' + uuid.uuid4().hex, owner_sub=owner,
                kind=KIND, title='Private storage recovery intent',
                document_ids_json=[], pinned=False,
                payload_json={'reference': reference, 'sha256': digest, 'bytes': size,
                              'category': kind, 'planned_at': _now().isoformat(),
                              'state': 'planned', 'automatic_purge': False}))
            db.commit()

    try:
        return storage.upload(path, owner, kind=kind, on_planned=record)
    except (PermissionError, ValueError, storage.StorageUnavailable):
        raise
    except Exception:
        # SQL exceptions may contain bound private references. Never surface them.
        raise storage.StorageUnavailable('Storage recovery ledger unavailable; upload not handed off') from None


def retire(db, owner, reference, *, reason):
    """Call in the same transaction as removing the document metadata."""
    if not storage.is_remote(reference):
        return
    storage._owner(owner, write=True)
    storage._key(reference, owner, write=True)
    # A prior object can predate this ledger. Retain its reference as a hold.
    db.add(FinWorkspaceArtifact(
        artifact_uid='STORE-' + uuid.uuid4().hex, owner_sub=owner, kind=KIND,
        title='Retired private original; retention review required',
        document_ids_json=[], pinned=False,
        payload_json={'reference': reference, 'retired_at': _now().isoformat(),
                      'state': 'retained', 'reason': reason,
                      'automatic_purge': False}))


def inventory(owner, objects, *, now=None):
    """Reconcile owner-listed objects against fresh SQL. No writes or deletion.

    A retirement hold wins over age, including for conversations/audits whose
    historical references must be preserved. Unknown timestamps are never aged.
    The caller must finish pagination before interpreting missing objects.
    """
    storage._owner(owner)
    now = now or _now()
    with SessionLocal() as db:
        live = set(db.scalars(select(DocumentRecord.stored_path).where(DocumentRecord.owner_sub == owner)))
        live.update(db.scalars(select(IngestionJob.stored_path).where(IngestionJob.user_sub == owner)))
        artifacts = db.scalars(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.owner_sub == owner)).all()
        for row in artifacts:
            if row.kind == 'stored-report':
                live.add((row.payload_json or {}).get('storage_ref'))
        intents = {}
        for row in artifacts:
            if row.kind == KIND:
                payload = row.payload_json or {}
                ref = payload.get('reference')
                # Once retired, never discard the hold because of another intent.
                if ref not in intents or payload.get('state') == 'retained':
                    intents[ref] = payload
    report = []
    for obj in objects:
        ref = obj['reference']
        storage._key(ref, owner)
        intent = intents.get(ref, {})
        modified = obj.get('last_modified')
        age = None
        try:
            stamp = datetime.fromisoformat(modified)
            if stamp.tzinfo is not None:
                age = (now - stamp).total_seconds() / 86400
        except (TypeError, ValueError):
            pass
        state = ('referenced' if ref in live else 'retention_hold' if intent.get('state') == 'retained'
                 else 'unknown_legacy' if not intent else 'unverified_age' if age is None
                 else 'recent_unattached' if age < MIN_REVIEW_AGE_DAYS else 'orphan_review_candidate')
        report.append({'reference': ref, 'bytes': obj.get('bytes'), 'state': state,
                       'age_days': round(age, 2) if age is not None else None,
                       'automatic_purge': False})
    return report
