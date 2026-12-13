"""Durable reports in the existing owned, RLS-protected artifact table.

References stay server-side. Sources are reauthorized on every download.
"""
import uuid
from sqlalchemy import select
from app.db.models import FinWorkspaceArtifact,DocumentRecord,Conversation
from app.db.session import SessionLocal
from app.services import object_storage as storage

KIND='stored-report'


def _authorized(db,owner,document_ids,conversation_id):
    if conversation_id and not db.scalar(select(Conversation.id).where(
        Conversation.conversation_uid==conversation_id,Conversation.user_sub==owner)):
        return False
    if document_ids:
        allowed=set(db.scalars(select(DocumentRecord.document_uid).where(
            DocumentRecord.document_uid.in_(document_ids),DocumentRecord.owner_sub.in_((owner,'demo-public')))))
        if not set(document_ids)<=allowed:return False
    return True


def persist(path,owner,*,filename,media_type,document_ids=(),conversation_id=None):
    ids=sorted(set(document_ids))
    with SessionLocal() as db:
        if not _authorized(db,owner,ids,conversation_id):raise PermissionError('Report source unavailable')
    from app.services.storage_lifecycle import upload
    reference=upload(path,owner,kind='reports')
    with SessionLocal() as db:
        if not _authorized(db,owner,ids,conversation_id):raise PermissionError('Report source unavailable')
        row=FinWorkspaceArtifact(artifact_uid='FILE-'+uuid.uuid4().hex,owner_sub=owner,
            conversation_uid=conversation_id,kind=KIND,title=filename,document_ids_json=ids,
            payload_json={'storage_ref':reference,'sha256':storage.checksum(path),'media_type':media_type},pinned=False)
        db.add(row);db.commit()
        return row.artifact_uid


def list_reports(owner):
    with SessionLocal() as db:
        rows=db.scalars(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.owner_sub==owner,
            FinWorkspaceArtifact.kind==KIND).order_by(FinWorkspaceArtifact.id.desc()).limit(100))
        return [{'report_id':r.artifact_uid,'filename':r.title,'download_url':f'/api/storage/reports/{r.artifact_uid}/file',
                 'created_at':r.created_at.isoformat() if r.created_at else None}
                for r in rows if _authorized(db,owner,r.document_ids_json,r.conversation_uid)]


def download(report_id,owner):
    with SessionLocal() as db:
        row=db.scalar(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid==report_id,
            FinWorkspaceArtifact.owner_sub==owner,FinWorkspaceArtifact.kind==KIND))
        if not row or not _authorized(db,owner,row.document_ids_json,row.conversation_uid):return None
        path=storage.download_temporary(row.payload_json['storage_ref'],owner)
        return path,row.title,row.payload_json['media_type']
