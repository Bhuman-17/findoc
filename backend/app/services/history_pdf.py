"""PDF of a saved Portfolio check-up or company comparison (history panel ⋯ → Download PDF).

Renders only what the stored result holds: its title and date, then each result section's text and small tables, in
the order the page shows them. No number is computed or added here.
"""
from __future__ import annotations

from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

ORDER = ("summary", "scorecard", "what_changed", "policy", "going_well", "to_consider", "strengths_risks", "mix",
         "performance", "cards", "news", "critic")
LABELS = {"summary": "Summary", "scorecard": "Scorecard", "what_changed": "What changed", "policy": "Policy check",
          "going_well": "What is going well", "to_consider": "What to consider", "strengths_risks": "Strengths and risks",
          "mix": "Mix", "performance": "Performance", "cards": "Key numbers", "news": "News", "critic": "Checks"}
_TEXT_KEYS = ("headline", "verdict", "text", "summary", "takeaway", "note", "line")


def _cell(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:,.2f}"
    if isinstance(v, (dict, list)):
        return ""
    return str(v if v is not None else "")


def _flowables(name: str, value: Any, styles) -> list:
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    out: list = []
    texts: list[str] = []
    rows: list[dict] = []
    if isinstance(value, str):
        texts.append(value)
    elif isinstance(value, dict):
        texts += [str(value[k]) for k in _TEXT_KEYS if isinstance(value.get(k), str) and value[k].strip()]
        for v in value.values():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                rows = v
                break
    elif isinstance(value, list):
        if all(isinstance(x, str) for x in value):
            texts += value
        elif all(isinstance(x, dict) for x in value):
            rows = value
    if not texts and not rows:
        return out
    out.append(Paragraph(escape(LABELS.get(name, name.replace("_", " ").capitalize())), styles["Heading3"]))
    for t in texts[:12]:
        out.append(Paragraph(escape(t), styles["BodyText"]))
    if rows:
        keys = [k for k in rows[0].keys() if not isinstance(rows[0][k], (dict, list))][:6]
        if keys:
            data = [[k.replace("_", " ").capitalize() for k in keys]] + [[_cell(r.get(k)) for k in keys] for r in rows[:15]]
            t = Table(data, repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17345b")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                   ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#9aa8b5")), ("FONTSIZE", (0, 0), (-1, -1), 7)]))
            out.append(t)
    out.append(Spacer(1, 8))
    return out


def render(item: dict) -> Path:
    """item = page_history.get(...) for the caller. Returns a temporary PDF path (caller deletes it)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    from app.services.pdf_brand import HEADER_SPACE, header
    styles = getSampleStyleSheet()
    kind = "Portfolio check-up" if item.get("kind") == "portfolio" else "Company comparison"
    story = [Paragraph(escape(item.get("title") or kind), styles["Title"]),
             Paragraph(escape(f"{kind} · saved {str(item.get('created_at') or '')[:10]}"), styles["Italic"]), Spacer(1, 10)]
    sections = (item.get("result") or {}).get("sections") or {}
    for name in [*ORDER, *[k for k in sections if k not in ORDER]]:
        if name in sections:
            story += _flowables(name, sections[name], styles)
    story.append(Paragraph("Research view, not a buy or sell order.", styles["Italic"]))
    tmp = NamedTemporaryFile(delete=False, suffix=".pdf")
    tmp.close()
    SimpleDocTemplate(tmp.name, pagesize=A4, rightMargin=32, leftMargin=32, topMargin=HEADER_SPACE, bottomMargin=32).build(
        story, onFirstPage=header(kind), onLaterPages=header(kind))
    return Path(tmp.name)
