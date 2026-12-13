"""Markets today, Compare companies and Portfolio check-up (signed-in users only).

Markets today answers from a cache in about a second. Compare and Portfolio start a background job the page
polls: live status lines from the working agent, result cards as they finish, Stop. Jobs belong to their owner.
"""
from __future__ import annotations

from typing import Literal, Optional

import time

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.services import page_jobs
from app.services.auth_service import CurrentUser, get_current_user

router = APIRouter(prefix="/api", tags=["Pages"])


@router.get("/markets/today")
def markets_today(user: CurrentUser = Depends(get_current_user), include_news: bool = True):
    from app.services.markets_today import today
    return today(include_news=include_news)


class Slot(BaseModel):
    document_id: Optional[str] = Field(default=None, max_length=64)
    name: Optional[str] = Field(default=None, max_length=120)
    label: Optional[str] = Field(default=None, max_length=200)


class CompareRequest(BaseModel):
    a: Slot
    b: Slot


@router.post("/compare/companies", status_code=202)
def compare_companies(payload: CompareRequest, user: CurrentUser = Depends(get_current_user)):
    slots = [payload.a.model_dump(), payload.b.model_dump()]
    if any(not (s.get("document_id") or (s.get("name") or "").strip()) for s in slots):
        raise HTTPException(400, "Choose a report or type a company name in both slots.")
    docs = [s["document_id"] for s in slots if s.get("document_id")]
    if docs:
        from app.api.routes import _assert_document_access
        _assert_document_access(docs, user)
    from app.services.compare_companies import build
    return page_jobs.start("compare", user.sub, lambda job: build(job, slots), on_done=_saver("compare", {"a": slots[0], "b": slots[1]}))


def _saver(page: str, inputs: dict, name: Optional[str] = None):
    """Store a finished result for its owner (history opens it again instantly)."""
    def save(job):
        from app.services import page_history
        if job.errors.get("scorecard") and page == "compare":
            return                                            # nothing to show again
        sections = dict(job.sections)
        title = name or page_history.auto_title(page, inputs, sections)
        result = {"sections": sections, "errors": dict(job.errors), "agents": job.public()["agents"],
                  "steps": [{k: s.get(k) for k in ("agent", "agent_name", "text", "state")} for s in job.steps],
                  "elapsed_s": round(time.time() - job.started, 1)}
        score = (sections.get("summary") or {}).get("score") if page == "portfolio" else None
        job.history_id = page_history.save(job.owner, page, title, inputs, result, score=score, named=bool(name),
                                           mode=sections.get("mode"))
    return save


class Holding(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    amount: Optional[float] = Field(default=None, ge=0, le=1e12)
    quantity: Optional[float] = Field(default=None, ge=0, le=1e9)
    pct: Optional[float] = Field(default=None, ge=0, le=100)


class CheckupRequest(BaseModel):
    holdings: list[Holding] = Field(min_length=1, max_length=40)
    risk: Literal["low", "medium", "high"] = "medium"
    extra_inr: Optional[float] = Field(default=None, ge=0, le=1e11)
    name: Optional[str] = Field(default=None, max_length=120)


@router.post("/portfolio/checkup", status_code=202)
def portfolio_checkup(payload: CheckupRequest, user: CurrentUser = Depends(get_current_user)):
    from app.services.portfolio_checkup import build
    rows = [h.model_dump() for h in payload.holdings]
    if not any(h.get("amount") or h.get("quantity") or h.get("pct") for h in rows):
        raise HTTPException(400, "Add an amount, quantity or weight for each holding.")
    name = (payload.name or "").strip() or None
    from app.services.user_memory import portfolio_defaults
    risk,memory_note=portfolio_defaults(user.sub,payload.risk,'risk' in payload.model_fields_set)
    inputs = {"holdings": rows, "risk": risk, "extra_inr": payload.extra_inr, **({"name": name} if name else {})}
    def work(job):
        build(job, rows, risk, payload.extra_inr)
        if memory_note:
            summary=dict(job.sections.get('summary') or {});summary['memory_note']=memory_note
            job.put('summary',summary,agent='portfolio')
    return page_jobs.start("portfolio", user.sub, work,
                           on_done=_saver("portfolio", inputs, name))


@router.post("/portfolio/checkup/parse")
async def portfolio_parse(file: UploadFile = File(...), user: CurrentUser = Depends(get_current_user)):
    from app.services.portfolio_checkup import CheckupInputError, parse_file
    raw = await file.read(2 * 1024 * 1024 + 1)
    try:
        return parse_file(file.filename or "holdings.csv", raw)
    except CheckupInputError as exc:
        raise HTTPException(400, str(exc)) from None


@router.get("/portfolio/checkup/template.csv", response_class=PlainTextResponse)
def portfolio_template(user: CurrentUser = Depends(get_current_user)):
    from app.services.portfolio_checkup import template_csv
    return PlainTextResponse(template_csv(), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="findoc-portfolio-template.csv"'})


@router.get("/portfolio/checkup/sample")
def portfolio_sample(name: Optional[str] = Query(default=None, max_length=40), user: CurrentUser = Depends(get_current_user)):
    """The default sample, or one of the named one-click samples (beginner, it-heavy, balanced)."""
    from app.services.portfolio_checkup import SAMPLE, SAMPLES
    if name:
        if name not in SAMPLES:
            raise HTTPException(404, "Unknown sample portfolio.")
        return {"name": name, **SAMPLES[name]}
    return {"holdings": SAMPLE, "risk": "medium",
            "examples": [{"name": k, "label": v["label"], "risk": v["risk"]} for k, v in SAMPLES.items()]}


class SaveRequest(BaseModel):
    name: str = Field(default="My portfolio", max_length=150)
    risk: Literal["low", "medium", "high"] = "medium"
    holdings: list[dict] = Field(min_length=1, max_length=60)


@router.post("/portfolio/checkup/save", status_code=201)
def portfolio_save(payload: SaveRequest, user: CurrentUser = Depends(get_current_user)):
    from app.services.portfolio_review import save_portfolio
    rows = [{"asset_name": str(h.get("label") or h.get("name") or "")[:150], "asset_type": str(h.get("asset_type") or "")[:60],
             "sector": str(h.get("sector") or "")[:80],
             "allocation_percentage": round(float(h.get("weight") or 0), 4),
             "market_value": float(h["amount"]) if h.get("amount") else None} for h in payload.holdings if h.get("label") or h.get("name")]
    try:
        pid = save_portfolio(user.sub, name=payload.name, risk_category=payload.risk.title(), holdings=rows)
    except PermissionError:
        raise HTTPException(403, "Sign in to save a portfolio.") from None
    return {"portfolio_id": pid, "saved": len(rows)}


class AskAboutRequest(BaseModel):
    question: str = Field(min_length=1, max_length=600)
    job_id: Optional[str] = Field(default=None, max_length=80)
    history_id: Optional[str] = Field(default=None, max_length=80)
    history: list[dict] = Field(default_factory=list, max_length=8)


@router.post("/pages/ask")
def ask_about_result(payload: AskAboutRequest, user: CurrentUser = Depends(get_current_user)):
    """B-22: 'Ask about this' under a Compare or Portfolio result. The result is loaded server-side for this owner."""
    from app.services import context_ask
    from app.services.guardrails import financial_guardrails
    security = financial_guardrails.check_security(payload.question)
    if not security.allowed:
        return {"ok": False, "answer": financial_guardrails.blocked_answer(security.reason, payload.question), "cards": []}
    if not (payload.job_id or payload.history_id):
        raise HTTPException(400, "Open a comparison or check-up result first.")
    return context_ask.answer(user.sub, payload.question, job_id=payload.job_id, history_id=payload.history_id,
                              history=[{"q": str(h.get("q", ""))[:300], "a": str(h.get("a", ""))[:600]} for h in payload.history])


@router.get("/pages/jobs/{job_id}")
def job_status(job_id: str, user: CurrentUser = Depends(get_current_user)):
    job = page_jobs.get(job_id, user.sub)
    if not job:
        raise HTTPException(404, "This result has expired. Run it again.")
    return job


@router.post("/pages/jobs/{job_id}/stop")
def job_stop(job_id: str, user: CurrentUser = Depends(get_current_user)):
    job = page_jobs.stop(job_id, user.sub)
    if not job:
        raise HTTPException(404, "This result has expired.")
    return job


# -- history (MASTER RUN 3, task 2) -------------------------------------------------------------------------------------
@router.get("/history/{page}")
def history_list(page: Literal["portfolio", "compare"], user: CurrentUser = Depends(get_current_user)):
    from app.services import page_history
    out = {"items": page_history.listing(user.sub, page)}
    if page == "portfolio":
        out["portfolios"] = page_history.portfolios(user.sub)
    return out


@router.get("/history/item/{uid}")
def history_get(uid: str, user: CurrentUser = Depends(get_current_user)):
    from app.services import page_history
    item = page_history.get(user.sub, uid)
    if not item:
        raise HTTPException(404, "This saved result was not found.")
    return item


class RenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.patch("/history/item/{uid}")
def history_rename(uid: str, payload: RenameRequest, user: CurrentUser = Depends(get_current_user)):
    """Save portfolio: name a check-up so it appears under My portfolios."""
    from app.services import page_history
    item = page_history.rename(user.sub, uid, payload.name)
    if not item:
        raise HTTPException(404, "This saved result was not found.")
    return item


@router.delete("/history/item/{uid}")
def history_delete(uid: str, user: CurrentUser = Depends(get_current_user)):
    from app.services import page_history
    if not page_history.remove(user.sub, uid):
        raise HTTPException(404, "This saved result was not found.")
    return {"deleted": uid}


@router.delete("/history/portfolio")
def history_delete_portfolio(name: str = Query(min_length=1, max_length=255), user: CurrentUser = Depends(get_current_user)):
    from app.services import page_history
    return {"deleted": page_history.remove_portfolio(user.sub, name)}
