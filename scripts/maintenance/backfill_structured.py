from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import select

# scripts/ is outside backend/, so make the FastAPI package importable when this
# file is launched directly by setup.ps1 on Windows.
ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.init_db import create_app_tables
from app.db.models import DocumentQuality, DocumentRecord
from app.db.session import SessionLocal
from app.services.structured_extraction_service import structured_extractor
from app.db.scope import maintenance
from app.data.capstone import POLICY_IDS


@maintenance
def main() -> int:
    create_app_tables()
    with SessionLocal() as db:
        docs = list(db.scalars(select(DocumentRecord).order_by(DocumentRecord.created_at)).all())
        ready = set(db.scalars(select(DocumentQuality.document_uid)).all())

    pending = [doc for doc in docs if doc.document_uid not in ready and doc.document_uid not in POLICY_IDS]
    print(f"[FinDoc] Structured backfill: {len(pending)} document(s) pending")

    failures = 0
    for doc in pending:
        try:
            result = structured_extractor.extract(doc.document_uid)
            print(
                f"[OK] {doc.filename}: "
                f"metrics={result.get('metrics', 0)} "
                f"segments={result.get('segments', 0)} "
                f"risks={result.get('risks', 0)}"
            )
        except Exception as exc:
            failures += 1
            print(f"[WARN] {doc.filename}: {exc}")

    # A document that cannot be normalized should not stop the whole platform:
    # RAG remains available for that document and its warning is visible in the UI.
    # The import/runtime failure that previously stopped setup is still fatal because
    # it occurs before this loop and will naturally produce a non-zero process exit.
    if failures:
        print(f"[FinDoc] Structured backfill completed with {failures} document warning(s).")
    else:
        print("[FinDoc] Structured backfill completed successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
