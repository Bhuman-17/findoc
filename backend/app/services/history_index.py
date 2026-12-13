"""One history list for every results page (MASTER RUN 4, v1 HistoryPanel).

Sources and where their rows live (all owner-scoped; forced row-level security on owner_sub/user_sub still applies):
  ask        findoc_conversations          (title = conversation title; rename is native)
  board      findoc_board_runs             (title = the question; rename/pin kept as metadata, see below)
  portfolio  findoc_fin_workspace_artifacts kind portfolio-checkup (rename/pin native)
  compare    findoc_fin_workspace_artifacts kind company-compare   (rename/pin native)

Conversations and Board runs have no pin column, so a pin or a custom Board title is stored as one small metadata row
per item in the existing findoc_fin_workspace_artifacts table (kind "history-meta"): no new table, no schema change.

Paging is newest first with pinned items on top; the cursor is an opaque offset into that order. Search matches the
title, the subtitle or the date as shown ("12 Nov", "2026-11-12").
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import defer

from app.db.models import Conversation, FinWorkspaceArtifact
from app.db.session import SessionLocal

SOURCES = ("ask", "board", "portfolio", "compare")
META_KIND = "history-meta"
PAGE_KINDS = {"portfolio": "portfolio-checkup", "compare": "company-compare"}
SCAN_LIMIT = 500                 # newest rows considered per source (pages beyond this are not listed)
_DEFAULT_COMPANY = "TechVision Corporation"
_BOARD_STATUS = {"completed": "memo ready", "limited": "memo ready (limited)", "needs_review": "needs review",
                 "running": "working", "queued": "waiting in line", "paused": "paused", "failed": "could not finish",
                 "cancelled": "cancelled", "correcting": "working"}


def _meta_uid(owner: str, source: str, ref: str) -> str:
    return f"M-{hashlib.sha256(owner.encode()).hexdigest()[:10]}-{source}-{ref}"[:80]


def _metas(db, owner: str, source: str) -> dict[str, dict]:
    rows = db.scalars(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.owner_sub == owner, FinWorkspaceArtifact.kind == META_KIND))
    out = {}
    for r in rows:
        p = r.payload_json or {}
        if p.get("source") == source and p.get("ref"):
            out[p["ref"]] = {"title": p.get("title"), "pinned": bool(r.pinned)}
    return out


def _set_meta(db, owner: str, source: str, ref: str, *, title: Optional[str] = None, pinned: Optional[bool] = None) -> None:
    uid = _meta_uid(owner, source, ref)
    row = db.scalar(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid == uid, FinWorkspaceArtifact.owner_sub == owner))
    if row is None:
        row = FinWorkspaceArtifact(artifact_uid=uid, owner_sub=owner, kind=META_KIND, title=f"{source}:{ref}"[:255],
                                   document_ids_json=[], payload_json={"source": source, "ref": ref}, pinned=False, schema_version=1)
        db.add(row)
    payload = dict(row.payload_json or {})
    if title is not None:
        payload["title"] = title
    row.payload_json = payload
    if pinned is not None:
        row.pinned = bool(pinned)


def _drop_meta(db, owner: str, source: str, ref: str) -> None:
    db.execute(delete(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid == _meta_uid(owner, source, ref),
                                                  FinWorkspaceArtifact.owner_sub == owner))


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


def _short(text: str, n: int = 90) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _items(db, owner: str, source: str, *, can_read_all: bool = False) -> list[dict[str, Any]]:
    if source == "ask":
        metas = _metas(db, owner, source)
        rows = db.scalars(select(Conversation).where(Conversation.user_sub == owner).order_by(Conversation.updated_at.desc()).limit(SCAN_LIMIT))
        return [{"id": r.conversation_uid, "title": r.title, "created_at": _iso(r.updated_at or r.created_at),
                 "subtitle": "" if (r.company_name or _DEFAULT_COMPANY) == _DEFAULT_COMPANY else r.company_name,
                 "pinned": metas.get(r.conversation_uid, {}).get("pinned", False)} for r in rows]
    if source == "board":
        from app.investment.models import BoardRun
        from app.investment.tools import authorize_documents
        metas = _metas(db, owner, source)
        rows = list(db.scalars(select(BoardRun).options(defer(BoardRun.state_json)).where(BoardRun.owner_sub == owner)
                               .order_by(BoardRun.created_at.desc()).limit(SCAN_LIMIT)))
        out = []
        for r in rows:
            docs = (r.request_json or {}).get("document_ids") or []
            try:
                if docs:
                    authorize_documents(db, owner, docs, can_read_all)
            except PermissionError:
                continue      # a run over a document the caller can no longer read is not listed (as /api/board/runs)
            m = metas.get(r.run_id, {})
            out.append({"id": r.run_id, "title": m.get("title") or _short((r.request_json or {}).get("objective") or "Investment Board run"),
                        "subtitle": _BOARD_STATUS.get(r.status, r.status), "status": r.status,
                        "created_at": _iso(r.created_at), "pinned": m.get("pinned", False)})
        return out
    kind = PAGE_KINDS[source]
    rows = db.scalars(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.owner_sub == owner, FinWorkspaceArtifact.kind == kind)
                      .order_by(FinWorkspaceArtifact.id.desc()).limit(SCAN_LIMIT))
    out = []
    for r in rows:
        p = r.payload_json or {}
        if source == "portfolio":
            score = p.get("score")
            sub = " · ".join(x for x in ((f"{round(score)}/100" if isinstance(score, (int, float)) else ""), "saved" if p.get("named") else "") if x)
        else:
            sub = "what changed" if p.get("mode") == "what-changed" else "who is stronger"
        out.append({"id": r.artifact_uid, "title": r.title, "subtitle": sub, "created_at": _iso(r.created_at), "pinned": bool(r.pinned),
                    **({"score": p.get("score"), "named": bool(p.get("named"))} if source == "portfolio" else {"mode": p.get("mode")})})
    return out


def _matches(item: dict, q: str) -> bool:
    q = q.strip().lower()
    if not q:
        return True
    hay = [item.get("title") or "", item.get("subtitle") or "", item.get("created_at") or ""]
    try:
        dt = datetime.fromisoformat(str(item.get("created_at")))
        hay += [dt.strftime("%d %b %Y"), f"{dt.day} {dt.strftime('%b')}", dt.strftime("%Y-%m-%d")]
    except (TypeError, ValueError):
        pass
    return any(q in str(h).lower() for h in hay)


def listing(owner: str, source: str, *, limit: int = 20, cursor: Optional[str] = None, q: str = "",
            can_read_all: bool = False) -> dict[str, Any]:
    if source not in SOURCES:
        raise ValueError("Unknown history source")
    limit = max(1, min(int(limit or 20), 100))
    try:
        offset = max(0, int(cursor or 0))
    except ValueError:
        offset = 0
    with SessionLocal() as db:
        items = [i for i in _items(db, owner, source, can_read_all=can_read_all) if _matches(i, q)]
    items.sort(key=lambda i: (not i["pinned"], -(datetime.fromisoformat(i["created_at"]).timestamp() if i.get("created_at") else 0)))
    page = items[offset: offset + limit]
    nxt = offset + len(page)
    return {"source": source, "items": page, "total": len(items), "remaining": max(0, len(items) - nxt),
            "next_cursor": str(nxt) if nxt < len(items) else None}


def update(owner: str, source: str, ref: str, *, title: Optional[str] = None, pinned: Optional[bool] = None) -> bool:
    """Rename and/or pin one of the caller's own items. False when it is not theirs (or does not exist)."""
    title = title.strip()[:160] if isinstance(title, str) else None
    if title == "":
        raise ValueError("Enter a name.")
    with SessionLocal() as db:
        if source == "ask":
            conv = db.scalar(select(Conversation).where(Conversation.conversation_uid == ref, Conversation.user_sub == owner))
            if conv is None:
                return False
            if title:
                conv.title = title
            if pinned is not None:
                _set_meta(db, owner, source, ref, pinned=pinned)
        elif source == "board":
            from app.investment.models import BoardRun
            if db.scalar(select(BoardRun.run_id).where(BoardRun.run_id == ref, BoardRun.owner_sub == owner)) is None:
                return False
            _set_meta(db, owner, source, ref, title=title, pinned=pinned)
        else:
            row = db.scalar(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid == ref, FinWorkspaceArtifact.owner_sub == owner,
                                                               FinWorkspaceArtifact.kind == PAGE_KINDS[source]))
            if row is None:
                return False
            if title:
                row.title = title
                if source == "portfolio":         # a named check-up is a saved portfolio (as page_history.rename)
                    payload = dict(row.payload_json or {})
                    payload["named"] = True
                    payload["inputs"] = {**(payload.get("inputs") or {}), "name": title}
                    row.payload_json = payload
            if pinned is not None:
                row.pinned = bool(pinned)
        db.commit()
        return True


def remove(owner: str, source: str, ref: str) -> bool:
    """Delete one of the caller's own items (and its metadata row). Running Board runs are refused (ValueError)."""
    if source == "ask":
        from app.services.conversation_service import conversation_service
        ok = conversation_service.delete(owner, ref)
    elif source == "board":
        from app.investment.models import BoardRun
        from app.investment.routes import _delete_rows
        with SessionLocal() as db:
            row = db.scalar(select(BoardRun).where(BoardRun.run_id == ref, BoardRun.owner_sub == owner).with_for_update())
            if row is None:
                return False
            if row.lease or row.status in ("queued", "running", "correcting"):
                raise ValueError("This Board run is still working; stop it first.")
            _delete_rows(db, [row], owner)
            db.commit()
        ok = True
    else:
        from app.services import page_history
        ok = page_history.remove(owner, ref)
    if ok:
        with SessionLocal() as db:
            _drop_meta(db, owner, source, ref)
            db.commit()
    return ok
