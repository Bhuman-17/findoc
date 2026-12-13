from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, inspect, select, text

from app.core.settings import PROJECT_ROOT, settings
from app.db.models import (
    DocumentChunk,
    DocumentMetric,
    DocumentQuality,
    DocumentRecord,
    DocumentRisk,
    DocumentSegment,
    IngestionJob,
    ResearchArtifact,
    WatchlistEntry,
)
from app.db.session import SessionLocal, engine

logger = logging.getLogger(__name__)


def _vector_table_name() -> str:
    table = f"data_{settings.vector_table}"
    if not re.fullmatch(r"[A-Za-z0-9_]+", table):
        raise ValueError("Unsafe pgvector table name")
    return table


def _delete_vector_rows(document_uids: list[str]) -> int:
    """Remove pgvector nodes belonging to the knowledge base.

    LlamaIndex PGVectorStore versions expose both ``node_id`` and JSON metadata in
    slightly different schemas. We introspect the physical table and use every
    available deterministic selector rather than assuming one package version.
    """
    if not document_uids:
        return 0
    table = _vector_table_name()
    inspector = inspect(engine)
    try:
        columns = {c["name"] for c in inspector.get_columns(table)}
    except Exception:
        return 0
    conditions: list[str] = []
    params: dict[str, Any] = {}
    metadata_col = next((c for c in ("metadata_", "metadata", "metadata_json") if c in columns), None)
    for idx, uid in enumerate(document_uids):
        params[f"uid_{idx}"] = uid
        params[f"prefix_{idx}"] = f"{uid}-%"
        per_uid: list[str] = []
        if "node_id" in columns:
            per_uid.append(f'"node_id" LIKE :prefix_{idx}')
        if metadata_col:
            per_uid.append(f'CAST("{metadata_col}" AS JSONB) ->> \'document_id\' = :uid_{idx}')
        if per_uid:
            conditions.append("(" + " OR ".join(per_uid) + ")")
    if not conditions:
        raise RuntimeError(f"Could not identify document ownership columns in pgvector table {table}")
    with engine.begin() as conn:
        result = conn.execute(text(f'DELETE FROM "{table}" WHERE ' + " OR ".join(conditions)), params)
        return int(result.rowcount or 0)


def _safe_remove_source(path_text: str) -> bool:
    """Delete only user-uploaded source files, never bundled project datasets."""
    if not path_text:
        return False
    try:
        path = Path(path_text).resolve()
        upload_root = (PROJECT_ROOT / "storage" / "uploads").resolve()
        if path.is_file() and path.is_relative_to(upload_root):
            path.unlink()
            return True
    except Exception as exc:
        logger.warning("Could not remove uploaded source %s: %s", path_text, exc)
    return False


def _remove_llamaparse_cache(path_text: str) -> int:
    if not path_text:
        return 0
    root = PROJECT_ROOT / "storage" / "llamaparse"
    stem = Path(path_text).stem
    removed = 0
    try:
        for folder in root.glob(f"{stem}-*"):
            if folder.is_dir():
                shutil.rmtree(folder, ignore_errors=False)
                removed += 1
    except Exception as exc:
        logger.warning("Could not remove LlamaParse cache for %s: %s", path_text, exc)
    return removed


def delete_knowledge_base(document_uid: str) -> dict[str, Any] | None:
    """Delete one visible knowledge base and every retrieval/structured artifact it owns.

    Older development builds could leave duplicate DocumentRecord rows for the same
    filename. Deleting the visible knowledge base removes all of those duplicates so an
    older copy cannot reappear after refresh. Historical conversations and query audits
    are intentionally retained for traceability; their old source links may no longer open.
    """
    with SessionLocal() as db:
        target = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == document_uid))
        if not target:
            return None
        filename = target.filename
        records = list(db.scalars(
            select(DocumentRecord).where(func.lower(DocumentRecord.filename) == filename.lower(),
                                         DocumentRecord.owner_sub == target.owner_sub)
        ).all())
        uids = [r.document_uid for r in records]
        stored_paths = [r.stored_path for r in records if r.stored_path]
        owner = target.owner_sub

    vector_rows = _delete_vector_rows(uids)

    with SessionLocal() as db:
        from app.services.storage_lifecycle import retire
        for reference in set(stored_paths):
            retire(db, owner, reference, reason='document_metadata_deleted')
        deleted = {
            "chunks": int((db.execute(delete(DocumentChunk).where(DocumentChunk.document_uid.in_(uids))).rowcount or 0)),
            "metrics": int((db.execute(delete(DocumentMetric).where(DocumentMetric.document_uid.in_(uids))).rowcount or 0)),
            "segments": int((db.execute(delete(DocumentSegment).where(DocumentSegment.document_uid.in_(uids))).rowcount or 0)),
            "risks": int((db.execute(delete(DocumentRisk).where(DocumentRisk.document_uid.in_(uids))).rowcount or 0)),
            "quality_rows": int((db.execute(delete(DocumentQuality).where(DocumentQuality.document_uid.in_(uids))).rowcount or 0)),
            "research_artifacts": 0,
            "watchlist_rows": int((db.execute(delete(WatchlistEntry).where(WatchlistEntry.document_uid.in_(uids))).rowcount or 0)),
        }
        from app.db.init_db import table_available
        if table_available("findoc_document_table_rows"):
            from app.db.models import DocumentTableRow
            deleted["table_rows"] = int((db.execute(delete(DocumentTableRow).where(DocumentTableRow.document_uid.in_(uids))).rowcount or 0))
        if table_available("findoc_pinned_charts"):
            from app.db.models import PinnedChart
            deleted["pinned_charts"] = int((db.execute(delete(PinnedChart).where(PinnedChart.document_uid.in_(uids))).rowcount or 0))
        artifact_ids = [a.id for a in db.scalars(select(ResearchArtifact)).all() if any(uid in (a.document_ids_json or []) for uid in uids)]
        if artifact_ids:
            deleted["research_artifacts"] = int((db.execute(delete(ResearchArtifact).where(ResearchArtifact.id.in_(artifact_ids))).rowcount or 0))
        if stored_paths:
            deleted["ingestion_jobs"] = int((db.execute(delete(IngestionJob).where(IngestionJob.stored_path.in_(stored_paths))).rowcount or 0))
        else:
            deleted["ingestion_jobs"] = 0
        deleted["document_records"] = int((db.execute(delete(DocumentRecord).where(DocumentRecord.document_uid.in_(uids))).rowcount or 0))
        db.commit()

    source_files = sum(1 for path in set(stored_paths) if _safe_remove_source(path))
    parse_caches = sum(_remove_llamaparse_cache(path) for path in set(stored_paths))
    return {
        "deleted": True,
        "document_id": document_uid,
        "filename": filename,
        "document_ids_removed": uids,
        "vector_rows": vector_rows,
        "source_files": source_files,
        "llamaparse_caches": parse_caches,
        **deleted,
        "history_retained": True,
    }
