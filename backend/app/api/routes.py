from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse, Response
import httpx
from sqlalchemy import and_, select, text

from app.core.settings import PROJECT_ROOT, settings
from app.db.models import DocumentRecord, DocumentMetric, HumanHandoff, IngestionJob, QueryAudit, WatchlistEntry
from app.db.session import SessionLocal, engine
from app.db.scope import maintenance
from app.schemas.api import ConversationCreate, HandoffRequest, QueryRequest, PublicResearchRequest, QueryResponse, WatchlistRequest, BriefRequest, AskTableRequest, VoiceSpeakRequest
from app.services.auth_service import CurrentUser, get_current_user, require_role, require_permission, is_admin_role, has_permission
from app.services.conversation_service import conversation_service
from app.services.comparison_service import compare_documents as build_document_comparison
from app.services.dashboard_service import dashboard
from app.services.document_delete_service import delete_knowledge_base
from app.services.evaluation import evaluation_summary
from app.services.guardrails import financial_guardrails
from app.services.handoff_service import handoff_service
from app.services.ingestion_service import save_upload
from app.services import object_storage
from app.services.ingestion_job_service import create_ingestion_job, get_ingestion_job, run_ingestion_job, retry_ingestion_job
from app.services.ingestion_job_service import run_ingestion_background
from app.services.mcp_service import financial_mcp
from app.services.langfuse_service import status as _langfuse_status
from app.services.orchestrator_service import orchestrator
from app.services.router_service import query_router
from app.services.research_service import research_service
from app.services.research_export_service import research_export_service
from app.services.elevenlabs_service import elevenlabs_voice

router = APIRouter(prefix="/api")


class ConversationRename(BaseModel):
    title: str = Field(min_length=1,max_length=160)


@router.patch('/conversations/{conversation_id}')
def rename_conversation(conversation_id: str, request: ConversationRename, user: CurrentUser=Depends(get_current_user)):
    if not request.title.strip():raise HTTPException(422,'Enter a non-empty title.')
    if not conversation_service.rename(user.sub,conversation_id,request.title):raise HTTPException(404,'Conversation not found')
    return {'conversation_id':conversation_id,'title':request.title.strip()}


def _assert_document_access(document_ids: list[str], user: CurrentUser) -> None:
    ids = [x for x in document_ids if x]
    if not ids or has_permission(user, "docs:read_all"):
        return
    with SessionLocal() as db:
        allowed = set(db.scalars(select(DocumentRecord.document_uid).where(
            DocumentRecord.document_uid.in_(ids),
            (DocumentRecord.owner_sub == user.sub) | (DocumentRecord.owner_sub == "demo-public"),
        )).all())
    if any(x not in allowed for x in ids):
        raise HTTPException(status_code=404, detail="Document not found")


@router.get("/health")
def health() -> dict[str, Any]:
    from app.services.model_probe import probe
    model_status = probe()
    db_ok = False
    vector_extension = False
    structured_ok = False
    app_tables_ok = False
    sample_document_ok = False
    llamaparse_live = False
    vector_rows = 0
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            db_ok = True
            vector_extension = bool(
                conn.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'")).first()
            )
            # The bundled TechVision demo tables are optional: on Neon they do not exist, and querying a missing
            # table aborted the transaction so every later check read false (live 2026-11-13: "degraded").
            structured_ok = bool(conn.execute(text("SELECT to_regclass('public.income_statement_line_items') IS NOT NULL "
                                                   "AND to_regclass('public.financial_statements') IS NOT NULL")).scalar()) and bool(
                conn.execute(text(
                    "SELECT 1 FROM income_statement_line_items i "
                    "JOIN financial_statements fs ON fs.statement_id=i.statement_id "
                    "WHERE fs.company_name='TechVision Corporation' "
                    "AND fs.fiscal_year=2024 AND i.line_item_name='Total Revenue' LIMIT 1"
                )).first()
            )
            app_tables_ok = all(
                conn.execute(text("SELECT to_regclass(:name)"), {"name": name}).scalar()
                for name in (
                    "public.findoc_documents",
                    "public.findoc_document_chunks",
                    "public.findoc_ingestion_jobs",
                    "public.findoc_research_artifacts",
                    "public.findoc_watchlist",
                )
            )
            doc = conn.execute(text(
                "SELECT document_uid, vector_indexed FROM findoc_documents "
                "WHERE filename='TechVision_Annual_Report_2024.pdf' "
                "ORDER BY created_at DESC LIMIT 1"
            )).first()
            # If the user intentionally deletes the bundled TechVision knowledge base,
            # the RAG service remains healthy as long as another indexed report exists.
            if not doc:
                doc = conn.execute(text(
                    "SELECT document_uid, vector_indexed FROM findoc_documents "
                    "WHERE vector_indexed = TRUE ORDER BY created_at DESC LIMIT 1"
                )).first()
            if doc:
                sample_document_ok = bool(doc.vector_indexed)
                llamaparse_live = bool(conn.execute(text(
                    "SELECT 1 FROM findoc_document_chunks "
                    "WHERE document_uid=:document_uid "
                    "AND (content_type LIKE :llamaparse_pattern "
                    "OR COALESCE(metadata_json ->> 'parser', '') LIKE :llamaparse_pattern) LIMIT 1"
                ), {"document_uid": doc.document_uid, "llamaparse_pattern": "llamaparse_%"}).first())

            # LlamaIndex PGVectorStore prefixes the physical table with data_.
            candidate = f"data_{settings.vector_table}"
            if candidate.replace("_", "").isalnum():
                exists = conn.execute(text("SELECT to_regclass(:name)"), {"name": f"public.{candidate}"}).scalar()
                if exists:
                    vector_rows = int(conn.execute(text(f'SELECT COUNT(*) FROM "{candidate}"')).scalar() or 0)
    except Exception as exc:
        # A transient pool/network failure should not leave the UI permanently
        # disconnected. Dispose idle/stale connections; the next health retry creates
        # a clean pool. Keep the public error compact and non-sensitive.
        try:
            engine.dispose()
        except Exception:
            pass
        db_error = type(exc).__name__
    else:
        db_error = None

    mcp_gateway = False
    mcp_fx_live = False
    mcp_error = None
    try:
        if settings.mcp_enabled:
            # Same client as the tools: in-process gateway on Render, separate one locally.
            import asyncio
            from app.services.mcp_service import financial_mcp
            gateway = asyncio.run(financial_mcp.status())
            mcp_gateway, mcp_fx_live = bool(gateway.get("gateway")), bool(gateway.get("fx_live"))
            mcp_error = None if mcp_gateway else (gateway.get("error") or "gateway did not answer")
    except Exception as exc:
        mcp_error = type(exc).__name__          # 2.7: the reason is shown instead of a bare "Offline"

    # Core readiness means the application can boot and accept uploads.  The bundled
    # TechVision demo / RAG index is tracked separately so an optional demo ingestion
    # failure never prevents the real UI from starting.
    # PyMuPDF policy pages are also valid indexed RAG sources. Parser-provider
    # acceptance remains the separate llamaparse flag, scoped by RLS visibility.
    rag_ready = bool(sample_document_ok and vector_rows > 0)
    ready = all((db_ok, vector_extension, app_tables_ok))
    auth_mode = (settings.auth_mode or "auto").strip().lower()
    auth0_configured = bool(settings.auth0_domain and settings.api_audience)
    auth0_active = auth_mode == "auth0" or (auth_mode == "auto" and settings.app_env.strip().lower() == "production" and auth0_configured)
    return {
        "status": "ok" if ready else "degraded",
        "ready": ready,
        **model_status,
        "service": "FinDoc Analyzer",
        "database": db_ok,
        "database_error": db_error,
        "database_pool": engine.pool.status(),
        "pgvector": vector_extension,
        "rag_ready": rag_ready,
        "app_tables": app_tables_ok,
        "vector_rows": vector_rows,
        "structured_financial_data": structured_ok,
        "sample_document": sample_document_ok,
        # configured = provider credentials are present; live = at least one indexed
        # document proves the end-to-end parser path has completed.
        "llamaparse": llamaparse_live,
        "llamaparse_configured": bool(settings.llama_cloud_api_key),
        "llamaparse_mode": "agentic" if llamaparse_live else ("configured" if settings.llama_cloud_api_key else "not_configured"),
        "pgvector_index_ready": vector_rows > 0,
        "llm_primary": f"{settings.llm_provider} / {settings.llm_model}",
        "embedding_model": settings.embedding_model,
        "langfuse": bool(settings.langfuse_public_key and settings.langfuse_secret_key),
        # True once the SDK client exists: "configured but not initialised" was the silent 2026-11-13 outage.
        "langfuse_initialised": _langfuse_status()["initialised"],
        "auth_mode": auth_mode,
        "auth0_configured": auth0_configured,
        "auth0_active": auth0_active,
        "llamaindex": True,
        "guardrails_ai": financial_guardrails.guard is not None,
        "mcp": settings.mcp_enabled,
        "mcp_gateway": mcp_gateway,
        "mcp_fx_live": mcp_fx_live,
        "mcp_error": mcp_error,
        "human_handoff_email": settings.handoff_email_enabled,
        "elevenlabs": elevenlabs_voice.configured,
        "elevenlabs_tts": elevenlabs_voice.tts_configured,
        "elevenlabs_agent": elevenlabs_voice.agent_configured,
    }


@router.get("/course-coverage")
def course_coverage(user: CurrentUser = Depends(get_current_user)):
    return {
        "S1": "Azure embeddings + PostgreSQL/pgvector",
        "S2": "PDF/XLS/CSV/TXT loaders and ingestion",
        "S3": "RAG query pipeline with source citations",
        "S4": "LlamaIndex SemanticSplitter + metadata filtering",
        "S5": "LlamaParse + table/image-aware parsing",
        "S6": "BM25 + vector retrieval + Reciprocal Rank Fusion + Guardrails AI",
        "S7": "LlamaIndex SQLDatabase + NLSQLTableQueryEngine + read-only SQL safety",
        "S8": "Financial MCP server + LlamaIndex/Hugging Face MCP client",
        "S9": "Langfuse prompt management, tracing, datasets and LLM-as-a-Judge SLO evaluation",
        "S10": "Confidence/evidence-based human handoff with SMTP context transfer",
    }


@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user)):
    return {"sub": user.sub, "name": user.username, "email": user.email, "role": user.role, "roles": list(user.roles), "permissions": list(user.permissions), "is_admin": is_admin_role(user.role)}


@router.get("/dashboard")
def get_dashboard(company: str = "TechVision Corporation", year: int = 2024, document_id: str | None = None, user: CurrentUser = Depends(get_current_user)):
    if document_id:
        _assert_document_access([document_id], user)
    try:
        return dashboard(company, year, document_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Dashboard data is temporarily unavailable") from None


def _enforce_daily_budget(user: CurrentUser) -> None:
    """DAILY_TOKEN_BUDGET per user per IST day; a friendly 429 the chat shows as-is."""
    from app.services.cost_ledger import BUDGET_MESSAGE, over_budget
    if over_budget(user.sub):
        raise HTTPException(status_code=429, detail=BUDGET_MESSAGE)


@router.post("/query", response_model=QueryResponse)
async def query(request: QueryRequest, user: CurrentUser = Depends(get_current_user)):
    await asyncio.to_thread(_enforce_daily_budget, user)
    await asyncio.to_thread(_assert_document_access, ([request.document_id] if request.document_id else []) + list(request.document_ids or []), user)
    try:
        return await orchestrator.analyze(
            message=request.message,
            user_sub=user.sub,
            user_display_name=getattr(user,"username",None),
            conversation_id=request.conversation_id,
            company_name=request.company_name,
            fiscal_year=request.fiscal_year,
            document_id=request.document_id,
            document_ids=request.document_ids,
            scope_mode=request.scope_mode,
            route_override=request.route_override,
            workspace_context=request.workspace_context,
            allow_all_documents=has_permission(user, "docs:read_all"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Financial analysis is temporarily unavailable") from None


@router.post('/research/financial-intelligence')
def shared_financial_intelligence(request: PublicResearchRequest, user: CurrentUser = Depends(get_current_user)):
    """Shared read-only public research; Selected Only never enables external data."""
    security=financial_guardrails.check_security(request.message)
    if not security.allowed:raise HTTPException(422,financial_guardrails.blocked_answer(security.reason,request.message))
    _assert_document_access(([request.document_id] if request.document_id else [])+request.document_ids,user)
    if request.scope_mode=='CURRENT':raise HTTPException(422,'Selected Only excludes external financial research. Use the existing document research routes.')
    if not settings.financial_intelligence_enabled:raise HTTPException(503,'Shared public research is disabled')
    from app.services.financial_intelligence import research,research_symbols
    from app.services.news_intent import news_intent
    intent=news_intent(request.message)
    if intent:
        if request.scope_mode!='AUTO':raise HTTPException(422,'Choose Smart Context for public news; the current report restriction is retained.')
        from app.services.news_research import public_news_report
        return public_news_report(intent) if request.research_provider=='auto' else public_news_report(intent,provider=request.research_provider)
    symbols=research_symbols(request.message)
    if not symbols:raise HTTPException(422,'Name a supported company for source-backed research; investment strategies use Investment Board.')
    try:return research(request.message,symbols,include_history=True)
    except Exception:raise HTTPException(503,'Public financial research is temporarily unavailable; manual report upload remains available') from None


@router.get('/research/skills')
def financial_skill_catalog(user: CurrentUser = Depends(get_current_user)):
    from app.skills.registry import catalog
    return {'skills': catalog(), 'trust': 'Reviewed local callable allowlist; documentation is not executable authority.'}


@router.get('/research/skills/{skill_id}/schema')
def financial_skill_schema(skill_id: str, user: CurrentUser=Depends(get_current_user)):
    from app.skills.contracts import describe
    try:return describe(skill_id)
    except ValueError:raise HTTPException(404,'Unknown reviewed skill') from None


@router.post("/query/stream")
async def query_stream(request: QueryRequest, user: CurrentUser = Depends(get_current_user)):
    await asyncio.to_thread(_enforce_daily_budget, user)
    await asyncio.to_thread(_assert_document_access, ([request.document_id] if request.document_id else []) + list(request.document_ids or []), user)

    async def events():
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def progress(stage: str, message: str, **metadata: Any) -> None:
            # Draft text arrives from the LLM worker thread; asyncio.Queue is not
            # thread-safe, so every event is handed to the loop thread.
            if stage == "draft":
                event = {"type": "draft", **metadata}
            else:
                event = {"type": "status", "stage": stage, "message": message, **metadata}
            loop.call_soon_threadsafe(queue.put_nowait, event)

        task = asyncio.create_task(orchestrator.analyze(
            message=request.message,
            user_sub=user.sub,
            user_display_name=getattr(user,"username",None),
            conversation_id=request.conversation_id,
            company_name=request.company_name,
            fiscal_year=request.fiscal_year,
            document_id=request.document_id,
            document_ids=request.document_ids,
            scope_mode=request.scope_mode,
            route_override=request.route_override,
            workspace_context=request.workspace_context,
            allow_all_documents=has_permission(user, "docs:read_all"),
            progress=progress,
        ))
        try:
            while not task.done() or not queue.empty():
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=0.12)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    continue
            response = await task
            yield f"data: {json.dumps({'type': 'result', 'payload': response.model_dump(mode='json')})}\n\n"
        except Exception:
            if not task.done():
                task.cancel()
            yield f"data: {json.dumps({'type': 'error', 'message': 'Financial analysis failed. Please retry or check the server log.'})}\n\n"
        yield "data: {\"type\":\"done\"}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/voice/status")
async def voice_status(probe: bool = False, user: CurrentUser = Depends(get_current_user)):
    try:
        return await elevenlabs_voice.status(probe=probe)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"ElevenLabs status check failed: {type(exc).__name__}") from exc


@router.post("/voice/scribe-token")
async def voice_scribe_token(user: CurrentUser = Depends(get_current_user)):
    if not elevenlabs_voice.configured:
        raise HTTPException(status_code=503, detail="ElevenLabs is not configured")
    try:
        return {"token": await elevenlabs_voice.scribe_token(), "model_id": settings.elevenlabs_stt_model}
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not create ElevenLabs transcription token") from exc


@router.post("/voice/session")
async def voice_session(user: CurrentUser = Depends(get_current_user)):
    if not elevenlabs_voice.agent_configured:
        raise HTTPException(status_code=503, detail="ElevenLabs agent is not configured")
    try:
        return {"signed_url": await elevenlabs_voice.signed_agent_url(), "agent_id": settings.elevenlabs_agent_id}
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not create ElevenLabs voice session") from exc


@router.post("/voice/speak")
async def voice_speak(request: VoiceSpeakRequest, user: CurrentUser = Depends(get_current_user)):
    if not elevenlabs_voice.tts_configured:
        raise HTTPException(status_code=503, detail="ElevenLabs text-to-speech is not configured")
    try:
        audio = await elevenlabs_voice.synthesize(request.text)
        return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise HTTPException(status_code=502, detail="ElevenLabs speech synthesis failed") from exc


@router.get("/documents")
def list_documents(user: CurrentUser = Depends(get_current_user)):
    with SessionLocal() as db:
        stmt = select(DocumentRecord).order_by(DocumentRecord.created_at.desc())
        if not has_permission(user, "docs:read_all"):
            stmt = stmt.where((DocumentRecord.owner_sub == user.sub) | (DocumentRecord.owner_sub == "demo-public"))
        rows = list(db.scalars(stmt).all())
        # How each document was read (MASTER RUN 4, 2.1): the parse report of its latest completed upload job.
        jobs = db.scalars(select(IngestionJob).where(IngestionJob.user_sub == user.sub, IngestionJob.status == "completed")
                          .order_by(IngestionJob.id.desc()).limit(300))
        parse: dict[str, dict] = {}
        for job in jobs:
            res = job.result_json or {}
            uid, report = res.get("document_uid"), res.get("parse_report")
            if uid and report and uid not in parse:
                parse[uid] = {k: report.get(k) for k in ("parser", "llamaparse_used", "fallback", "fallback_reason", "pages", "tables_found",
                                                          "image_charts_read", "chart_pages", "ocr_pages", "ocr_method", "unreadable_pages")}
        from app.services.document_names import friendly_name
        from app.services.policy_summary import is_policy
        return [{
            "document_id": r.document_uid,
            "filename": r.filename,
            "display_name": friendly_name(r.filename, r.company_name, r.fiscal_year, r.document_uid),
            "kind": "policy" if is_policy(r) else "report",
            "company_name": r.company_name,
            "fiscal_year": r.fiscal_year,
            "file_type": r.file_type,
            "page_count": r.page_count,
            "chunk_count": r.chunk_count,
            "vector_indexed": r.vector_indexed,
            "status": r.status,
            "can_delete": has_permission(user, "docs:delete_all") or r.owner_sub == user.sub,
            "created_at": r.created_at.isoformat(),
            "parse": parse.get(r.document_uid),
        } for r in rows]


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, user: CurrentUser = Depends(get_current_user)):
    with SessionLocal() as db:
        stmt = select(DocumentRecord).where(DocumentRecord.document_uid == document_id)
        if not has_permission(user, "docs:delete_all"):
            stmt = stmt.where(DocumentRecord.owner_sub == user.sub)
        if not db.scalar(stmt):
            raise HTTPException(status_code=404, detail="Knowledge base not found")
    try:
        result = delete_knowledge_base(document_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Knowledge-base deletion could not be completed") from None
    if not result:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return result


@router.post("/documents/upload", status_code=202)
def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
):
    """Accept the file quickly and run the heavy LlamaParse/indexing pipeline in background.

    The browser polls ``/documents/ingestion/{job_id}``, so a long LlamaParse call no
    longer looks like a frozen site and a browser refresh can resume the same job.
    """
    filename = file.filename or "upload"
    suffix = Path(filename).suffix.lower()
    allowed = {".pdf", ".csv", ".xlsx", ".xls", ".txt", ".md", ".docx", ".png", ".jpg", ".jpeg", ".webp"}
    if suffix not in allowed:
        raise HTTPException(status_code=400, detail="Supported files: PDF, XLS, XLSX, CSV, TXT, MD, DOCX, PNG, JPG/JPEG, WEBP")
    # Keep local demo uploads bounded. This protects the one-click application from
    # accidentally buffering an extremely large file into its local workspace.
    from app.services.ingestion_service import DocumentTooLarge, check_page_limit, check_size_limit
    try:
        check_size_limit(getattr(file, "size", None))
    except DocumentTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from None
    head = file.file.read(12)
    file.file.seek(0)
    if not head:raise HTTPException(400,'Document is empty')
    magic = {
        ".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
        ".docx": b"PK\x03\x04", ".xlsx": b"PK\x03\x04",
    }
    expected = magic.get(suffix)
    if expected and not head.startswith(expected):
        raise HTTPException(status_code=400, detail="File content does not match its extension")
    try:
        path = save_upload(file)
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    try:
        check_page_limit(path)                    # refused now, with the real page count, before any job exists
    except DocumentTooLarge as exc:
        Path(path).unlink(missing_ok=True)
        raise HTTPException(status_code=413, detail=str(exc)) from None
    # B-11 (v1.1): the same bytes uploaded again (any filename) are not ingested twice.
    from app.services.ingestion_service import _file_digest
    from app.services.ingestion_job_service import completed_duplicate_job, find_duplicate_upload
    content_sha256 = _file_digest(Path(path))
    duplicate = find_duplicate_upload(user.sub, content_sha256)
    if duplicate:
        Path(path).unlink(missing_ok=True)
        return completed_duplicate_job(user_sub=user.sub, filename=filename, duplicate=duplicate, content_sha256=content_sha256)
    reference = str(path)
    if object_storage.r2_enabled():
        try:
            from app.services.storage_lifecycle import upload
            reference = upload(path, user.sub)
        except object_storage.StorageUnavailable:
            raise HTTPException(503, 'Private storage is temporarily unavailable; upload was not queued. Retry later.') from None
        except ValueError:
            raise HTTPException(400,'Unsupported or oversized document') from None
    job = create_ingestion_job(user_sub=user.sub, filename=filename, stored_path=reference)
    from app.services.ingestion_job_service import update_ingestion_job
    update_ingestion_job(job["job_id"], result={"content_sha256": content_sha256})
    background_tasks.add_task(run_ingestion_background, run_ingestion_job, job["job_id"], reference, filename, owner_sub=user.sub)
    return job


class DocumentLinkRequest(BaseModel):
    url: str = Field(min_length=12, max_length=2048)


@router.post("/documents/from-url", status_code=202)
def upload_document_from_url(payload: DocumentLinkRequest, background_tasks: BackgroundTasks,
                             user: CurrentUser = Depends(get_current_user)):
    """Add a report from a public PDF link (P3.3): fetched server-side under the SSRF guard, then the same
    ingestion job as an upload."""
    from app.services.url_ingestion import LinkRejected, fetch_pdf, filename_for
    from app.services.ingestion_service import DocumentTooLarge, check_page_limit
    try:
        path, final_url = fetch_pdf(payload.url, PROJECT_ROOT / "storage" / "uploads")
    except LinkRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    try:
        check_page_limit(path)
    except DocumentTooLarge as exc:
        Path(path).unlink(missing_ok=True)
        raise HTTPException(status_code=413, detail=str(exc)) from None
    reference = str(path)
    if object_storage.r2_enabled():
        try:
            from app.services.storage_lifecycle import upload
            reference = upload(path, user.sub)
        except object_storage.StorageUnavailable:
            raise HTTPException(503, 'Private storage is temporarily unavailable; the report was not queued. Retry later.') from None
        except ValueError:
            raise HTTPException(400, 'Unsupported or oversized document') from None
    filename = filename_for(final_url)
    job = create_ingestion_job(user_sub=user.sub, filename=filename, stored_path=reference)
    background_tasks.add_task(run_ingestion_background, run_ingestion_job, job["job_id"], reference, filename, owner_sub=user.sub)
    return {**job, "source_url": final_url}


@router.get("/documents/ingestion/{job_id}")
def ingestion_status(job_id: str, user: CurrentUser = Depends(get_current_user)):
    job = get_ingestion_job(job_id, user.sub)
    if not job:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return job


@router.post('/documents/ingestion/{job_id}/cancel')
def cancel_ingestion(job_id: str, user: CurrentUser = Depends(get_current_user)):
    """Cancel a report that is still waiting in line for the one heavy-job slot."""
    from app.services.ingestion_job_service import cancel_ingestion_job
    try:
        job = cancel_ingestion_job(job_id, user.sub)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if not job:
        raise HTTPException(404, 'Ingestion job not found')
    return job


@router.get('/queue')
def heavy_queue_status(user: CurrentUser = Depends(get_current_user)):
    """How busy the one heavy-job slot is (counts only; no other user's details)."""
    from app.services import heavy_queue
    snap = heavy_queue.snapshot()
    return {"running": len(snap["running"]), "waiting": len(snap["waiting"]), "limit": snap["limit"]}


@router.post('/documents/ingestion/{job_id}/retry')
def retry_ingestion(job_id: str, background_tasks: BackgroundTasks, user: CurrentUser = Depends(get_current_user)):
    try:
        job = retry_ingestion_job(job_id, user.sub)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if not job:
        raise HTTPException(404, 'Ingestion job not found')
    background_tasks.add_task(run_ingestion_background, run_ingestion_job, *job, owner_sub=user.sub)
    return {'job_id': job_id, 'status': 'queued'}


@router.get("/documents/{document_id}/tables")
def get_document_tables(document_id: str, user: CurrentUser = Depends(get_current_user)):
    """Tables stored as rows for one document (2.2): title, page, columns and row count. Same ownership check as the file."""
    from app.db.init_db import table_available
    from app.services import table_rows
    with SessionLocal() as db:
        stmt = select(DocumentRecord).where(DocumentRecord.document_uid == document_id)
        if not has_permission(user, "docs:read_all"):
            stmt = stmt.where((DocumentRecord.owner_sub == user.sub) | (DocumentRecord.owner_sub == "demo-public"))
        row = db.scalar(stmt)
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        if not table_available("findoc_document_table_rows"):
            return {"document_id": document_id, "available": False, "tables": []}
        rows = table_rows.load_rows(db, row.owner_sub, document_id)
        db.rollback()
    return {"document_id": document_id, "available": True, "tables": table_rows.tables_summary(rows)}


def _own_document(db, document_id: str, user: CurrentUser):
    stmt = select(DocumentRecord).where(DocumentRecord.document_uid == document_id)
    if not has_permission(user, "docs:read_all"):
        stmt = stmt.where((DocumentRecord.owner_sub == user.sub) | (DocumentRecord.owner_sub == "demo-public"))
    row = db.scalar(stmt)
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    return row


MAX_PINNED_SPEC_BYTES = 60_000


def _metric_choices(db, owner_sub: str) -> list[str]:
    from app.db.init_db import table_available
    from app.db.models import MetricChoice
    if not table_available("findoc_metric_choices"):
        return []
    row = db.scalar(select(MetricChoice).where(MetricChoice.owner_sub == owner_sub))
    return [str(m) for m in (row.metrics_json or [])] if row else []


@router.get("/documents/{document_id}/key-numbers")
def document_key_numbers(document_id: str, user: CurrentUser = Depends(get_current_user)):
    """3.2: key numbers found in this report, the ones not in it, the user's chosen metrics, and questions built from
    the report's own tables. Deterministic; no model call."""
    from app.db.init_db import table_available
    from app.services import key_numbers, table_rows
    with SessionLocal() as db:
        row = _own_document(db, document_id, user)
        out = key_numbers.key_numbers(db, row.owner_sub, document_id, _metric_choices(db, user.sub))
        rows = table_rows.load_rows(db, row.owner_sub, document_id) if table_available("findoc_document_table_rows") else []
        db.rollback()
    out["suggested_questions"] = key_numbers.suggested_questions(rows)
    out["choices_available"] = table_available("findoc_metric_choices")
    return out


@router.put("/key-numbers/choices")
def save_metric_choices(payload: dict[str, Any], user: CurrentUser = Depends(get_current_user)):
    from app.db.init_db import table_available
    from app.db.models import MetricChoice
    from app.services.key_numbers import MAX_CHOICES
    metrics = payload.get("metrics") if isinstance(payload, dict) else None
    if not isinstance(metrics, list) or not all(isinstance(m, str) and 0 < len(m.strip()) <= 120 for m in metrics):
        raise HTTPException(422, "metrics must be a list of names")
    metrics = list(dict.fromkeys(m.strip() for m in metrics))[:MAX_CHOICES]
    if not table_available("findoc_metric_choices"):
        raise HTTPException(503, "Choosing metrics needs the database update in neon_setup.sql")
    with SessionLocal() as db:
        row = db.scalar(select(MetricChoice).where(MetricChoice.owner_sub == user.sub))
        if row is None:
            db.add(MetricChoice(owner_sub=user.sub, metrics_json=metrics))
        else:
            row.metrics_json = metrics
        db.commit()
    return {"metrics": metrics}


@router.get("/documents/{document_id}/charts")
def list_pinned_charts(document_id: str, user: CurrentUser = Depends(get_current_user)):
    """Charts this user pinned to the report's dashboard (3.1). Only the user's own pins (owner filter + RLS)."""
    from app.db.init_db import table_available
    from app.db.models import PinnedChart
    with SessionLocal() as db:
        _own_document(db, document_id, user)
        if not table_available("findoc_pinned_charts"):
            return {"available": False, "charts": []}
        rows = db.scalars(select(PinnedChart).where(PinnedChart.owner_sub == user.sub, PinnedChart.document_uid == document_id)
                          .order_by(PinnedChart.created_at.desc()).limit(12)).all()
        return {"available": True, "charts": [{"id": r.id, "title": r.title, "spec": r.spec_json} for r in rows]}


@router.post("/documents/{document_id}/charts")
def pin_chart(document_id: str, payload: dict[str, Any], user: CurrentUser = Depends(get_current_user)):
    import json as _json
    from app.db.init_db import table_available
    from app.db.models import PinnedChart
    spec = payload.get("spec") if isinstance(payload, dict) else None
    if not isinstance(spec, dict) or spec.get("type") != "chart" or not isinstance(spec.get("rows"), list) or not isinstance(spec.get("series"), list):
        raise HTTPException(422, "A chart spec is required")
    if len(_json.dumps(spec, default=str)) > MAX_PINNED_SPEC_BYTES:
        raise HTTPException(413, "Chart is too large to pin")
    with SessionLocal() as db:
        _own_document(db, document_id, user)
        if not table_available("findoc_pinned_charts"):
            raise HTTPException(503, "Pinned charts need the database update in neon_setup.sql")
        row = PinnedChart(owner_sub=user.sub, document_uid=document_id, title=str(spec.get("title") or "Chart")[:300], spec_json=spec)
        db.add(row); db.commit()
        return {"id": row.id, "title": row.title}


@router.delete("/documents/{document_id}/charts/{chart_id}")
def unpin_chart(document_id: str, chart_id: int, user: CurrentUser = Depends(get_current_user)):
    from sqlalchemy import delete as _delete
    from app.db.init_db import table_available
    from app.db.models import PinnedChart
    if not table_available("findoc_pinned_charts"):
        raise HTTPException(503, "Pinned charts need the database update in neon_setup.sql")
    with SessionLocal() as db:
        n = db.execute(_delete(PinnedChart).where(PinnedChart.id == chart_id, PinnedChart.owner_sub == user.sub,
                                                   PinnedChart.document_uid == document_id)).rowcount
        db.commit()
    if not n:
        raise HTTPException(404, "Chart not found")
    return {"deleted": True}


@router.get("/documents/{document_id}/file")
def get_document_file(document_id: str, user: CurrentUser = Depends(get_current_user)):
    with SessionLocal() as db:
        stmt = select(DocumentRecord).where(DocumentRecord.document_uid == document_id)
        if not has_permission(user, "docs:read_all"):
            stmt = stmt.where((DocumentRecord.owner_sub == user.sub) | (DocumentRecord.owner_sub == "demo-public"))
        row = db.scalar(stmt)
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        if object_storage.is_remote(row.stored_path):
            from starlette.background import BackgroundTask
            try:
                path = object_storage.download_temporary(row.stored_path, row.owner_sub)
            except PermissionError:
                raise HTTPException(404, 'Document not found') from None
            except object_storage.StorageUnavailable:
                raise HTTPException(503, 'Stored original is temporarily unavailable') from None
            return FileResponse(path, filename=row.filename,
                media_type='application/pdf' if path.suffix.lower() == '.pdf' else None,
                background=BackgroundTask(path.unlink, missing_ok=True))
        try:
            path = object_storage._safe_local(row.stored_path)
        except (FileNotFoundError, PermissionError):
            # A filename alone is not proof of identity or ownership. Reconcile
            # stale references separately; GET must never remap private records.
            raise HTTPException(status_code=404, detail="Stored original requires reconciliation") from None
        return FileResponse(path, filename=row.filename, media_type="application/pdf" if path.suffix.lower() == ".pdf" else None)


@router.get("/mcp/status")
async def mcp_status(user: CurrentUser = Depends(get_current_user)):
    return await financial_mcp.status()


@router.get("/mcp/huggingface/tools")
async def huggingface_mcp_tools(user: CurrentUser = Depends(get_current_user)):
    return await financial_mcp.huggingface_tools()


@router.post("/conversations")
def create_conversation(request: ConversationCreate, user: CurrentUser = Depends(get_current_user)):
    row = conversation_service.create(user.sub, request.title, request.company_name)
    return {"conversation_id": row.conversation_uid, "title": row.title, "company_name": row.company_name}


@router.get("/conversations")
def list_conversations(user: CurrentUser = Depends(get_current_user)):
    return conversation_service.list(user.sub)


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user: CurrentUser = Depends(get_current_user)):
    data = conversation_service.messages(user.sub, conversation_id)
    if not data:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return data


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user: CurrentUser = Depends(get_current_user)):
    if not conversation_service.delete(user.sub, conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"deleted": True}


@router.post("/handoff")
def create_handoff(request: HandoffRequest, user: CurrentUser = Depends(get_current_user)):
    return handoff_service.create(trace_id=request.trace_id, user_sub=user.sub, query=request.query, reason=request.reason, context=request.context)


@router.get("/evaluation/summary")
def eval_summary(user: CurrentUser = Depends(require_permission("eval:read"))):
    return evaluation_summary()


@router.get("/documents/{document_id}/quality")
def document_quality(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    from app.services.dashboard_service import document_dashboard
    return document_dashboard(document_id).get("quality", {})

@router.get("/documents/{document_id}/metrics")
def document_metrics(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    with SessionLocal() as db:
        rows=list(db.scalars(select(DocumentMetric).where(DocumentMetric.document_uid==document_id).order_by(DocumentMetric.fiscal_year,DocumentMetric.metric_name)).all())
    return [{
        "metric": r.metric_name, "year": r.fiscal_year, "value": r.raw_value, "unit": r.unit,
        "period": (r.metadata_json or {}).get("period"), "scope": (r.metadata_json or {}).get("scope"),
        "segment": (r.metadata_json or {}).get("segment"), "source_display": (r.metadata_json or {}).get("source_display"),
        "page": r.source_page, "formula": r.formula, "derived": r.is_derived,
    } for r in rows]

@router.get("/compare")
def compare_documents(
    left_document_id: str,
    right_document_id: str,
    include_ai: bool = True,
    user: CurrentUser = Depends(get_current_user),
):
    """Build a source-isolated, period-aware peer comparison workspace.

    Numerical normalization happens before synthesis; AI insights are optional and
    are constrained to the two selected reports.
    """
    _assert_document_access([left_document_id, right_document_id], user)
    try:
        return build_document_comparison(left_document_id, right_document_id, include_ai=include_ai)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Comparison workspace is temporarily unavailable") from None


@router.get("/market/fx-dashboard")
async def fx_dashboard(quote: str = "INR", user: CurrentUser = Depends(get_current_user)):
    try:
        return await financial_mcp.fx_dashboard(quote=quote)
    except Exception as exc:
        return {"quote": quote.upper(), "pairs": [], "available": False, "error": str(exc)}



@router.get("/research/{document_id}/workspace")
def research_workspace(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    try:
        return research_service.workspace(document_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/research/{document_id}/statements")
def research_statements(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.statements(document_id)


@router.get("/research/{document_id}/trends")
def research_trends(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.trends(document_id)


@router.get("/research/{document_id}/ratios-cashflow")
def research_ratios(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.ratios_cashflow(document_id)


@router.get("/research/{document_id}/working-capital")
def research_working_capital(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.working_capital(document_id)


@router.get("/research/{document_id}/earnings-quality")
def research_earnings_quality(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.earnings_quality(document_id)


@router.get("/research/{document_id}/red-flags")
def research_red_flags(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.red_flags(document_id)


@router.get("/research/{document_id}/auditor")
def research_auditor(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.auditor_intelligence(document_id)


@router.get("/research/{document_id}/guidance")
def research_guidance(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.guidance(document_id)


@router.get("/research/{document_id}/geography")
def research_geography(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.geography(document_id)


@router.get("/research/{document_id}/debt-liquidity")
def research_debt(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.debt_liquidity(document_id)


@router.get("/research/{document_id}/evidence-graph")
def research_evidence_graph(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.evidence_graph(document_id)


@router.get("/research/{document_id}/questions")
def research_questions(document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    return research_service.questions(document_id)


@router.get("/research/change-detection")
def research_change_detection(left_document_id: str, right_document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([left_document_id, right_document_id], user)
    return research_service.change_detection(left_document_id, right_document_id)


@router.get("/research/consistency")
def research_consistency(left_document_id: str, right_document_id: str, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([left_document_id, right_document_id], user)
    return research_service.document_consistency(left_document_id, right_document_id)


@router.get("/research/contradictions")
def research_contradictions(document_ids: str, user: CurrentUser = Depends(get_current_user)):
    ids = [x.strip() for x in document_ids.split(',') if x.strip()]
    _assert_document_access(ids, user)
    return research_service.contradictions(ids)


@router.get("/research/multi-compare")
def research_multi_compare(document_ids: str, user: CurrentUser = Depends(get_current_user)):
    ids = [x.strip() for x in document_ids.split(',') if x.strip()]
    _assert_document_access(ids, user)
    try:
        return research_service.multi_compare(ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/research/ask-table")
def research_ask_table(request: AskTableRequest, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([request.document_id], user)
    return research_service.ask_table(request.document_id, request.question, request.page_number)




@router.get("/research/{document_id}/brief-export")
def export_research_brief(document_id: str, brief_type: str = "CFO", format: str = "pdf", user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([document_id], user)
    path=None
    try:
        path = research_export_service.export(document_id, brief_type, format)
        media = {
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }.get(format.lower(), "application/octet-stream")
        if object_storage.r2_enabled():
            from app.services import stored_reports
            try:
                stored_reports.persist(path,user.sub,filename=path.name,media_type=media,document_ids=[document_id])
            except object_storage.StorageUnavailable:
                raise HTTPException(503,'Generated report could not be saved to private storage; retry later') from None
        from starlette.background import BackgroundTask
        return FileResponse(path=str(path), filename=path.name, media_type=media,
            background=BackgroundTask(_remove_generated_temporary,path))
    except ValueError as exc:
        if path:_remove_generated_temporary(path)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError:
        if path:_remove_generated_temporary(path)
        raise HTTPException(404,'Report source not found') from None
    except HTTPException:
        if path:_remove_generated_temporary(path)
        raise


def _remove_generated_temporary(path):
    from tempfile import gettempdir
    path=Path(path).resolve()
    # Only this call's new export directory; no recursive deletion or old files.
    if path.parent.parent==Path(gettempdir()).resolve() and path.parent.name.startswith('findoc-export-'):
        path.unlink(missing_ok=True)
        try:path.parent.rmdir()
        except OSError:pass

@router.post("/research/brief")
def research_brief(request: BriefRequest, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([request.document_id], user)
    return research_service.executive_brief(request.document_id, request.brief_type)


@router.get("/watchlist")
def list_watchlist(user: CurrentUser = Depends(get_current_user)):
    with SessionLocal() as db:
        rows = list(db.scalars(select(WatchlistEntry).where(WatchlistEntry.user_sub == user.sub).order_by(WatchlistEntry.created_at.desc())).all())
    return [{"document_id": r.document_uid, "company": r.company_name, "notes": r.notes, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]


@router.post("/watchlist")
def add_watchlist(request: WatchlistRequest, user: CurrentUser = Depends(get_current_user)):
    _assert_document_access([request.document_id], user)
    with SessionLocal() as db:
        doc = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == request.document_id))
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        existing = db.scalar(select(WatchlistEntry).where(and_(WatchlistEntry.user_sub == user.sub, WatchlistEntry.document_uid == request.document_id)))
        if existing:
            existing.notes = request.notes
            db.commit()
        else:
            db.add(WatchlistEntry(user_sub=user.sub, document_uid=request.document_id, company_name=doc.company_name, notes=request.notes))
            db.commit()
    return {"added": True, "document_id": request.document_id}


@router.delete("/watchlist/{document_id}")
def remove_watchlist(document_id: str, user: CurrentUser = Depends(get_current_user)):
    from sqlalchemy import delete
    with SessionLocal() as db:
        db.execute(delete(WatchlistEntry).where(and_(WatchlistEntry.user_sub == user.sub, WatchlistEntry.document_uid == document_id)))
        db.commit()
    return {"deleted": True, "document_id": document_id}


def _admin_function(db, sql, params=None):
    """Cross-user admin aggregates under the production role: docs/sql/neon_admin_totals.sql installs
    owner-run functions (aggregates only). Returns rows, or None when they are not installed (old query used)."""
    try:
        with db.begin_nested():
            return list(db.execute(text(sql), params or {}).all())
    except Exception:
        return None


@router.get("/admin/summary")
@maintenance
def admin_summary(user: CurrentUser = Depends(require_role("Admin"))):
    """Small admin-only monitoring payload. Normal analysts never need this route."""
    with SessionLocal() as db:
        counts = _admin_function(db, "SELECT * FROM findoc_admin_counts()")
        if counts:
            q_count, h_open, docs = (int(v or 0) for v in counts[0])
        else:
            q_count = int(db.scalar(text("SELECT COUNT(*) FROM findoc_query_audit")) or 0)
            h_open = int(db.scalar(text("SELECT COUNT(*) FROM findoc_handoffs WHERE status <> 'resolved'")) or 0)
            docs = int(db.scalar(text("SELECT COUNT(*) FROM findoc_documents")) or 0)
    return {
        "queries": q_count, "open_handoffs": h_open, "documents": docs,
        # False until docs/sql/neon_admin_totals.sql is run: the totals above are then the admin's own rows only.
        "admin_totals_installed": bool(counts),
        "auth_mode": settings.auth_mode, "langfuse": bool(settings.langfuse_public_key and settings.langfuse_secret_key),
        "mcp_enabled": settings.mcp_enabled, "handoff_threshold": settings.handoff_confidence_threshold,
        "cache": __import__('app.services.cache_service',fromlist=['metrics']).metrics(),
        "object_storage": {"r2_configured":object_storage.r2_configured(),"r2_enabled":object_storage.r2_enabled()},
    }


@router.get('/admin/cache')
def cache_metrics(user: CurrentUser = Depends(require_role('Admin'))):
    from app.services.cache_service import metrics
    return metrics()


@router.get('/storage/reports')
def saved_file_reports(user: CurrentUser = Depends(get_current_user)):
    from app.services.stored_reports import list_reports
    return {'reports':list_reports(user.sub)}


@router.get('/storage/reports/{report_id}/file')
def saved_file_report(report_id: str,user: CurrentUser = Depends(get_current_user)):
    from app.services.stored_reports import download
    from starlette.background import BackgroundTask
    try:
        result=download(report_id,user.sub)
    except PermissionError:
        raise HTTPException(404,'Report not found') from None
    except object_storage.StorageUnavailable:
        raise HTTPException(503,'Stored report is temporarily unavailable') from None
    if result is None:raise HTTPException(404,'Report not found')
    path,filename,media=result
    return FileResponse(path,filename=filename,media_type=media,background=BackgroundTask(path.unlink,missing_ok=True))


@router.get("/market/ticker")
async def market_ticker(user: CurrentUser = Depends(get_current_user)):
    """User-facing market ribbon. Failure is graceful and never blocks the workspace."""
    try:
        return await financial_mcp.market_ticker()
    except Exception as exc:
        return {"available": False, "items": [], "news": [], "error": str(exc)}


def _review_item(r: HumanHandoff) -> dict:
    from app.services.handoff_service import user_hash, _flagged, _pages
    context = r.context_json if isinstance(r.context_json, dict) else {}
    review = context.get("review") if isinstance(context.get("review"), dict) else {}
    try:
        flagged, _ = _flagged(context.get("sql_rows") or ())
    except Exception:
        flagged = []
    return {"reference_id": r.reference_id, "trace_id": r.trace_id,
            "created_at": r.created_at.isoformat() if r.created_at else None, "user": user_hash(r.user_sub),
            "query": r.query, "reason": r.reason, "flagged_rows": flagged, "policy_pages": _pages(context.get("citations") or ()),
            "status": r.status, "note": review.get("note") or "", "updated_at": review.get("updated_at")}


@router.get("/handoffs")
def handoffs(user: CurrentUser = Depends(require_permission("review:write"))):
    """Shared review queue: Reviewer and Admin roles (review:write, from the Auth0 token) list every user's cases."""
    from app.db.scope import review_scope
    with review_scope(), SessionLocal() as db:
        rows = list(db.scalars(select(HumanHandoff).order_by(HumanHandoff.created_at.desc()).limit(200)).all())
        return [_review_item(r) for r in rows]


@router.patch("/handoffs/{reference_id}")
def update_handoff(reference_id: str, payload: dict, user: CurrentUser = Depends(require_permission("review:write"))):
    from datetime import datetime, timezone
    from app.db.scope import review_scope
    from app.services.handoff_service import user_hash
    status = str(payload.get("status") or "").lower()
    if status not in {"open", "reviewing", "resolved", "escalated"}:
        raise HTTPException(status_code=400, detail="Invalid review status")
    note = payload.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 2000):
        raise HTTPException(status_code=400, detail="Note must be text of at most 2000 characters")
    with review_scope(), SessionLocal() as db:
        row = db.scalar(select(HumanHandoff).where(HumanHandoff.reference_id == reference_id))
        if not row:
            raise HTTPException(status_code=404, detail="Review not found")
        context = dict(row.context_json) if isinstance(row.context_json, dict) else {}
        review = dict(context.get("review") or {})
        if note is not None:
            review["note"] = note.strip()
        review.update(status=status, updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      reviewer=user_hash(user.sub))
        context["review"] = review
        row.status = status
        row.context_json = context
        db.commit()
        return {"reference_id": reference_id, "status": status, "note": review.get("note") or "", "updated_at": review["updated_at"]}


@router.get("/handoffs/{reference_id}/status")
def handoff_status(reference_id: str, user: CurrentUser = Depends(get_current_user)):
    """The analyst's own case only (owner filter here and in RLS): status and the reviewer's note."""
    with SessionLocal() as db:
        row = db.scalar(select(HumanHandoff).where(HumanHandoff.reference_id == reference_id, HumanHandoff.user_sub == user.sub))
        if not row:
            raise HTTPException(status_code=404, detail="Review not found")
        review = row.context_json.get("review") if isinstance(row.context_json, dict) and isinstance(row.context_json.get("review"), dict) else {}
        return {"reference_id": row.reference_id, "status": row.status, "note": review.get("note") or "", "updated_at": review.get("updated_at")}

@router.get("/operations")
@maintenance
def operations(user: CurrentUser = Depends(require_role("Admin"))):
    # Privileged aggregate query never selects user questions or evidence payloads.
    from app.services import cost_ledger
    with SessionLocal() as db:
        # Production: aggregates across all users from docs/sql/neon_admin_totals.sql (no request rows).
        groups=_admin_function(db, "SELECT * FROM findoc_admin_usage(500, :since)", {"since": cost_ledger._day_start()})
        latency=_admin_function(db, "SELECT * FROM findoc_admin_latency(500)") if groups is not None else None
        rows=None
        if groups is None or latency is None:
            rows=list(db.execute(select(QueryAudit.latency_ms,QueryAudit.route,QueryAudit.handoff_triggered,
                QueryAudit.numerical_verified,QueryAudit.citation_verified,
                QueryAudit.details['token_usage'].label('token_usage'),QueryAudit.user_sub,QueryAudit.created_at)
                .order_by(QueryAudit.created_at.desc()).limit(500)).all())
    from app.services.cache_service import metrics as cache_snapshot
    if rows is None:
        g=[dict(r._mapping) for r in groups]; n=int(latency[0].requests or 0) if latency else 0
        routes={}
        for r in g: routes[r["route"]]=routes.get(r["route"],0)+int(r["requests"])
        total=lambda k: sum(int(r.get(k) or 0) for r in g)
        return {"scope":"all_users","queries":n,"avg_latency_ms":round(float(latency[0].avg_latency_ms or 0),1) if n else 0,
                "p95_latency_ms":round(float(latency[0].p95_latency_ms or 0),1) if n else 0,"routes":routes,
                "handoffs":total("handoffs"),"numerically_verified":total("numerically_verified"),"citation_verified":total("citation_verified"),
                "input_tokens":total("input_tokens"),"output_tokens":total("output_tokens"),"total_tokens":total("total_tokens"),
                "llm_calls":total("llm_calls"),"cache":cache_snapshot(),"cost":cost_ledger.totals_from_groups(g)}
    cost=cost_ledger.totals([(r.user_sub,r.created_at,r.token_usage) for r in rows])
    if not rows: return {"scope":"own_rows","queries":0,"avg_latency_ms":0,"p95_latency_ms":0,"routes":{},"handoffs":0,"input_tokens":0,"output_tokens":0,"total_tokens":0,"llm_calls":0,"cache":cache_snapshot(),"cost":cost}
    lats=sorted(float(r.latency_ms or 0) for r in rows); routes={}
    input_tokens=output_tokens=total_tokens=llm_calls=0
    for r in rows:
        routes[r.route]=routes.get(r.route,0)+1
        usage=r.token_usage or {}
        input_tokens += int(usage.get("input_tokens") or 0)
        output_tokens += int(usage.get("output_tokens") or 0)
        total_tokens += int(usage.get("total_tokens") or 0)
        llm_calls += int(usage.get("llm_calls") or 0)
    return {"scope":"own_rows","queries":len(rows),"avg_latency_ms":round(sum(lats)/len(lats),1),"p95_latency_ms":round(lats[min(len(lats)-1,int(len(lats)*.95))],1),"routes":routes,"handoffs":sum(1 for r in rows if r.handoff_triggered),"numerically_verified":sum(1 for r in rows if r.numerical_verified),"citation_verified":sum(1 for r in rows if r.citation_verified),"input_tokens":input_tokens,"output_tokens":output_tokens,"total_tokens":total_tokens,"llm_calls":llm_calls,"cache":cache_snapshot(),"cost":cost}

@router.get("/conversations/{conversation_id}/report.pdf")
def analysis_report(conversation_id: str, user: CurrentUser = Depends(get_current_user)):
    from html import escape
    from starlette.background import BackgroundTask
    from tempfile import NamedTemporaryFile
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    data=conversation_service.messages(user.sub, conversation_id)
    if not data: raise HTTPException(status_code=404, detail="Conversation not found")
    tmp=NamedTemporaryFile(delete=False,suffix='.pdf'); tmp.close(); styles=getSampleStyleSheet()
    story=[Paragraph('FinDoc Analyzer - Auditable Financial Analysis',styles['Title']),Paragraph(escape(data.get('title','Financial analysis')),styles['Heading2']),Spacer(1,12)]
    for m in data.get('messages',[]):
        label='Question' if m.get('role')=='user' else 'FinDoc'
        story.append(Paragraph(label,styles['Heading3']))
        safe=str(m.get('content','')).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('\n','<br/>')
        story.append(Paragraph(safe,styles['BodyText'])); story.append(Spacer(1,8))
        payload=m.get('payload') or {}
        if payload.get('financial_report'):
            from app.services.financial_report_export import report_flowables
            story.extend(report_flowables(payload['financial_report'],styles))
        ev=payload.get('evidence') or []
        if ev:
            rows=[["Metric","Value","Period","Source"]]+[[str(e.get('metric','')),str(e.get('display_value','')),str(e.get('period','')),str(e.get('source',''))] for e in ev[:12]]
            t=Table(rows,repeatRows=1,colWidths=[120,90,70,160]); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#17345b')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('GRID',(0,0),(-1,-1),.25,colors.HexColor('#9aa8b5')),('FONTSIZE',(0,0),(-1,-1),7),('VALIGN',(0,0),(-1,-1),'TOP')]))
            story.append(t); story.append(Spacer(1,8))
        if payload.get('trace_id'): story.append(Paragraph(f"Trace ID: {payload['trace_id']}",styles['Italic']))
        usage=(payload.get('audit') or {}).get('token_usage') or {}
        if usage:
            story.append(Paragraph(f"LLM token usage: input {usage.get('input_tokens',0):,} | output {usage.get('output_tokens',0):,} | total {usage.get('total_tokens',0):,} | calls {usage.get('llm_calls',0)}",styles['Italic']))
    from app.services.pdf_brand import HEADER_SPACE, header
    SimpleDocTemplate(tmp.name,pagesize=A4,rightMargin=32,leftMargin=32,topMargin=HEADER_SPACE,bottomMargin=32).build(story,onFirstPage=header('Auditable financial analysis'),onLaterPages=header('Auditable financial analysis'))
    if object_storage.r2_enabled():
        from app.services import stored_reports
        try:
            stored_reports.persist(Path(tmp.name),user.sub,filename=f'FinDoc_{conversation_id}.pdf',
                media_type='application/pdf',conversation_id=conversation_id)
        except object_storage.StorageUnavailable:
            Path(tmp.name).unlink(missing_ok=True)
            raise HTTPException(503,'Generated report could not be saved to private storage; retry later') from None
        except PermissionError:
            Path(tmp.name).unlink(missing_ok=True)
            raise HTTPException(404,'Report source not found') from None
    return FileResponse(tmp.name,media_type='application/pdf',filename=f'FinDoc_{conversation_id}.pdf',background=BackgroundTask(Path(tmp.name).unlink,missing_ok=True))
