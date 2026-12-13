"""v1 history panel API: one paged list, rename, pin, delete and PDF for every results page (MASTER RUN 4, 1.1).

  GET    /api/v1/history/{source}?limit=&cursor=&q=     source = ask | board | portfolio | compare
  PATCH  /api/v1/history/{source}/{ref}                 {"title"?: str, "pinned"?: bool}
  DELETE /api/v1/history/{source}/{ref}
  GET    /api/v1/history/{source}/{ref}/pdf

Every call acts only on the signed-in user's own rows (owner filter in each query; row-level security also applies).
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from app.services.auth_service import CurrentUser, get_current_user, has_permission

router = APIRouter(prefix="/api/v1/history", tags=["History"])
Source = Literal["ask", "board", "portfolio", "compare"]


@router.get("/{source}")
def history_list(source: Source, limit: int = Query(default=20, ge=1, le=100), cursor: Optional[str] = Query(default=None, max_length=12),
                 q: str = Query(default="", max_length=120), user: CurrentUser = Depends(get_current_user)):
    from app.services import history_index
    return history_index.listing(user.sub, source, limit=limit, cursor=cursor, q=q,
                                 can_read_all=has_permission(user, "docs:read_all"))


class HistoryUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=160)
    pinned: Optional[bool] = None


@router.patch("/{source}/{ref}")
def history_update(source: Source, ref: str, payload: HistoryUpdate, user: CurrentUser = Depends(get_current_user)):
    from app.services import history_index
    if payload.title is None and payload.pinned is None:
        raise HTTPException(422, "Nothing to change.")
    try:
        ok = history_index.update(user.sub, source, ref[:80], title=payload.title, pinned=payload.pinned)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not ok:
        raise HTTPException(404, "This item was not found.")
    return {"source": source, "id": ref, **payload.model_dump(exclude_none=True)}


@router.delete("/{source}/{ref}")
def history_delete(source: Source, ref: str, user: CurrentUser = Depends(get_current_user)):
    from app.services import history_index
    try:
        ok = history_index.remove(user.sub, source, ref[:80])
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if not ok:
        raise HTTPException(404, "This item was not found.")
    return {"deleted": ref}


@router.get("/{source}/{ref}/pdf")
def history_pdf(source: Source, ref: str, user: CurrentUser = Depends(get_current_user)):
    if source == "ask":
        from app.api.routes import analysis_report
        return analysis_report(ref, user)
    if source == "board":
        from app.investment.routes import memo_pdf
        return memo_pdf(ref, user)
    from fastapi.responses import FileResponse
    from app.services import history_pdf as pdf, page_history
    item = page_history.get(user.sub, ref)
    if not item or item.get("kind") != source:
        raise HTTPException(404, "This item was not found.")
    path = pdf.render(item)
    return FileResponse(path, media_type="application/pdf", filename=f"FinDoc_{source}_{ref[-8:]}.pdf",
                        background=BackgroundTask(path.unlink, missing_ok=True))
