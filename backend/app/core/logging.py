from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from app.core.settings import PROJECT_ROOT


def redact_query_secrets(text: str) -> str:
    text=re.sub(r'(?i)\b(rediss?://|postgres(?:ql)?(?:\+psycopg)?://)[^\s/@]+(?::[^\s/@]*)?@',r'\1[REDACTED]@',text)
    return re.sub(r'(?i)([?&](?:apikey|api_key|access_token|refresh_token|client_secret|authorization_code|code|token|x-amz-signature|x-amz-credential|x-amz-security-token)=)[^&\s"]+', r'\1[REDACTED]', text)


class QuerySecretFilter(logging.Filter):
    def filter(self,record):
        # Preserve Uvicorn's five formatting arguments while sanitizing its URL.
        if isinstance(record.args,tuple):
            record.args=tuple(redact_query_secrets(v) if isinstance(v,str) else v for v in record.args)
        elif isinstance(record.args,dict):
            record.args={k:redact_query_secrets(v) if isinstance(v,str) else v for k,v in record.args.items()}
        if isinstance(record.msg,str):record.msg=redact_query_secrets(record.msg)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_query_secrets(record.getMessage()),
        }
        for key in ("request_id", "trace_id", "route", "latency_ms", "board"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = redact_query_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(log_name: str = "findoc.log") -> None:
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    for name in ('uvicorn.access','uvicorn.error','httpx','httpcore'):
        target=logging.getLogger(name)
        if not any(isinstance(f,QuerySecretFilter) for f in target.filters):target.addFilter(QuerySecretFilter())

    console = logging.StreamHandler()
    console.setFormatter(JsonFormatter())
    root.addHandler(console)

    file_handler = logging.FileHandler(log_dir / Path(log_name).name, encoding="utf-8")
    file_handler.setFormatter(JsonFormatter())
    root.addHandler(file_handler)
