from __future__ import annotations
from app.services.provider_health import handle_errors

import base64
import json
import hashlib
import logging
import threading
import time
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any, Optional

from app.core.model_provider import sdk_client,normalize_chat_options,completion_options

from app.core.settings import settings

logger = logging.getLogger(__name__)


PROCESS_TOKENS = {"input_tokens": 0, "output_tokens": 0, "calls": 0}
_PROCESS_LOCK = threading.Lock()


def process_tally(input_tokens: int, output_tokens: int) -> None:
    """Every chat-model call in this process, inside a request or not (the evaluation judge), for run costs (2b)."""
    with _PROCESS_LOCK:
        PROCESS_TOKENS["input_tokens"] += int(input_tokens or 0)
        PROCESS_TOKENS["output_tokens"] += int(output_tokens or 0)
        PROCESS_TOKENS["calls"] += 1


@dataclass
class UsageTracker:
    """Per-request Azure Chat Completions token accounting.

    The tracker is stored in a ContextVar. ``asyncio.to_thread`` copies the current
    context, and the mutable tracker object is therefore shared by FinDoc's worker
    threads for a single request without leaking usage across concurrent users.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0
    models: dict[str, dict[str, int]] = field(default_factory=dict)
    operations: dict[str, dict[str, int]] = field(default_factory=dict)
    prompts: list[dict] = field(default_factory=list)
    model_invocations: list[dict] = field(default_factory=list)
    trace_id: str|None = None
    parent_span_id: str|None = None
    performance: Any = None
    performance_token: Any = field(default=None,repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, *, model: str, operation: str, input_tokens: int, output_tokens: int, total_tokens: int) -> None:
        with self._lock:
            self.input_tokens += int(input_tokens or 0)
            self.output_tokens += int(output_tokens or 0)
            self.total_tokens += int(total_tokens or (input_tokens or 0) + (output_tokens or 0))
            self.llm_calls += 1
            for bucket, key in ((self.models, model or "unknown"), (self.operations, operation or "completion")):
                row = bucket.setdefault(key, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0})
                row["input_tokens"] += int(input_tokens or 0)
                row["output_tokens"] += int(output_tokens or 0)
                row["total_tokens"] += int(total_tokens or (input_tokens or 0) + (output_tokens or 0))
                row["calls"] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "total_tokens": self.total_tokens,
                "llm_calls": self.llm_calls,
                "models": {k: dict(v) for k, v in self.models.items()},
                "operations": {k: dict(v) for k, v in self.operations.items()},
                "prompts": [dict(v) for v in self.prompts],
                "model_invocations": [dict(v) for v in self.model_invocations],
                "scope": "Selected-provider chat-completion calls executed by the FinDoc request",
                "performance": self.performance.snapshot() if self.performance else {},
                "note": "Embedding-token usage and third-party MCP calls are not included in this chat-token counter.",
            }


_USAGE_TRACKER: ContextVar[UsageTracker | None] = ContextVar("findoc_llm_usage_tracker", default=None)
# Scoped default reasoning effort for small classification calls made through
# helpers whose signatures (and test stubs) must not change, e.g. the router.
_SCOPED_EFFORT: ContextVar[str | None] = ContextVar("findoc_llm_scoped_effort", default=None)


class LLMService:
    """Provider-selected model abstraction used by FinDoc.

    The selected provider is shared so the runtime, evaluation and
    observability paths all exercise the same deployed model.
    """

    # Effort values the deployment/api-version rejected; remembered per process so a
    # rejected value costs one failed call, not one per answer.
    _rejected_efforts: set = set()

    @classmethod
    def _effective_effort(cls, requested: str | None) -> str | None:
        if not requested:
            return None
        for candidate in ([requested, "low"] if requested == "minimal" else [requested]):
            if candidate not in cls._rejected_efforts:
                return candidate
        return None

    def __init__(self) -> None:
        self.client = sdk_client()
        self._streaming_unavailable = False

    def _ensure(self):
        if self.client is None:
            from app.services.provider_health import ProviderUnavailable
            raise ProviderUnavailable()
        return self.client

    def begin_usage_tracking(self, *, trace_id=None, parent_span_id=None) -> Token:
        from app.services.performance import CURRENT,Measurements
        perf=CURRENT.get() or Measurements();perf_token=CURRENT.set(perf)
        return _USAGE_TRACKER.set(UsageTracker(trace_id=trace_id,parent_span_id=parent_span_id,performance=perf,performance_token=perf_token))

    def record_prompt(self, metadata: dict) -> None:
        tracker=_USAGE_TRACKER.get()
        if tracker is not None:
            with tracker._lock:
                if metadata not in tracker.prompts:tracker.prompts.append(dict(metadata))

    def usage_snapshot(self) -> dict[str, Any]:
        tracker = _USAGE_TRACKER.get()
        if tracker is None:
            return {
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "llm_calls": 0,
                "models": {},
                "operations": {},
                "scope": "Selected-provider chat-completion calls executed by the FinDoc request",
                "note": "No tracked chat-completion call was required for this route.",
            }
        return tracker.snapshot()

    def end_usage_tracking(self, token: Token) -> None:
        try:
            from app.services.performance import CURRENT
            tracker=_USAGE_TRACKER.get()
            if tracker is not None and tracker.performance_token is not None:CURRENT.reset(tracker.performance_token)
            _USAGE_TRACKER.reset(token)
        except Exception:
            # Never let observability cleanup fail the user request.
            _USAGE_TRACKER.set(None)

    def _record_usage(self, response: Any, operation: str) -> None:
        tracker = _USAGE_TRACKER.get()
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        prompt = int(getattr(usage, "prompt_tokens", 0) or getattr(usage, "input_tokens", 0) or 0)
        completion = int(getattr(usage, "completion_tokens", 0) or getattr(usage, "output_tokens", 0) or 0)
        total = int(getattr(usage, "total_tokens", 0) or (prompt + completion))
        process_tally(prompt, completion)
        if tracker is None:
            return
        model = str(getattr(response, "model", None) or settings.llm_model or "Azure OpenAI")
        tracker.add(model=model, operation=operation, input_tokens=prompt, output_tokens=completion, total_tokens=total)

    def _completion_transport(self,client,kwargs,tracker,on_text=None):
        if (on_text is None and not settings.performance_streaming_measurement) or getattr(self,"_streaming_unavailable",False):
            return client.chat.completions.create(**kwargs)
        from types import SimpleNamespace
        started=time.perf_counter();first=None;pieces=[];usage=None;model=kwargs['model']
        with client.chat.completions.create(**kwargs,stream=True,stream_options={'include_usage':True}) as stream:
            for chunk in stream:
                if getattr(chunk,'usage',None) is not None:usage=chunk.usage
                model=getattr(chunk,'model',None) or model
                for choice in getattr(chunk,'choices',[]):
                    content=getattr(getattr(choice,'delta',None),'content',None)
                    if content:
                        if first is None:first=time.perf_counter()-started
                        pieces.append(content)
                        if on_text is not None:
                            # Accumulated text, not a delta: a tenacity retry restarts
                            # cleanly instead of duplicating partial output.
                            try:on_text(''.join(pieces))
                            except Exception:logger.debug('Draft text callback failed',exc_info=True)
        if tracker is not None and tracker.performance is not None and first is not None:
            tracker.performance.add('model_first_content_token',first)
            with tracker._lock:
                if tracker.model_invocations:tracker.model_invocations[-1]['first_content_token_ms']=round(first*1000,3)
        return SimpleNamespace(model=model,usage=usage,choices=[SimpleNamespace(message=SimpleNamespace(content=''.join(pieces)))])

    @handle_errors('completion')
    def complete(self, system: str, user: str, temperature: float = 0.1, *, on_text=None, reasoning_effort: str | None = None, allow_parameter_retry: bool = True, max_completion_tokens: int | None = None) -> str:
        """Chat completion.

        ``on_text(accumulated)`` streams partial output (called from this thread).
        ``reasoning_effort`` applies to GPT-5-family deployments only; None keeps
        the model default, so existing callers are unchanged.
        """
        client = self._ensure()
        reasoning_effort = "low" if settings.llm_provider == "openai" else (reasoning_effort or _SCOPED_EFFORT.get())
        deployment = settings.llm_model
        tracker=_USAGE_TRACKER.get()
        if tracker is not None:
            with tracker._lock:tracker.model_invocations.append({'system_sha256':hashlib.sha256(system.encode()).hexdigest(),
                'system_chars':len(system),'input_chars':len(user),'model':deployment,
                'reasoning_effort':reasoning_effort or 'model_default','streamed':on_text is not None})
        kwargs: dict[str, Any] = {
            "model": deployment,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        # GPT-5 family Azure deployments can reject explicit sampling parameters.
        if not deployment.lower().startswith("gpt-5"):
            kwargs["temperature"] = temperature
        elif LLMService._effective_effort(reasoning_effort):
            kwargs["reasoning_effort"] = LLMService._effective_effort(reasoning_effort)
        if max_completion_tokens:
            kwargs["max_completion_tokens"] = int(max_completion_tokens)   # e.g. large structured extraction
        kwargs=normalize_chat_options(kwargs)
        generation=None
        if tracker is not None and tracker.trace_id:
            try:
                from app.services.langfuse_service import get_client
                telemetry=get_client()
                if telemetry is not None:
                    generation=telemetry.start_observation(name='findoc.llm.chat_completion',as_type='generation',
                        trace_context={'trace_id':tracker.trace_id,**({'parent_span_id':tracker.parent_span_id} if tracker.parent_span_id else {})},
                        model=deployment,metadata={'system_sha256':hashlib.sha256(system.encode()).hexdigest(),
                            'system_chars':len(system),'input_chars':len(user),'prompt_contracts':[dict(p) for p in tracker.prompts]})
            except Exception:generation=None
        model_started=time.perf_counter()
        try:
            try:
                response = self._completion_transport(client,kwargs,tracker,on_text)
            except Exception as exc:
                if not allow_parameter_retry:raise
                # An older Azure api-version may reject reasoning_effort; retry once
                # without it rather than failing the user's answer.
                # A streaming verification restriction must keep ordinary answers available.
                if getattr(exc, 'status_code', None) == 403 and on_text is not None and 'verif' in str(exc).lower():
                    self._streaming_unavailable = True
                    response = self._completion_transport(client, kwargs, tracker, None)
                elif 'reasoning_effort' not in kwargs or 'reasoning' not in str(exc).lower():
                    raise
                else:
                    rejected=kwargs.pop('reasoning_effort')
                    LLMService._rejected_efforts.add(rejected)
                    retry_effort=LLMService._effective_effort(reasoning_effort)
                    if retry_effort:kwargs['reasoning_effort']=retry_effort
                    response = self._completion_transport(client,kwargs,tracker,on_text)
            if generation is not None:
                try:
                    usage=response.usage
                    generation.update(usage_details={'input':usage.prompt_tokens,'output':usage.completion_tokens},
                        output={'response_chars':len(response.choices[0].message.content or '')},
                        metadata={'performance':tracker.performance.snapshot() if tracker and tracker.performance else {}})
                except Exception:pass
        except Exception as exc:
            if generation is not None:
                try:generation.update(level='ERROR',status_message=type(exc).__name__)
                except Exception:pass
            raise
        finally:
            if tracker is not None and tracker.performance is not None:tracker.performance.add('model_execution',time.perf_counter()-model_started)
            if generation is not None:
                try:generation.end()
                except Exception:pass
        self._record_usage(response, "chat_completion")
        return (response.choices[0].message.content or "").strip()

    def scoped_effort(self, effort: str | None):
        """Context manager: default reasoning effort for calls made inside it."""
        from contextlib import contextmanager

        @contextmanager
        def _scope():
            token = _SCOPED_EFFORT.set(effort or None)
            try:
                yield
            finally:
                _SCOPED_EFFORT.reset(token)
        return _scope()

    def json(self, system: str, user: str, *, allow_parameter_retry: bool = True, max_completion_tokens: int | None = None) -> dict[str, Any]:
        options={} if allow_parameter_retry else {"allow_parameter_retry":False}
        if max_completion_tokens:options["max_completion_tokens"]=max_completion_tokens
        text = self.complete(system, user, temperature=0,**options)
        return self._json_from_model_text(text)


    @staticmethod
    def _json_from_model_text(text: str) -> dict[str, Any]:
        cleaned = str(text or "").strip().strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
        try:
            value = json.loads(cleaned, strict=False)          # control characters inside strings are tolerated
        except json.JSONDecodeError:
            start, end = cleaned.find("{"), cleaned.rfind("}")
            if start < 0 or end <= start:
                raise
            value = json.loads(cleaned[start:end + 1], strict=False)
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object")
        return value

    def analyze_financial_image(self, image_bytes: bytes, mime: str = "image/png") -> Optional[dict[str, Any]]:
        """One physical vision request per native-image upload, with local schema checks.

        No independent pixel verification is claimed. Unreadable regions stay missing;
        the extracted JSON feeds the normal evidence and governed arithmetic paths.
        """
        try:
            client = self._ensure()
            encoded = base64.b64encode(image_bytes).decode("ascii")
            image_url = f"data:{mime};base64,{encoded}"
            schema = {
                "title": None, "type": "unknown", "currency": None, "unit": None,
                "periods": [], "kpis": [], "tables": [], "segments": [],
                "guidance": [], "risks": [], "footnotes": [], "unreadable": [],
            }
            extraction_prompt = (
                "You are FinDoc's financial vision extractor. Return ONLY valid JSON. "
                "Read every clearly visible financial fact. Do not infer cropped or unreadable content. "
                "Preserve signs, decimals, currencies, units, dates/periods, row/column labels and footnotes exactly. "
                "Use this top-level schema: " + json.dumps(schema) + ". "
                "kpis items: {label,value,unit,currency,period,scope}. "
                "tables items: {title,headers,rows,footnotes}; rows must preserve cell order. "
                "segments items: {name,metrics}. guidance/risks are visible statements only. "
                "Put uncertain/unreadable visible regions in unreadable rather than guessing."
            )
            first = client.chat.completions.create(
                **completion_options(),
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": extraction_prompt},
                    {"type": "image_url", "image_url": {"url": image_url}},
                ]}],
            )
            self._record_usage(first, "image_structured_extraction")
            raw = first.choices[0].message.content or "{}"
            extraction = self._json_from_model_text(raw)
            # Normalize required list fields so downstream code never sees a missing
            # collection merely because the model omitted an empty optional field.
            normalized = dict(schema)
            normalized.update(extraction)
            for key in ("periods", "kpis", "tables", "segments", "guidance", "risks", "footnotes", "unreadable"):
                if not isinstance(normalized.get(key), list):
                    normalized[key] = []

            validation = {"verified":False,"completeness":0.0,"numeric_consistency":0.0,
                "missing_items":normalized['unreadable'],"suspicious_items":[],"corrections":[],
                "method":"image_structured_validation: local schema checks only; verify against original"}
            return {"extraction": normalized, "validation": validation}
        except Exception as exc:
            from app.services.provider_health import unavailable
            unavailable(exc,'vision_analysis')
            logger.info("Structured Azure image analysis unavailable: %s", type(exc).__name__)
            return None

    def caption_image(self, image_bytes: bytes, mime: str = "image/png") -> Optional[str]:
        """Best-effort chart/figure captioning with the same Azure multimodal deployment."""
        try:
            client = self._ensure()
            encoded = base64.b64encode(image_bytes).decode("ascii")
            response = client.chat.completions.create(
                **completion_options(),
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": (
                            "Extract this financial image for an audit-grade financial knowledge base. Read ALL clearly visible "
                            "headline KPIs, table rows/columns, segment values, periods, units, guidance ranges, risk callouts, "
                            "chart labels and footnotes. Preserve exact visible numbers and units. Separate reported/visible values "
                            "from any derived observation. Do not guess unreadable text. Return compact Markdown with headings "
                            "VISIBLE KPIS, TABLES, SEGMENTS, GUIDANCE/RISKS, and VISUAL TRENDS so downstream structured extraction "
                            "can recover every visible fact."
                        )},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
                    ],
                }],
            )
            self._record_usage(response, "image_caption")
            return (response.choices[0].message.content or "").strip() or None
        except Exception as exc:
            from app.services.provider_health import unavailable
            unavailable(exc,'image_caption')
            logger.info("Azure image captioning unavailable for this document: %s", type(exc).__name__)
            return None


    _PAGE_PROMPTS = {
        "ocr": ("This is a scanned page of a financial document. Transcribe ALL visible text and tables as Markdown, in reading "
                "order. Keep every number, sign, unit, period label and footnote exactly as printed. Rebuild tables as Markdown "
                "tables with their headers. Write [unreadable] for anything you cannot read; never guess or summarise."),
        "chart": ("This image is from a financial report. If it is a chart or graph with readable values, return a Markdown table "
                  "with columns: series | category or period | value | unit, one row per data point whose value is printed or "
                  "clearly readable on the chart. If a point has no printed value, write 'not printed' in the value column "
                  "instead of estimating. Add one line before the table: 'Chart: <title> (axis units)'. If the image is not a "
                  "chart with readable values (a photo, logo or decoration), reply exactly NO_CHART."),
    }

    def read_page_image(self, image_bytes: bytes, purpose: str = "ocr", mime: str = "image/png") -> Optional[str]:
        """Vision reading at upload (MASTER RUN 4, 2.1): OCR of a scanned page, or the values shown in a chart image."""
        try:
            client = self._ensure()
            encoded = base64.b64encode(image_bytes).decode("ascii")
            response = client.chat.completions.create(
                **completion_options(),
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": self._PAGE_PROMPTS.get(purpose, self._PAGE_PROMPTS["ocr"])},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
                ]}],
            )
            self._record_usage(response, f"page_{purpose}")
            return (response.choices[0].message.content or "").strip() or None
        except Exception as exc:
            from app.services.provider_health import unavailable
            unavailable(exc,'page_reading')
            logger.info("Azure page reading (%s) unavailable: %s", purpose, type(exc).__name__)
            return None


llm_service = LLMService()
