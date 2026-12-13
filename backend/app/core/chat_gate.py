"""At most MAX_CONCURRENT_CHATS answers in flight (4 on the 512 MB Render plan).

Extra chat requests wait up to CHAT_BUSY_WAIT_S for a slot instead of competing for memory; if none
frees up they get a friendly 503 with Retry-After (the UI retries), never a crash or an out-of-memory
restart. A streamed answer holds its slot until the last byte is sent. Pure ASGI, so streaming works.
"""
from __future__ import annotations

import asyncio
import json

CHAT_PATHS = {("POST", "/api/query"), ("POST", "/api/query/stream")}
BUSY = ("FinDoc is answering several questions right now. Your question will be retried in a few seconds.")


class ChatConcurrencyMiddleware:
    def __init__(self, app, limit: int, wait_s: float):
        self.app = app
        self.limit = int(limit or 0)
        self.wait_s = float(wait_s)
        self._sem: asyncio.Semaphore | None = None

    async def __call__(self, scope, receive, send):
        if (not self.limit or scope.get("type") != "http"
                or (scope.get("method"), scope.get("path")) not in CHAT_PATHS):
            return await self.app(scope, receive, send)
        if self._sem is None:
            self._sem = asyncio.Semaphore(self.limit)
        try:
            await asyncio.wait_for(self._sem.acquire(), timeout=self.wait_s)
        except asyncio.TimeoutError:
            body = json.dumps({"detail": BUSY, "code": "busy", "retry_after_s": 3}).encode()
            await send({"type": "http.response.start", "status": 503,
                        "headers": [(b"content-type", b"application/json"), (b"retry-after", b"3"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        released = False

        def release():
            nonlocal released
            if not released:
                released = True
                self._sem.release()

        async def tracked_send(message):
            await send(message)
            if message.get("type") == "http.response.body" and not message.get("more_body"):
                release()
        try:
            await self.app(scope, receive, tracked_send)
        finally:
            release()
