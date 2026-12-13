"""Admin console v1 (MASTER RUN 4, 1.7): the SLO scorecard and its PDF. Admin role only (checked here, not only in the UI).

The scorecard reads only backend/app/data/slo_report.json, written by scripts/evaluation/slo_report.py: every screen
that shows an SLO number (scorecard, overview, evaluation) uses this one source.
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.services.auth_service import CurrentUser, require_role

router = APIRouter(prefix="/api/admin", tags=["Admin"])
SLO_JSON = Path(__file__).resolve().parents[1] / "data" / "slo_report.json"


def load_slo(preview: dict | None = None) -> dict:
    """Stored measurements re-scored against evaluation/slo_config.yaml (v1.1 M-03): a target change flips status."""
    try:
        report = json.loads(SLO_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {"version": 1, "runs": []}
    from app.services import slo_config
    return slo_config.evaluate(report, preview=preview)


@router.get("/slo")
def slo_scorecard(user: CurrentUser = Depends(require_role("Admin"))):
    from app.services.provider_health import metrics
    return {**load_slo(), "provider_status":metrics()}


@router.get("/checkpoints")
def checkpoint_health(user: CurrentUser = Depends(require_role("Admin"))):
    """v1.1 M-10 'Admin checkpoints': conversation-memory checkpoint health and SLO run history.
    Aggregates only (pseudonymous users, counts, bytes, times, failures); never chat content or memory values."""
    from app.chat import checkpoint
    from app.db.session import SessionLocal
    from sqlalchemy import text
    process = checkpoint.stats()
    per_user, installed = [], False
    if process.get("available"):
        with SessionLocal() as db:
            try:
                with db.begin_nested():
                    rows = db.execute(text("SELECT * FROM findoc_admin_checkpoints()")).mappings().all()
                installed = True
                per_user = [{"user": r["user_key"], "conversations": r["conversations"], "checkpoints": r["checkpoints"],
                             "bytes": r["total_bytes"], "max_step": r["max_step"],
                             "last_checkpoint_at": r["last_checkpoint_at"].isoformat() if r["last_checkpoint_at"] else None}
                            for r in rows]
            except Exception:
                per_user = []
    runs = (load_slo().get("runs") or [])
    return {"checkpoint_table": checkpoint.TABLE, "table_installed": bool(process.get("available")),
            "admin_function_installed": installed,
            "process": {k: process.get(k) for k in ("writes", "failures", "last_error", "last_write_at", "last_bytes",
                                                     "buffer_turns", "summary_chars", "keep_checkpoints")},
            "per_user": per_user,
            "totals": {"users": len(per_user), "conversations": sum(u["conversations"] for u in per_user),
                       "checkpoints": sum(u["checkpoints"] for u in per_user), "bytes": sum(u["bytes"] for u in per_user)},
            "slo_runs": [{k: r.get(k) for k in ("id", "label", "met", "measured", "total", "config_version")} for r in runs],
            "note": ("Memory checkpoints are off until the owner runs docs/sql/v11_chat_checkpoints.sql; chat memory "
                     "is rebuilt from stored messages meanwhile." if not process.get("available") else
                     "Aggregates only; no conversation text or memory values are shown.")}


@router.post("/slo/preview")
def slo_preview(targets: dict[str, float], user: CurrentUser = Depends(require_role("Admin"))):
    """What-if: the scorecard with different targets (nothing is saved). The permanent change is one edit in
    evaluation/slo_config.yaml (reviewed in git). Each preview is written to the audit log (keys and targets only)."""
    import logging
    from hashlib import sha256
    clean = {str(k)[:60]: float(v) for k, v in list((targets or {}).items())[:30]}
    logging.getLogger("findoc.audit").info("slo_target_preview admin=%s targets=%s",
                                           sha256((user.sub or "").encode()).hexdigest()[:8], json.dumps(clean, sort_keys=True))
    data = load_slo(preview=clean)
    latest = (data.get("runs") or [{}])[0]
    return {"config": data.get("config"), "preview": clean,
            "run": {k: latest.get(k) for k in ("id", "label", "met", "measured", "total", "config_version")},
            "slos": [{k: r.get(k) for k in ("key", "label", "operator", "target", "actual", "status")} for r in latest.get("slos") or []]}


@router.get('/provider-health')
def provider_health(user: CurrentUser = Depends(require_role('Admin'))):
    from app.services.provider_health import metrics
    return metrics()


@router.get('/provider-connectivity')
def provider_connectivity(user: CurrentUser = Depends(require_role('Admin'))):
    from app.services.provider_connectivity import check
    return check()


def _fmt(row: dict, value) -> str:
    if value is None:
        return "not measured"
    if row["kind"] == "ratio":
        return f"{value * 100:.1f}%"
    if row["kind"] == "seconds":
        return f"{value:.1f} s"
    return str(value)


def _target(row: dict) -> str:
    t = row["target"]
    shown = f"{t * 100:g}%" if row["kind"] == "ratio" else f"{t:g} s" if row["kind"] == "seconds" else str(t)
    return f"{row['operator'].replace('>=', '≥').replace('<=', '≤').replace('==', '')} {shown}".strip()


@router.get("/slo.pdf")
def slo_pdf(user: CurrentUser = Depends(require_role("Admin"))):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from app.services.pdf_brand import HEADER_SPACE, header
    data = load_slo()
    styles = getSampleStyleSheet()
    story = [Paragraph("FinDoc SLO scorecard", styles["Title"])]
    runs = data.get("runs") or []
    if not runs:
        story.append(Paragraph("No SLO run has been recorded yet. Run scripts/evaluation/slo_report.py.", styles["BodyText"]))
    else:
        latest = runs[0]
        story += [Paragraph(escape(f"{latest['label']} · {latest['met']}/{latest['total']} targets met"), styles["Heading2"]), Spacer(1, 6)]
        mark = {"met": "Met", "close": "Close", "missed": "Missed", "not_measured": "—"}
        head = ["#", "Objective", "Target", "Now", "Status", *[r["generated_at"][:10] for r in runs[1:]], "Evidence"]
        rows = [head]
        for row in latest["slos"]:
            past = [next((x for x in r["slos"] if x["key"] == row["key"]), {}).get("status", "not_measured") for r in runs[1:]]
            rows.append([row["number"], row["label"], _target(row), _fmt(row, row["actual"]), mark[row["status"]], *[mark[p] for p in past], row["evidence"]])
        t = Table(rows, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17345b")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                 ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#9aa8b5")), ("FONTSIZE", (0, 0), (-1, -1), 7.5)]
        for i, row in enumerate(rows[1:], 1):
            for j, cell in enumerate(row):
                if cell in ("Met", "Close", "Missed"):
                    style.append(("BACKGROUND", (j, i), (j, i), colors.HexColor({"Met": "#DCFCE7", "Close": "#FEF3C7", "Missed": "#FEE2E2"}[cell])))
        t.setStyle(TableStyle(style))
        story += [t, Spacer(1, 10), Paragraph("What is missing and the planned fix", styles["Heading3"])]
        for row in latest["slos"]:
            if row["status"] in ("missed", "close"):
                story.append(Paragraph(escape(f"{row['label']}: now {_fmt(row, row['actual'])}, target {_target(row)}. {row['fix']}"), styles["BodyText"]))
    tmp = NamedTemporaryFile(delete=False, suffix=".pdf")
    tmp.close()
    SimpleDocTemplate(tmp.name, pagesize=landscape(A4), rightMargin=28, leftMargin=28, topMargin=HEADER_SPACE, bottomMargin=28).build(
        story, onFirstPage=header("SLO scorecard"), onLaterPages=header("SLO scorecard"))
    path = Path(tmp.name)
    return FileResponse(path, media_type="application/pdf", filename="FinDoc_SLO_scorecard.pdf", background=BackgroundTask(path.unlink, missing_ok=True))
