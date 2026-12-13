from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any

# Office/PDF libraries load only when an export is requested (memory on the 512 MB plan).

from app.services.research_service import research_service


class ResearchExportService:
    """Export evidence-backed FinDoc research briefs without changing source facts."""

    def _safe_name(self, value: str) -> str:
        return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("_")[:100] or "FinDoc"

    def _brief(self, document_id: str, brief_type: str) -> dict[str, Any]:
        return research_service.executive_brief(document_id, brief_type.upper())

    def export(self, document_id: str, brief_type: str, fmt: str) -> Path:
        fmt = fmt.lower().lstrip(".")
        if fmt not in {'pdf','docx','xlsx','pptx'}:
            raise ValueError('Supported formats: pdf, docx, xlsx, pptx')
        payload = self._brief(document_id, brief_type)
        company = self._safe_name(str(payload.get("company") or "FinDoc"))
        brief_type = self._safe_name(str(payload.get("brief_type") or brief_type).upper())
        # Per-request directory prevents equal company/format filenames from
        # overwriting another user's report during concurrent downloads.
        root = Path(tempfile.mkdtemp(prefix='findoc-export-'))
        path = root / f"{company}_{brief_type}_Brief.{fmt}"
        if fmt == "pdf":
            self._pdf(path, payload)
        elif fmt == "docx":
            self._docx(path, payload)
        elif fmt == "xlsx":
            self._xlsx(path, payload)
        elif fmt == "pptx":
            self._pptx(path, payload)
        else:
            raise ValueError("Supported formats: pdf, docx, xlsx, pptx")
        return path

    def _sections(self, payload: dict[str, Any]) -> list[tuple[str, str]]:
        brief = str(payload.get("brief") or "")
        modules = payload.get("source_modules") or {}
        rows = [("Executive Brief", brief)]
        rows.append(("Evidence / Source Modules", json.dumps(modules, indent=2, default=str)))
        return rows

    def _pdf(self, path: Path, payload: dict[str, Any]) -> None:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
        from app.services.pdf_brand import HEADER_SPACE, header
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(name="FinDocSmall", parent=styles["BodyText"], fontSize=8.5, leading=11))
        doc = SimpleDocTemplate(str(path), pagesize=A4, rightMargin=15*mm, leftMargin=15*mm, topMargin=HEADER_SPACE, bottomMargin=15*mm)
        story = [Paragraph(f"{payload.get('company','FinDoc')} — {payload.get('brief_type','Research')} Brief", styles["Title"]), Spacer(1, 8)]
        for title, text in self._sections(payload):
            story += [Paragraph(title, styles["Heading2"]), Paragraph(str(text).replace("\n","<br/>"), styles["FinDocSmall"]), Spacer(1, 10)]
        story += [PageBreak(), Paragraph("FinDoc Evidence Notice", styles["Heading2"]), Paragraph("Reported, derived, modelled and external values are kept distinct by FinDoc. This research brief is not an investment recommendation.", styles["BodyText"])]
        doc.build(story, onFirstPage=header('Research brief'), onLaterPages=header('Research brief'))

    def _docx(self, path: Path, payload: dict[str, Any]) -> None:
        from docx import Document as WordDocument
        doc = WordDocument()
        doc.add_heading(f"{payload.get('company','FinDoc')} — {payload.get('brief_type','Research')} Brief", 0)
        for title, text in self._sections(payload):
            doc.add_heading(title, level=1)
            doc.add_paragraph(str(text))
        doc.add_heading("FinDoc Evidence Notice", level=1)
        doc.add_paragraph("Reported, derived, modelled and external values are kept distinct. This research brief is not an investment recommendation.")
        doc.save(str(path))

    def _xlsx(self, path: Path, payload: dict[str, Any]) -> None:
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Executive Brief"
        ws.append(["Company", payload.get("company")])
        ws.append(["Brief Type", payload.get("brief_type")])
        ws.append([])
        ws.append(["Brief"])
        ws.append([payload.get("brief") or ""])
        ws.column_dimensions["A"].width = 110
        modules = payload.get("source_modules") or {}
        for name, value in modules.items():
            sh = wb.create_sheet(str(name)[:31])
            sh.append(["FinDoc source module payload"])
            if isinstance(value, dict):
                for k, v in value.items():
                    sh.append([k, json.dumps(v, default=str) if isinstance(v, (dict, list)) else v])
            else:
                sh.append([json.dumps(value, default=str)])
            sh.column_dimensions["A"].width = 35
            sh.column_dimensions["B"].width = 90
        wb.save(str(path))

    def _pptx(self, path: Path, payload: dict[str, Any]) -> None:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        prs = Presentation()
        title = prs.slides.add_slide(prs.slide_layouts[0])
        title.shapes.title.text = f"{payload.get('company','FinDoc')} Financial Research"
        title.placeholders[1].text = f"{payload.get('brief_type','Research')} Brief · FinDoc Enterprise v5"
        brief = str(payload.get("brief") or "")
        # Keep slides readable: split into compact blocks while preserving generated wording.
        parts = [p.strip() for p in re.split(r"\n{2,}|(?=\n[A-Z][A-Za-z /&-]{2,30}:)", brief) if p.strip()] or [brief]
        for idx in range(0, len(parts), 3):
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            slide.shapes.title.text = "Financial Research Brief" if idx == 0 else "Research Brief (continued)"
            box = slide.placeholders[1].text_frame
            box.clear()
            for part in parts[idx:idx+3]:
                p = box.paragraphs[0] if not box.text else box.add_paragraph()
                p.text = part[:1500]
                p.font.size = Pt(16)
        notice = prs.slides.add_slide(prs.slide_layouts[1])
        notice.shapes.title.text = "Evidence & Method"
        notice.placeholders[1].text = "FinDoc separates Reported, Derived, Modelled and External values and retains source pages where available. This output is research support, not an investment recommendation."
        prs.save(str(path))


research_export_service = ResearchExportService()
