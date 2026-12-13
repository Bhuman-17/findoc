# FinDoc API (FastAPI) and, with a different command, the MCP gateway.
# Build from the repository root:  docker build -f backend/Dockerfile -t findoc-api .
# Secrets are NEVER baked in: pass them at run time (env file / platform secrets).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 PGCLIENTENCODING=UTF8 \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
RUN apt-get update && apt-get install -y --no-install-recommends curl libpq5 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv

WORKDIR /app/backend
# Dependencies first (cached layer), exactly as locked in uv.lock.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev
COPY backend/ ./
COPY mcp-server/ /app/mcp-server/
COPY evaluation/ /app/evaluation/
COPY data/ /app/data/
# One-off admin commands for the Render Shell (policy PDF ingestion, Neon SQL generation).
COPY scripts/maintenance/ /app/scripts/maintenance/

RUN useradd --system --uid 10001 --home /app findoc \
 && mkdir -p /app/storage/uploads /app/storage/extracted /app/storage/llamaparse /app/logs \
 && chown -R findoc /app/storage /app/logs
USER findoc
ENV PATH=/opt/venv/bin:$PATH APP_ENV=production
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 CMD curl -fsS "http://127.0.0.1:${PORT:-8000}/api/live" || exit 1
# One worker by default: the 512 MB Render Starter plan ran out of memory with two (2026-11-12).
# PORT and WEB_CONCURRENCY come from the platform; exec keeps uvicorn as PID 1 for clean shutdowns.
# Small-instance limits (overridable from the platform). The MCP gateway runs inside this process.
ENV WEB_CONCURRENCY=1 MCP_SERVER_URL=inprocess DB_POOL_SIZE=3 DB_MAX_OVERFLOW=2 \
    MAX_CONCURRENT_CHATS=4 CHAT_BUSY_WAIT_S=20 MAX_CONCURRENT_INGESTIONS=1 MAX_HEAVY_JOBS=1 BOARD_PRELOAD_FILINGS=0 FILINGS_FETCH_WORKERS=1
# Preload and parallel filing parses are off on 512 MB: one annual-report PDF parse peaks at ~+115 MB, and a
# background preload during live traffic is the likely cause of a restart on 2026-11-13. Enable on a 2 GB plan.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*' --workers ${WEB_CONCURRENCY:-1}"]
