from __future__ import annotations

import logging
import time
import anyio
from functools import partial
from functools import wraps
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import IngestionJob
from app.db.session import SessionLocal
from app.services.ingestion_service import persist_chunks
from app.services import object_storage

logger = logging.getLogger(__name__)
_BACKGROUND_WORKERS = anyio.CapacityLimiter(4)
_PENDING_BACKGROUND = set()


async def run_ingestion_background(function, job_uid, *args, **kwargs):
    """Separate bounded workers: parsing/polling never occupies the ASGI request pool.

    The existing owned heavy queue still enforces its global work limit. Jobs
    waiting for one of these workers remain durable and must not be mistaken
    for a crashed worker by the stale-job check.
    """
    _PENDING_BACKGROUND.add(job_uid)
    try:
        await anyio.to_thread.run_sync(partial(function, job_uid, *args, **kwargs), limiter=_BACKGROUND_WORKERS)
    finally:
        _PENDING_BACKGROUND.discard(job_uid)
STALE_AFTER_S = 600     # a running job writes progress every few seconds; 10 quiet minutes means its worker is gone


def _serialize(row: IngestionJob) -> dict[str, Any]:
    return {
        "job_id": row.job_uid,
        "filename": row.filename,
        "status": row.status,
        "stage": row.stage,
        "progress": int(row.progress or 0),
        "message": row.message,
        "error": row.error,
        "result": row.result_json,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def create_ingestion_job(*, user_sub: str, filename: str, stored_path: str) -> dict[str, Any]:
    job_uid = f"ING-{uuid.uuid4().hex[:18].upper()}"
    with SessionLocal() as db:
        row = IngestionJob(
            job_uid=job_uid,
            user_sub=user_sub,
            filename=filename,
            stored_path=stored_path,
            status="queued",
            stage="uploaded",
            progress=5,
            message="Upload stored securely. Waiting for ingestion worker.",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return _serialize(row)


def get_ingestion_job(job_uid: str, user_sub: str | None = None) -> dict[str, Any] | None:
    with SessionLocal() as db:
        stmt = select(IngestionJob).where(IngestionJob.job_uid == job_uid)
        if user_sub is not None:
            stmt = stmt.where(IngestionJob.user_sub == user_sub)
        row = db.scalar(stmt)
        # A job whose worker died (server restart) stops updating. Under the production role the startup recovery
        # cannot see other users' jobs, so the owner's own status read marks it failed and retryable instead of
        # leaving "running"/"queued" forever (live 13 Nov: a 384-page report stopped at page 282 on a restart).
        # A job waiting in the heavy-job queue refreshes its "in line" message every few seconds, so 10 quiet
        # minutes mean its worker is gone there too (MASTER RUN 3: queued jobs never stay stuck after a restart).
        if row is not None and row.updated_at is not None and row.status in ("running", "queued"):
            updated = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=timezone.utc)
            if row.job_uid not in _PENDING_BACKGROUND and (datetime.now(timezone.utc) - updated).total_seconds() > STALE_AFTER_S:
                row.status, row.stage = "failed", "interrupted"
                row.message = "The server restarted while this document was being read. Press Retry to read it again."
                row.error = "Interrupted by a server restart."
                row.updated_at = datetime.now(timezone.utc)
                db.commit()
        if not row:
            return None
        out = _serialize(row)
        if row.status == "queued":
            from app.services import heavy_queue
            out["queue"] = heavy_queue.position(job_uid)
        return out


def update_ingestion_job(
    job_uid: str,
    *,
    status: str | None = None,
    stage: str | None = None,
    progress: int | None = None,
    message: str | None = None,
    error: str | None = None,
    result: dict[str, Any] | None = None,
) -> None:
    with SessionLocal() as db:
        row = db.scalar(select(IngestionJob).where(IngestionJob.job_uid == job_uid))
        if not row:
            return
        if status is not None:
            row.status = status
        if stage is not None:
            row.stage = stage
        if progress is not None:
            row.progress = max(0, min(100, int(progress)))
        if message is not None:
            row.message = message[:500]
        if error is not None:
            row.error = error[:8000]
        if result is not None:
            # The upload's content hash (B-11 duplicate check) survives the worker writing its final result.
            digest = (row.result_json or {}).get("content_sha256") if isinstance(row.result_json, dict) else None
            row.result_json = {**result, "content_sha256": digest} if digest and "content_sha256" not in result else result
        row.updated_at = datetime.now(timezone.utc)
        db.commit()


def find_duplicate_upload(user_sub: str, content_sha256: str) -> dict[str, Any] | None:
    """B-11: the user's existing, still-present report with exactly these bytes (any filename), or None."""
    from app.db.models import DocumentRecord
    with SessionLocal() as db:
        jobs = db.scalars(select(IngestionJob).where(IngestionJob.user_sub == user_sub, IngestionJob.status == "completed")
                          .order_by(IngestionJob.id.desc()).limit(300)).all()
        for job in jobs:
            result = job.result_json if isinstance(job.result_json, dict) else {}
            uid = result.get("document_uid") or result.get("document_id")    # the worker writes document_uid
            if result.get("content_sha256") != content_sha256 or not uid:
                continue
            doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == uid,
                                                         DocumentRecord.owner_sub == user_sub))
            if doc is not None:
                return {"document_id": doc.document_uid, "filename": doc.filename, "company_name": doc.company_name}
    return None


def completed_duplicate_job(*, user_sub: str, filename: str, duplicate: dict[str, Any], content_sha256: str) -> dict[str, Any]:
    """A job that is already complete and points at the existing report: every upload caller simply opens it."""
    job = create_ingestion_job(user_sub=user_sub, filename=filename, stored_path="duplicate-of:" + duplicate["document_id"])
    update_ingestion_job(job["job_id"], status="completed", stage="complete", progress=100,
                         message=f"Already uploaded — this is the same file as “{duplicate['filename']}”. Opened the existing report.",
                         result={"document_id": duplicate["document_id"], "duplicate": True, "content_sha256": content_sha256,
                                 "company_name": duplicate.get("company_name")})
    return get_ingestion_job(job["job_id"], user_sub) or job


def owned_ingestion(fn):
    @wraps(fn)
    def wrapped(job_uid,path,filename,owner_sub=None):
        from app.db.scope import database_scope
        with database_scope(system=True),SessionLocal() as db:
            job=db.scalar(select(IngestionJob).where(IngestionJob.job_uid==job_uid))
        if job is None and owner_sub:
            # Production role findoc_app: the system scope only bypasses row security for the table owner, so the
            # job is read as its owner instead (live 13 Nov: every upload stayed "queued" after the switch).
            with database_scope(owner_sub),SessionLocal() as db:
                job=db.scalar(select(IngestionJob).where(IngestionJob.job_uid==job_uid,IngestionJob.user_sub==owner_sub))
        if job is None or not job.user_sub or job.stored_path!=path or job.filename!=filename:
            logger.warning('Ingestion job %s could not be loaded for processing', job_uid)
            raise PermissionError('Ingestion source/owner mismatch')
        owner=job.user_sub
        from app.services import heavy_queue
        with database_scope(owner):
            queued_at = time.perf_counter()
            def waiting(pos):
                update_ingestion_job(job_uid, status="queued", stage="queued", progress=3,
                                     message=(pos or {}).get("text") or "Waiting for another job to finish. It will start automatically.")
            def cancelled():
                with SessionLocal() as db:
                    row=db.scalar(select(IngestionJob).where(IngestionJob.job_uid==job_uid))
                    return row is None or row.stage=="cancelled"
            with heavy_queue.slot("report", owner, job_uid, on_wait=waiting, should_stop=cancelled) as ok:
                if not ok:
                    update_ingestion_job(job_uid, status="failed", stage="cancelled", progress=100,
                                         message="Cancelled before it started. Press Retry to read it.", error="Cancelled by the user.")
                    return None
                logger.info("ingestion_queue job=%s wait_s=%.3f", job_uid, time.perf_counter()-queued_at)
                return fn(job_uid,path,filename)
    return wrapped


import threading as _threading
from contextlib import contextmanager as _contextmanager
_INGESTION_GATE = None
_INGESTION_GATE_LOCK = _threading.Lock()


@_contextmanager
def _ingestion_slot(job_uid):
    """MAX_CONCURRENT_INGESTIONS=1 on the 512 MB plan: later uploads wait in a queue (status
    'queued' with a plain message) instead of parsing several large PDFs at once."""
    from app.core.settings import settings
    global _INGESTION_GATE
    limit = settings.max_concurrent_ingestions
    if not limit:
        yield
        return
    with _INGESTION_GATE_LOCK:
        if _INGESTION_GATE is None:
            _INGESTION_GATE = _threading.BoundedSemaphore(limit)
    if not _INGESTION_GATE.acquire(blocking=False):
        try:
            update_ingestion_job(job_uid, status="queued", stage="queued", progress=3,
                                 message="Waiting for another document to finish reading. It will start automatically.")
        except Exception:
            pass
        _INGESTION_GATE.acquire()
    try:
        yield
    finally:
        _INGESTION_GATE.release()


@owned_ingestion
def run_ingestion_job(job_uid: str, path: str, original_filename: str) -> None:
    """Run one complete document ingestion outside the request-response lifecycle.

    Status is persisted in PostgreSQL so browser refreshes do not lose progress.
    """
    started = time.perf_counter()
    previous_stage = None
    stage_started = started
    try:
        update_ingestion_job(
            job_uid,
            status="running",
            stage="uploaded",
            progress=7,
            message="Upload stored securely. Starting financial document pipeline.",
        )

        def progress(stage: str, percent: int, message: str) -> None:
            nonlocal previous_stage, stage_started
            if stage != previous_stage:
                now = time.perf_counter()
                logger.info("ingestion_stage job=%s stage=%s previous=%s previous_s=%.3f elapsed_s=%.3f",
                            job_uid, stage, previous_stage, now-stage_started, now-started)
                previous_stage, stage_started = stage, now
            update_ingestion_job(
                job_uid,
                status="running",
                stage=stage,
                progress=percent,
                message=message,
            )

        with SessionLocal() as _db:
            _job = _db.scalar(select(IngestionJob).where(IngestionJob.job_uid == job_uid))
            if _job is None:raise PermissionError('Ingestion job unavailable')
            owner_sub = _job.user_sub
        if object_storage.is_remote(path):
            with object_storage.materialize(path, owner_sub) as local_path:
                result = persist_chunks(local_path, original_filename, attempt_vector=True,
                    progress_callback=progress, owner_sub=owner_sub, storage_ref=path)
        else:
            # Existing local jobs and their persisted identities remain compatible.
            result = persist_chunks(Path(path), original_filename, attempt_vector=True,
                progress_callback=progress, owner_sub=owner_sub)
        warnings: list[str] = list(result.get("extraction_warnings") or [])
        if not result.get("vector_indexed"):
            warnings.append("Azure embedding / pgvector indexing did not complete; lexical retrieval remains available.")
        structured = result.get("structured") or {}
        warnings.extend(str(x) for x in (structured.get("warnings") or []) if x)
        if not structured.get("metrics"):
            warnings.append("No normalized financial metrics were extracted; document RAG remains available.")
        result["ingestion_warnings"] = list(dict.fromkeys(warnings))
        update_ingestion_job(
            job_uid,
            status="completed",
            stage="complete",
            progress=100,
            message="Financial intelligence workspace is ready.",
            result=result,
        )
    except Exception as exc:
        from app.services.ingestion_service import DocumentTooLarge
        too_large = isinstance(exc, DocumentTooLarge)
        if too_large:
            logger.info("Document ingestion job %s refused: over the page limit", job_uid)
        else:
            logger.exception("Document ingestion job %s failed", job_uid)
        update_ingestion_job(
            job_uid,
            status="failed",
            stage="too_large" if too_large else "failed",
            progress=100,
            message=str(exc) if too_large else "Document ingestion failed.",
            error=str(exc),
        )


from app.db.scope import maintenance

@maintenance
def recover_interrupted_jobs() -> list[tuple[str, str, str]]:
    """Requeue recoverable uploads on startup; restart source safely from its stored file.

    This is a whole-file retry, NOT yet page-checkpoint resume. The original record
    and ownership remain intact and status makes that limitation transparent.
    """
    resume = []
    with SessionLocal() as db:
        rows = list(db.scalars(select(IngestionJob).where(IngestionJob.status.in_(['queued','running']))).all())
        for row in rows:
            try:
                available = object_storage.exists(row.stored_path, row.user_sub) if object_storage.is_remote(row.stored_path) else Path(row.stored_path).is_file()
            except object_storage.StorageUnavailable:
                # A transient outage must not mark a durable original as lost.
                row.status='failed'; row.stage='storage_unavailable'
                row.message='Private storage temporarily unavailable; retry this saved upload.'
                row.error='Private object storage temporarily unavailable.'
                continue
            if available:
                row.status='queued'; row.stage='uploaded'; row.progress=5
                row.message='Server restarted. Recovering from your stored upload (reprocessing document).'
                row.error=None
                resume.append((row.job_uid,row.stored_path,row.filename))
            else:
                row.status='failed'; row.stage='failed'
                row.message='Stored upload unavailable; please re-upload the document.'
                row.error='Source upload was missing on server restart.'
            row.updated_at=datetime.now(timezone.utc)
        if rows: db.commit()
    return resume


def cancel_ingestion_job(job_uid: str, user_sub: str) -> dict | None:
    """Cancel a report that is still waiting in line (its owner only). A report already being read finishes."""
    from app.services import heavy_queue
    with SessionLocal() as db:
        row = db.scalar(select(IngestionJob).where(IngestionJob.job_uid == job_uid, IngestionJob.user_sub == user_sub))
        if not row:
            return None
        if row.status != "queued":
            raise ValueError("Only a report that is still waiting can be cancelled.")
        row.status, row.stage, row.progress = "failed", "cancelled", 100
        row.message, row.error = "Cancelled before it started. Press Retry to read it.", "Cancelled by the user."
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        out = _serialize(row)
    heavy_queue.cancel(job_uid, user_sub)
    return out


def retry_ingestion_job(job_uid: str, user_sub: str) -> tuple[str,str,str] | None:
    with SessionLocal() as db:
        row=db.scalar(select(IngestionJob).where(IngestionJob.job_uid==job_uid, IngestionJob.user_sub==user_sub))
        if not row: return None
        if row.status!='failed': raise ValueError('Only failed ingestion jobs can be retried')
        try:
            available = object_storage.exists(row.stored_path, user_sub) if object_storage.is_remote(row.stored_path) else Path(row.stored_path).is_file()
        except object_storage.StorageUnavailable:
            raise ValueError('Private storage temporarily unavailable; retry later') from None
        if not available: raise ValueError('Stored upload unavailable; please re-upload')
        row.status='queued'; row.stage='uploaded'; row.progress=5; row.error=None
        row.message='Reprocessing document from saved source file.'
        db.commit()
        return row.job_uid,row.stored_path,row.filename

# Compatibility for existing tooling that calls mark_interrupted_jobs.
def mark_interrupted_jobs() -> None:
    recover_interrupted_jobs()
