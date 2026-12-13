"""Opt-in, cached model health. Never called by /api/live; no dev/test spend."""
import os
import time
from threading import Lock
from app.core.settings import settings
from app.core.model_provider import completion_options
_LOCK=Lock()
_RESULT={"llm_ok": None, "state": "not_probed"}
_LAST=None


def probe():
    global _RESULT, _LAST
    if (not settings.health_llm_probe_enabled or settings.app_env != "production"
            or os.environ.get("FINDOC_CLOUD_IO_DISABLED", "").lower() in {"1", "true"}):
        return {"llm_ok": None, "state": "probe_disabled", "configured":settings.model_configured}
    with _LOCK:
        now=time.monotonic()
        if _LAST is not None and now-_LAST < 300:return dict(_RESULT)
        _LAST=now
        try:
            from app.services.llm_service import llm_service
            response=llm_service._ensure().chat.completions.create(**completion_options(limit=256),
                messages=[{"role":"user","content":"Hi"}])
            llm_service._record_usage(response,"health_probe")
            _RESULT={"llm_ok":True,"state":"ok"}
        except Exception as exc:
            from app.services.provider_health import unavailable
            unavailable(exc,"health_probe")
            _RESULT={"llm_ok":False,"state":"provider_unavailable"}
        return dict(_RESULT)
