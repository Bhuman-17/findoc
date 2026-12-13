"""History for Portfolio check-up and Compare companies (MASTER RUN 3, task 2).

Every finished check-up and comparison is kept for its owner so it opens again instantly, newest first, like the
Board's run history. Stored in the existing owner-scoped table findoc_fin_workspace_artifacts (forced row-level
security on owner_sub; no new table, no schema change) under two internal kinds that Fin's widget list hides.

  portfolio-checkup  title = portfolio name (or an automatic one), payload = {inputs, result, score, named}
  company-compare    title = "A vs B",                              payload = {inputs, result, mode}
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import delete, select

from app.db.models import FinWorkspaceArtifact
from app.db.session import SessionLocal

KINDS = {"portfolio": "portfolio-checkup", "compare": "company-compare"}
MAX_PER_KIND = 60          # oldest beyond this are dropped for that owner


def _value(p: dict) -> Optional[float]:
    """Total rupee value of a stored check-up (sum of its valued holdings); None for weight-only portfolios."""
    holdings = (((p.get("result") or {}).get("sections") or {}).get("summary") or {}).get("holdings") or []
    amounts = [h.get("amount") for h in holdings if isinstance(h.get("amount"), (int, float))]
    return round(sum(amounts), 2) if amounts and len(amounts) == len(holdings) else None


def _meta(row: FinWorkspaceArtifact) -> dict[str, Any]:
    p = row.payload_json or {}
    inputs = p.get("inputs") or {}
    return {"id": row.artifact_uid, "kind": "portfolio" if row.kind == KINDS["portfolio"] else "compare", "title": row.title,
            "named": bool(p.get("named")), "score": p.get("score"), "mode": p.get("mode"),
            "risk": inputs.get("risk"), "holdings": len(inputs.get("holdings") or []),
            **({"value": _value(p)} if row.kind == KINDS["portfolio"] else {}),
            "created_at": row.created_at.isoformat() if row.created_at else None}


def save(owner: str, page: str, title: str, inputs: dict, result: dict, *, score: Optional[float] = None,
         named: bool = False, mode: Optional[str] = None) -> str:
    kind = KINDS[page]
    uid = f"H-{uuid.uuid4().hex[:16]}"
    with SessionLocal() as db:
        db.add(FinWorkspaceArtifact(artifact_uid=uid, owner_sub=owner, kind=kind, title=(title or "Untitled")[:255],
                                    document_ids_json=[d for d in (inputs.get("document_ids") or []) if d],
                                    payload_json={"inputs": inputs, "result": result, "score": score, "named": named, "mode": mode},
                                    pinned=False, schema_version=1))
        db.commit()
        rows = list(db.scalars(select(FinWorkspaceArtifact.id).where(FinWorkspaceArtifact.owner_sub == owner, FinWorkspaceArtifact.kind == kind)
                               .order_by(FinWorkspaceArtifact.id.desc()).offset(MAX_PER_KIND)).all())
        if rows:
            db.execute(delete(FinWorkspaceArtifact).where(FinWorkspaceArtifact.id.in_(rows), FinWorkspaceArtifact.owner_sub == owner))
            db.commit()
    return uid


def listing(owner: str, page: str) -> list[dict]:
    with SessionLocal() as db:
        rows = list(db.scalars(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.owner_sub == owner,
                                                                  FinWorkspaceArtifact.kind == KINDS[page])
                               .order_by(FinWorkspaceArtifact.id.desc()).limit(MAX_PER_KIND)).all())
        return [_meta(r) for r in rows]


def portfolios(owner: str) -> list[dict]:
    """"My portfolios": named check-ups grouped by name, with the latest score and date."""
    groups: dict[str, dict] = {}
    for item in listing(owner, "portfolio"):
        if not item["named"]:
            continue
        g = groups.setdefault(item["title"], {"name": item["title"], "last_score": item["score"], "last_at": item["created_at"],
                                              "last_id": item["id"], "checkups": 0, "risk": item["risk"], "value": item.get("value")})
        g["checkups"] += 1
    return list(groups.values())


def get(owner: str, uid: str) -> Optional[dict]:
    with SessionLocal() as db:
        row = db.scalar(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid == uid, FinWorkspaceArtifact.owner_sub == owner,
                                                           FinWorkspaceArtifact.kind.in_(tuple(KINDS.values()))))
        if not row:
            return None
        return {**_meta(row), "inputs": (row.payload_json or {}).get("inputs") or {}, "result": (row.payload_json or {}).get("result") or {}}


def rename(owner: str, uid: str, name: str) -> Optional[dict]:
    """Save portfolio: give a check-up a name so it appears under My portfolios."""
    with SessionLocal() as db:
        row = db.scalar(select(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid == uid, FinWorkspaceArtifact.owner_sub == owner,
                                                           FinWorkspaceArtifact.kind == KINDS["portfolio"]))
        if not row:
            return None
        row.title = name.strip()[:255] or row.title
        payload = dict(row.payload_json or {})
        payload["named"] = True
        payload["inputs"] = {**(payload.get("inputs") or {}), "name": row.title}
        row.payload_json = payload
        db.commit()
        return _meta(row)


def remove(owner: str, uid: str) -> bool:
    with SessionLocal() as db:
        n = db.execute(delete(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid == uid, FinWorkspaceArtifact.owner_sub == owner,
                                                          FinWorkspaceArtifact.kind.in_(tuple(KINDS.values())))).rowcount
        db.commit()
        return bool(n)


def remove_portfolio(owner: str, name: str) -> int:
    """Delete a saved portfolio: every named check-up with that name."""
    ids = [i["id"] for i in listing(owner, "portfolio") if i["named"] and i["title"] == name]
    with SessionLocal() as db:
        n = db.execute(delete(FinWorkspaceArtifact).where(FinWorkspaceArtifact.artifact_uid.in_(ids), FinWorkspaceArtifact.owner_sub == owner)).rowcount if ids else 0
        db.commit()
        return n


def auto_title(page: str, inputs: dict, sections: dict) -> str:
    if page == "compare":
        names = (sections.get("inputs") or {})
        a, b = (names.get("a") or {}).get("name") or (inputs.get("a") or {}).get("name"), (names.get("b") or {}).get("name") or (inputs.get("b") or {}).get("name")
        return f"{a or 'Company A'} vs {b or 'Company B'}"
    if inputs.get("name"):
        return inputs["name"]
    holdings = [h.get("label") or h.get("name") for h in ((sections.get("summary") or {}).get("holdings") or inputs.get("holdings") or [])]
    holdings = [h for h in holdings if h]
    lead = ", ".join(holdings[:2]) + (f" +{len(holdings) - 2} more" if len(holdings) > 2 else "")
    return f"{len(holdings)} holdings: {lead}" if holdings else "Portfolio check-up"
