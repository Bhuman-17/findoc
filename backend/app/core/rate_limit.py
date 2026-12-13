"""Per-user request budgets for the expensive endpoints (model and provider calls).

Each caller (hash of the bearer token, else client address) gets a sliding
one-minute budget per bucket. Budgets are enforced per process in memory and,
when Redis is configured, across processes with cache_service.admit (which
fails open on a Redis outage, so the local guard still applies).

Exceeding a budget returns 429 in the API's normal error shape with Retry-After.
"""
from __future__ import annotations

import hashlib
import threading
import time
import anyio
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.settings import settings

# (method, path, bucket, exact); first match wins. Board commands (pause/resume) are not budgeted.
RULES = (
    ("POST", "/api/query", "chat", False),
    ("POST", "/api/research/", "chat", False),
    ("POST", "/api/documents/upload", "upload", True),
    ("POST", "/api/portfolio-review/upload", "upload", True),
    ("POST", "/api/board/runs", "board", True),
    ("POST", "/api/voice/", "voice", False),
    ("GET", "/api/market/history", "chat", True),
    ("GET", "/api/market/overview", "chat", True),
    ("GET", "/api/markets/today", "chat", True),
    ("POST", "/api/compare/companies", "board", True),
    ("POST", "/api/portfolio/checkup", "board", True),
    ("POST", "/api/portfolio/checkup/parse", "upload", True),
)


def limits() -> dict[str, int]:
    return {"chat": settings.rate_limit_chat_per_minute, "upload": settings.rate_limit_upload_per_minute,
            "board": settings.rate_limit_board_per_minute, "voice": settings.rate_limit_voice_per_minute}


def bucket_for(method: str, path: str) -> str | None:
    path = path.rstrip("/") or "/"
    for m, prefix, bucket, exact in RULES:
        if method == m and (path == prefix.rstrip("/") if exact else path.startswith(prefix)):
            return bucket
    return None


def caller_key(headers, client_host: str | None) -> str:
    auth = headers.get("authorization") or ""
    if auth.lower().startswith("bearer ") and len(auth) > 20:
        return "t:" + hashlib.sha256(auth.encode()).hexdigest()[:24]   # never store the token itself
    return "ip:" + (client_host or "unknown")


class SlidingWindow:
    def __init__(self, seconds: float = 60.0):
        self.seconds = seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def admit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        """(allowed, retry_after_seconds)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.seconds:
                hits.popleft()
            if len(hits) >= limit:
                return False, max(1, int(self.seconds - (now - hits[0])) + 1)
            hits.append(now)
            if len(self._hits) > 50_000:            # bound memory under abuse
                for k in [k for k, v in self._hits.items() if not v][:10_000]:
                    self._hits.pop(k, None)
            return True, 0


_window = SlidingWindow()
_REDIS_WORKERS = anyio.CapacityLimiter(8)


def _distributed_admit(key, limit):
    from app.services import cache_service
    return not cache_service.enabled() or cache_service.admit("rate:" + key, limit=limit, seconds=60)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if not settings.rate_limit_enabled:
            return await call_next(request)
        bucket = bucket_for(request.method, request.url.path)
        limit = limits().get(bucket or "", 0)
        if not bucket or limit <= 0:
            return await call_next(request)
        key = f"{bucket}:{caller_key(request.headers, request.client.host if request.client else None)}"
        allowed, retry = _window.admit(key, limit)
        if allowed:
            try:
                # A slow TLS/Redis call must not stop unrelated requests or liveness.
                if not await anyio.to_thread.run_sync(_distributed_admit, key, limit, limiter=_REDIS_WORKERS):
                    allowed, retry = False, 60
            except Exception:
                pass
        if allowed:
            return await call_next(request)
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(status_code=429, headers={"Retry-After": str(retry)},
                            content={"detail": f"Too many requests. Please wait {retry} seconds and try again.",
                                     "error": {"code": "rate_limited", "request_id": request_id}})
