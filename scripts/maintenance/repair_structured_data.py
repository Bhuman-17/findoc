from __future__ import annotations

import sys
from pathlib import Path
from sqlalchemy import delete, select

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.init_db import create_app_tables
from app.db.models import DocumentMetric, DocumentQuality, DocumentRecord, DocumentRisk, DocumentSegment
from app.db.session import SessionLocal
from app.services.structured_extraction_service import structured_extractor
from app.db.scope import maintenance
from app.data.capstone import POLICY_IDS


@maintenance
def main() -> int:
    create_app_tables()
    with SessionLocal() as db:
        docs=list(db.scalars(select(DocumentRecord).where(DocumentRecord.document_uid.not_in(POLICY_IDS)).order_by(DocumentRecord.created_at)).all())
    print(f"[FinDoc v6.2] Rebuilding structured intelligence for {len(docs)} document(s) from existing chunks. PDFs are NOT reparsed and pgvector is NOT rebuilt.")
    failures=0
    for doc in docs:
        try:
            with SessionLocal() as db:
                db.execute(delete(DocumentMetric).where(DocumentMetric.document_uid==doc.document_uid))
                db.execute(delete(DocumentSegment).where(DocumentSegment.document_uid==doc.document_uid))
                db.execute(delete(DocumentRisk).where(DocumentRisk.document_uid==doc.document_uid))
                db.execute(delete(DocumentQuality).where(DocumentQuality.document_uid==doc.document_uid))
                db.commit()
            result=structured_extractor.extract(doc.document_uid)
            print(f"[OK] {doc.filename}: metrics={result.get('metrics',0)} segments={result.get('segments',0)} risks={result.get('risks',0)}")
        except Exception as exc:
            failures+=1; print(f"[WARN] {doc.filename}: {exc}")
    if failures:
        print(f"[FinDoc v6.2] Repair completed with {failures} warning(s). RAG remains available for those documents.")
    else:
        print("[FinDoc v6.2] Structured intelligence repair completed successfully.")
    return 0

if __name__ == "__main__": raise SystemExit(main())
