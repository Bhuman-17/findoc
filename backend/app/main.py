from __future__ import annotations

import logging
import os
import re
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.api import router
from app.api.analytics import router as analytics_router
from app.api.docs_ui import install_swagger
from app.api.errors import install_error_handlers,ERROR_RESPONSES,unexpected_error
from app.api.operations import router as operations_router
from app.fin.actions.routes import router as fin_actions_router
from app.investment.routes import router as investment_board_router
from app.core.logging import configure_logging
from app.core.settings import settings
from app.db.init_db import create_app_tables, prepare_schema  # create_app_tables kept for compatibility imports
from app.services.ingestion_job_service import recover_interrupted_jobs, run_ingestion_job
from concurrent.futures import ThreadPoolExecutor
from app.services.auth_service import validate_auth_configuration

configure_logging()

def _content_security_policy() -> str:
    """Production lists the public API origin (PUBLIC_API_URL, default the Render URL) instead of the
    local development addresses; development keeps 127.0.0.1:8000/8010 for the OneClick setup."""
    import os
    if settings.app_env.strip().lower() in ("production", "staging"):
        api = os.getenv("PUBLIC_API_URL", "https://findoc-api-vjie.onrender.com").rstrip("/")
        local = api
    else:
        local = "http://127.0.0.1:8000 http://127.0.0.1:8010"
    return ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            f"connect-src 'self' {local} https://*.auth0.com https://*.openai.azure.com https://cloud.langfuse.com "
            "https://api.elevenlabs.io https://*.elevenlabs.io wss://api.elevenlabs.io wss://*.elevenlabs.io; "
            "media-src 'self' blob: data: https://*.elevenlabs.io; frame-ancestors 'none'")


_CSP = _content_security_policy()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request.state.request_id=uuid.uuid4().hex
        try:response = await call_next(request)
        except Exception as exc:response=await unexpected_error(request,exc)
        response.headers.setdefault('X-Request-ID',request.state.request_id)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", _CSP)
        if settings.app_env.strip().lower() in ("production", "staging"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

logger = logging.getLogger(__name__)
# Only a commit hash is public; malformed environment values are never echoed.
def _revision(value):
    return value.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", value or "") else None


BUILD_REVISION = _revision(os.environ.get("RENDER_GIT_COMMIT"))
_recovery_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="findoc-ingestion-recovery")


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_auth_configuration()
    if settings.app_env.strip().lower()=='production':
        from app.db.production_guard import require_production_role
        from app.db.session import engine
        require_production_role(engine)
    try:
        prepare_schema(settings.app_env)
        for job_uid, path, filename in recover_interrupted_jobs():
            _recovery_workers.submit(run_ingestion_job, job_uid, path, filename)
        logger.info("FinDoc application tables ready")
    except Exception as exc:
        # A production instance must not advertise availability while its
        # persistence layer is broken. Local development can still expose
        # diagnostics when PostgreSQL is temporarily unavailable.
        if settings.app_env.strip().lower() == "production":
            logger.exception("FinDoc production startup blocked: persistence unavailable")
            raise
        logger.warning("Database startup is degraded: %s", type(exc).__name__)
    # Warm the model graphs and the Azure OpenAI connection in the background (no completion,
    # no cost) so the first question after a restart is not slow; skipped in default tests.
    from app.chat import warmup
    if warmup.enabled():
        _recovery_workers.submit(warmup.warm_up)
        from app.investment import preload
        preload.start_in_background()   # Board filings, one company at a time after 90 s
    yield


app = FastAPI(
    title="FinDoc Analyzer API",
    docs_url=None,
    version="6.5.0",
    description="Financial report intelligence using LlamaIndex RAG, structured SQL, MCP, guardrails, Langfuse and human handoff.",
    lifespan=lifespan,
    responses=ERROR_RESPONSES,
)

from app.core.chat_gate import ChatConcurrencyMiddleware
app.add_middleware(ChatConcurrencyMiddleware, limit=settings.max_concurrent_chats, wait_s=settings.chat_busy_wait_s)
from app.core.rate_limit import RateLimitMiddleware
app.add_middleware(RateLimitMiddleware)          # inside SecurityHeaders: 429s keep request id + headers
app.add_middleware(SecurityHeadersMiddleware)
from app.db.scope import DatabaseScopeMiddleware
app.add_middleware(DatabaseScopeMiddleware)
from app.services.performance import PerformanceMiddleware
app.add_middleware(PerformanceMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=([settings.frontend_url] if settings.app_env.strip().lower() == "production"
                   else list(dict.fromkeys([settings.frontend_url, "http://127.0.0.1:5173", "http://localhost:5173"]))),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
    expose_headers=['X-Request-ID'],
)
app.include_router(router)
app.include_router(analytics_router)
app.include_router(fin_actions_router)
app.include_router(investment_board_router)
app.include_router(operations_router)
from app.api.capstone import router as capstone_router
app.include_router(capstone_router)
from app.api.portfolio_review import router as portfolio_review_router
app.include_router(portfolio_review_router)
from app.api.market_history import router as market_history_router
app.include_router(market_history_router)
from app.api.pages import router as pages_router
app.include_router(pages_router)
from app.api.history_v1 import router as history_v1_router
app.include_router(history_v1_router)
from app.api.admin_v1 import router as admin_v1_router
app.include_router(admin_v1_router)
from app.api.user_memory import router as user_memory_router
app.include_router(user_memory_router)
install_error_handlers(app)
install_swagger(app)


@app.get("/")
def root():
    return {"name": "FinDoc Analyzer", "docs": "/docs", "health": "/api/health"}


@app.get("/api/live", include_in_schema=False)
async def live():
    """Liveness for container orchestrators: the process answers; no dependencies checked."""
    from app.chat.warmup import status
    return {"status": "live", "warmup": status(), "version": app.version, "commit": BUILD_REVISION}


@app.get("/api/ready", include_in_schema=False)
def ready():
    """Readiness: the database answers a trivial query (cheap; /api/health is the full diagnostic)."""
    from fastapi.responses import JSONResponse
    from sqlalchemy import text
    from app.db.session import engine
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "not_ready", "database": type(exc).__name__})
    return {"status": "ready"}
