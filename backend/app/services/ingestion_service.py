from __future__ import annotations
from app.services.provider_health import handle_errors

import hashlib
import json
import logging
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import and_, delete, or_, select

from app.core.settings import PROJECT_ROOT, settings
from app.db.models import DocumentChunk, DocumentMetric, DocumentQuality, DocumentRecord, DocumentRisk, DocumentSegment
from app.db.session import SessionLocal


class _LazyPandas:
    """pandas on first use (startup memory on the 512 MB plan)."""
    def __getattr__(self, name):
        import pandas
        return getattr(pandas, name)


pd = _LazyPandas()

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int, str], None]


def _emit(callback: ProgressCallback | None, stage: str, progress: int, message: str) -> None:
    if callback is None:
        return
    try:
        callback(stage, progress, message)
    except Exception as exc:
        logger.debug("Ingestion progress callback failed: %s", type(exc).__name__)



def _uid(text: str) -> str:
    # A stable content identifier (document/chunk IDs), not a security control; changing the algorithm
    # would re-key every stored document, so it is declared non-security (bandit B324).
    return hashlib.sha1(text.encode("utf-8", errors="ignore"), usedforsecurity=False).hexdigest()[:20]


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


_LEGAL_NAME = re.compile(r"\b((?:[A-Z][A-Za-z&'.\-]*\s+){1,5}?)(Limited|LIMITED|Ltd\.?|LTD\.?|Corporation|CORPORATION|Incorporated|Inc\.|plc|PLC)(?![A-Za-z])")
_NAME_LEAD = {'the', 'for', 'of', 'and', 'by', 'name', 'company', 'registered', 'office', 'said', 'commenting', 'about',
              'director', 'chairman', 'managing', 'executive', 'results', 'unaudited', 'consolidated', 'standalone', 'external-generic'}
_SUFFIX = {'ltd': 'Limited', 'limited': 'Limited', 'corporation': 'Corporation', 'incorporated': 'Inc.', 'inc': 'Inc.', 'plc': 'plc'}


def legal_company_name(filename: str, text: str) -> str | None:
    """The issuer's legal name as written in the document (e.g. "Reliance Industries Limited"), or None.

    Counts "<Name> Limited/Ltd/plc/Inc/Corporation" mentions (Ltd == Limited). The filename breaks ties
    (initials such as RIL/TCPL or a shared word), then the earliest mention. Without a filename match a
    name must recur at least twice, so a single passing mention of a partner company is never chosen.
    """
    seen: dict[tuple[str, ...], list[int]] = {}
    for m in _LEGAL_NAME.finditer(text or ''):
        words = m.group(1).split()
        while words and words[0].lower() in _NAME_LEAD:
            words.pop(0)
        if not words:
            continue
        key = tuple(w.strip('.,') for w in words) + (_SUFFIX[m.group(2).lower().rstrip('.')],)
        seen.setdefault(tuple(k.lower() for k in key), [m.start(), 0, key])[1] += 1
    if not seen:
        return None
    file_tokens = {t for t in re.findall(r'[a-z0-9]+', Path(filename).stem.lower()) if len(t) >= 2}

    def file_match(key):
        words = [w for w in key[:-1] if w not in {'&', 'and'}]
        initials = ''.join(w[0] for w in words) + key[-1][0]
        return initials in file_tokens or ''.join(w[0] for w in words) in file_tokens or any(w in file_tokens for w in words if len(w) >= 4)

    ranked = sorted(seen.items(), key=lambda kv: (-(kv[1][1] + (3 if file_match(kv[0]) else 0)), kv[1][0]))
    lowered, (first, count, original) = ranked[0]
    if count < 2 and not file_match(lowered):
        return None
    words = [w if not w.isupper() or len(w) <= 3 else w.title() for w in original[:-1]]
    return ' '.join(words + [original[-1]])[:255]


def infer_metadata(filename: str, text: str = "") -> dict[str, Any]:
    """Infer lightweight metadata without making ingestion depend on an LLM call."""
    combined = f"{filename} {text[:1800]}"
    year_match = re.search(r"(?<!\d)(20\d{2})(?!\d)", combined)
    year = int(year_match.group(1)) if year_match else None
    if "techvision" in combined.lower():
        company = "TechVision Corporation"
    else:
        # Prefer the legal name printed in the document; otherwise keep uploads independently searchable by filename.
        company = legal_company_name(filename, text) or Path(filename).stem.replace("_", " ").replace("-", " ").strip()[:255] or "Uploaded Document"
    return {"company_name": company, "fiscal_year": year}


def _split_text(text: str, target_chars: int = 900) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", " ".join((text or "").split()))
    chunks, buf, size = [], [], 0
    for sentence in sentences:
        if buf and size + len(sentence) > target_chars:
            chunks.append(" ".join(buf))
            buf, size = [], 0
        buf.append(sentence)
        size += len(sentence) + 1
    if buf:
        chunks.append(" ".join(buf))
    return [c for c in chunks if c.strip()]


def _llama_semantic_split(text: str) -> list[str] | None:
    """Course S4: LlamaIndex SemanticSplitter using Azure embeddings."""
    try:
        from llama_index.core import Document
        from llama_index.core.node_parser import SemanticSplitterNodeParser
        from app.core.model_provider import llama_embeddings
        from app.services.embedding_cache import embedding_cache

        if not settings.model_configured or not text.strip():
            return None
        embed = llama_embeddings(embeddings_cache=embedding_cache())
        splitter = SemanticSplitterNodeParser(
            buffer_size=1,
            breakpoint_percentile_threshold=90,
            embed_model=embed,
        )
        nodes = splitter.get_nodes_from_documents([Document(text=text)])
        values = [n.get_content().strip() for n in nodes if n.get_content().strip()]
        return values or None
    except Exception as exc:
        logger.warning("SemanticSplitter unavailable; using deterministic splitter: %s", type(exc).__name__)
        return None



def _is_markdown_table_start(lines: list[str], index: int) -> bool:
    line = lines[index].strip()
    if "|" not in line:
        return False
    if index + 1 < len(lines):
        nxt = lines[index + 1].strip()
        if "|" in nxt and re.search(r"(?:^|\|)\s*:?-{3,}:?\s*(?:\||$)", nxt):
            return True
    # LlamaParse sometimes emits compact pipe-delimited tables without a separator.
    return index + 1 < len(lines) and lines[index + 1].count("|") >= 2 and line.count("|") >= 2


def _split_table_preserving_headers(table_text: str, max_chars: int = 6500) -> list[str]:
    """Split a very large Markdown table without dropping its header row(s)."""
    if len(table_text) <= max_chars:
        return [table_text.strip()]
    rows = [x for x in table_text.splitlines() if x.strip()]
    if len(rows) <= 3:
        return [table_text.strip()]
    header = rows[:2]
    body = rows[2:]
    out: list[str] = []
    buf = header.copy()
    size = sum(len(x) + 1 for x in buf)
    for row in body:
        if len(buf) > len(header) and size + len(row) + 1 > max_chars:
            out.append("\n".join(buf))
            buf = header.copy()
            size = sum(len(x) + 1 for x in buf)
        buf.append(row)
        size += len(row) + 1
    if len(buf) > len(header):
        out.append("\n".join(buf))
    return out


def _markdown_blocks(text: str) -> list[dict[str, str]]:
    """Turn LlamaParse Markdown into section-aware narrative/table/visual blocks.

    Financial tables must remain intact. Feeding the whole page to a semantic splitter
    can separate a column header from its values, which is one of the main reasons
    table questions fail on large reports.
    """
    lines = (text or "").splitlines()
    blocks: list[dict[str, str]] = []
    section = ""
    narrative: list[str] = []

    def flush_narrative() -> None:
        nonlocal narrative
        value = "\n".join(narrative).strip()
        if value:
            blocks.append({"content_type": "narrative", "section": section, "text": value})
        narrative = []

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        heading = re.match(r"^#{1,6}\s+(.+?)\s*$", stripped)
        if heading:
            flush_narrative()
            section = heading.group(1).strip()[:240]
            narrative.append(stripped)
            i += 1
            continue

        if _is_markdown_table_start(lines, i):
            flush_narrative()
            table_lines: list[str] = []
            # Continue while rows look table-like. A blank line terminates the table.
            while i < len(lines):
                row = lines[i]
                if not row.strip():
                    break
                if "|" not in row and table_lines:
                    break
                table_lines.append(row)
                i += 1
            table_text = "\n".join(table_lines).strip()
            for part in _split_table_preserving_headers(table_text):
                blocks.append({"content_type": "table", "section": section, "text": part})
            continue

        visual_hint = bool(re.search(r"(!\[|<figure|\b(chart|graph|figure|visual)\b)", stripped, flags=re.I))
        if visual_hint and stripped:
            flush_narrative()
            visual_lines = [line]
            i += 1
            while i < len(lines) and lines[i].strip() and not _is_markdown_table_start(lines, i):
                if re.match(r"^#{1,6}\s+", lines[i].strip()):
                    break
                visual_lines.append(lines[i])
                i += 1
            blocks.append({"content_type": "visual", "section": section, "text": "\n".join(visual_lines).strip()})
            continue

        # Preserve paragraph boundaries; they help deterministic sentence chunking.
        if not stripped and narrative:
            narrative.append("")
        else:
            narrative.append(line)
        i += 1

    flush_narrative()
    return blocks


def _split_narrative_block(text: str, target_chars: int = 1700) -> list[str]:
    clean = (text or "").strip()
    if not clean:
        return []
    # Semantic splitting is helpful for long narrative passages but is deliberately
    # never applied to tables. If Azure embeddings are unavailable, use the stable
    # sentence splitter.
    semantic = _llama_semantic_split(clean) if len(clean) > target_chars * 1.5 else None
    candidates = semantic or _split_text(clean, target_chars=target_chars)
    out: list[str] = []
    for candidate in candidates:
        if len(candidate) <= 5200:
            out.append(candidate.strip())
        else:
            # Hard cap pathological paragraphs while keeping overlap-free traceability.
            for start in range(0, len(candidate), 4800):
                out.append(candidate[start:start + 5200].strip())
    return [x for x in out if x]


def _page_leaf_chunks(page: dict[str, Any]) -> list[dict[str, Any]]:
    blocks = _markdown_blocks(page.get("text", ""))
    if not blocks:
        return []
    out: list[dict[str, Any]] = []
    table_index=0
    for block in blocks:
        if block['content_type']=='table':table_index+=1
        if block["content_type"] == "narrative":
            pieces = _split_narrative_block(block["text"])
        else:
            pieces = [block["text"]]
        for piece in pieces:
            section = block.get("section") or page.get("section") or ""
            # Adding the section label directly to the leaf improves BM25 and vector
            # retrieval for questions that name a financial-statement section.
            payload = piece
            if section and section.lower() not in piece[:200].lower():
                payload = f"Section: {section}\n{piece}"
            out.append({"text": payload, "content_type": block["content_type"], "section": section or None,
                        **({'table_id':f"p{page.get('page_number') or 0}-t{table_index}"} if block['content_type']=='table' else {})})
    return out


def _extract_with_llamaparse(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Course S5: mandatory LlamaParse v2 using the official ``llama-cloud`` SDK.

    FinDoc intentionally treats LlamaParse as the primary parser for PDFs.  Setup
    must fail if the supplied annual report cannot be parsed by LlamaParse; this
    prevents the UI from claiming that Sprint 5 is active while silently using a
    different parser.  Parsed markdown is persisted under ``storage/llamaparse``
    so the parse output can be demonstrated during the capstone viva.
    """
    if not settings.llama_cloud_api_key:
        raise RuntimeError(
            "LLAMA_CLOUD_API_KEY is required because FinDoc is configured to use "
            "LlamaParse for financial PDFs."
        )

    try:
        from llama_cloud import LlamaCloud

        client = LlamaCloud(
            api_key=settings.llama_cloud_api_key,
            timeout=600.0,
            max_retries=3,
        )
        uploaded = client.files.create(file=path, purpose="parse")
        result = client.parsing.parse(
            file_id=uploaded.id,
            tier="agentic",
            version="latest",
            expand=["markdown", "text", "metadata", "job_metadata"],
            agentic_options={
                "custom_prompt": (
                    "This is a financial report. Preserve all monetary values, percentages, "
                    "period labels, table headers, footnotes, accounting signs, and units exactly. "
                    "Reconstruct financial tables faithfully and describe material charts without "
                    "inventing values that are not visible in the source."
                )
            },
            output_options={
                "extract_printed_page_number": True,
                "markdown": {
                    "tables": {
                        "output_tables_as_markdown": True,
                        "merge_continued_tables": True,
                        "compact_markdown_tables": True,
                    }
                },
            },
            processing_options={
                "specialized_chart_parsing": "agentic",
            },
            verbose=True,
            timeout=600.0,
        )

        job = getattr(result, "job", None)
        status = getattr(job, "status", None)
        if status and status != "COMPLETED":
            raise RuntimeError(f"LlamaParse job did not complete successfully (status={status}).")

        pages: list[dict[str, Any]] = []
        markdown_obj = getattr(result, "markdown", None)
        markdown_pages = getattr(markdown_obj, "pages", None) or []
        for i, page in enumerate(markdown_pages, start=1):
            success = getattr(page, "success", True)
            if success is False:
                logger.warning(
                    "LlamaParse page %s failed: %s",
                    getattr(page, "page_number", i),
                    getattr(page, "error", "unknown page error"),
                )
                continue
            text = getattr(page, "markdown", None) or ""
            page_no = getattr(page, "page_number", None) or i
            if str(text).strip():
                pages.append({
                    "page_number": int(page_no),
                    "text": str(text),
                    "content_type": "llamaparse_markdown",
                    "section": "LlamaParse Agentic",
                })

        # If markdown is unexpectedly absent, the same completed LlamaParse job can
        # still provide its expanded text output.  This is still LlamaParse, not a
        # local-parser fallback.
        if not pages:
            text_obj = getattr(result, "text", None)
            for i, page in enumerate(getattr(text_obj, "pages", None) or [], start=1):
                text = getattr(page, "text", None) or ""
                page_no = getattr(page, "page_number", None) or i
                if str(text).strip():
                    pages.append({
                        "page_number": int(page_no),
                        "text": str(text),
                        "content_type": "llamaparse_text",
                        "section": "LlamaParse Agentic",
                    })

        if not pages:
            raise RuntimeError("LlamaParse completed but returned no readable markdown/text pages.")

        # Keep a human-readable copy of the LlamaParse output for audit/demo purposes.
        digest = _uid(f"{path.name}|{path.stat().st_size}")
        out_dir = PROJECT_ROOT / "storage" / "llamaparse" / f"{path.stem}-{digest}"
        out_dir.mkdir(parents=True, exist_ok=True)
        markdown_dump = "\n\n".join(
            f"<!-- page:{page['page_number']} -->\n{page['text']}" for page in pages
        )
        (out_dir / "parsed.md").write_text(markdown_dump, encoding="utf-8")
        job_payload = {
            "parser": "LlamaParse",
            "sdk": "llama-cloud",
            "tier": "agentic",
            "status": status or "COMPLETED",
            "job_id": getattr(job, "id", None),
            "project_id": getattr(job, "project_id", None),
            "source_file": path.name,
            "page_count": len(pages),
        }
        (out_dir / "job.json").write_text(
            json.dumps(job_payload, indent=2, default=str), encoding="utf-8"
        )
        logger.info(
            "LlamaParse agentic extracted %s pages from %s (job=%s)",
            len(pages),
            path.name,
            job_payload["job_id"],
        )
        return pages, len(pages)
    except Exception as exc:
        raise RuntimeError(
            "LlamaParse is required for PDF ingestion and failed. "
            f"Check LLAMA_CLOUD_API_KEY/account credits/network. Details: {exc}"
        ) from exc


def _extract_pdf(path: Path, reader=None) -> tuple[list[dict[str, Any]], int]:
    """Resilient PDF ingestion: LlamaParse first, then auditable page-level recovery (MASTER RUN 4, 2.1).

    Pages LlamaParse did not return are recovered from the PDF text layer; scanned pages (no usable text layer) are
    transcribed with vision OCR at upload (Tesseract as a second choice); chart images on text pages are read with the
    vision model into passages marked "read from image". Every path is recorded in a parse report, so a LlamaParse
    fallback is never silent. A fully unreadable document still fails with a reason.
    """
    from app.services import document_reading as dr
    reader = reader or dr.default_reader
    pages = []
    primary_error = None
    try:
        pages, _ = _extract_with_llamaparse(path)
    except Exception as exc:
        primary_error = str(exc)
        logger.warning("Primary PDF parsing failed, checking page-level recovery: %s", type(exc).__name__)
    profiles = {p["page"]: p for p in dr.page_profiles(path)}
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    with pymupdf.open(str(path)) as pdf:
        full_count = len(pdf)
        indexed = {int(page.get("page_number")): page for page in pages if page.get("page_number") is not None}
        unreadable: list[int] = []
        recovered: list[int] = []
        ocr: dict[int, str] = {}
        for idx in range(full_count):
            page_no = idx + 1
            if page_no in indexed and str(indexed[page_no].get("text") or "").strip():
                continue
            text = pdf[idx].get_text(sort=True).strip()
            scanned = profiles.get(page_no, {}).get("scanned") or not text
            if scanned and len(ocr) < dr.MAX_VISION_OCR_PAGES:
                ocr_text, method = dr.ocr_page(path, page_no, reader)
                if ocr_text:
                    indexed[page_no] = {"page_number": page_no, "text": ocr_text,
                                        "content_type": "vision_ocr_unverified" if method == "vision OCR" else "tesseract_ocr_unverified",
                                        "section": f"Scanned page read by {method}; check figures against the page"}
                    ocr[page_no] = method
                    continue
            if text:
                indexed[page_no] = {"page_number": page_no, "text": text,
                                    "content_type": "pymupdf_text_recovery", "section": "Local PDF text recovery"}
                recovered.append(page_no)
            else:
                unreadable.append(page_no)
    charts = dr.read_charts(path, list(profiles.values()), reader) if settings.read_chart_images else []
    if not indexed and not charts:
        raise RuntimeError(
            "No readable PDF pages. LlamaParse did not complete, the pages have no text layer and OCR could not read them."
        )
    ordered = [indexed[no] for no in sorted(indexed)] + charts
    report = dr.parse_report(page_count=full_count, pages=ordered, llamaparse_error=primary_error,
                             llamaparse_configured=bool(settings.llama_cloud_api_key), recovered=recovered, ocr=ocr,
                             unreadable=unreadable, charts=charts)
    note = []
    if report["fallback"]:
        note.append(f"Read without LlamaParse ({report['parser']}): {report['fallback_reason']}. Check tables and figures.")
    if recovered and not report["fallback"]:
        note.append(f"Local text-only recovery used for {len(recovered)} PDF page(s); images/tables on those pages need verification.")
    if ocr:
        note.append(f"OCR read {len(ocr)} scanned page(s) ({', '.join(report['ocr_method'])}); check those figures against the page.")
    if unreadable:
        note.append(f"{len(unreadable)} of {full_count} PDF page(s) could not be read.")
    if charts:
        note.append(f"Values were read from {len(charts)} chart image(s) (pages {', '.join(map(str, report['chart_pages']))}).")
    ordered[0]["parse_report"] = report
    if note:
        ordered[0]["ingestion_warnings"] = note
    return ordered, full_count


def _extract_spreadsheet(path: Path) -> tuple[list[dict[str, Any]], int]:
    from app.services.source_locations import markdown_table
    pages: list[dict[str, Any]] = []
    if path.suffix.lower() == ".csv":
        sheets = {"CSV": pd.read_csv(path,dtype=str,keep_default_na=False)}
    else:
        sheets = pd.read_excel(path, sheet_name=None,keep_default_na=False)
    for sheet_index,(sheet_name, frame) in enumerate(sheets.items(),1):
        frame = frame.fillna("")
        headers=list(map(str,frame.columns))
        # Limit each node source to a practical size while preserving column headings.
        for start in range(0, len(frame), 80):
            block = frame.iloc[start:start + 80]
            first,last=start+2,start+len(block)+1 # Physical worksheet rows: header is row 1.
            title=f'Sheet: {sheet_name}; rows {first}-{last}'
            cells=[list(row) for row in block.itertuples(index=False,name=None)]
            pages.append({
                "page_number": None,
                "text": title+'\n'+markdown_table(headers,cells),
                "content_type": "table",
                "section": sheet_name,
                "source_kind":"spreadsheet","sheet_name":str(sheet_name),"row_start":first,"row_end":last,
                "table_id":f's{sheet_index}-r{first}',"table_headers":headers,"table_cells":cells,
            })
        if frame.empty:
            pages.append({'page_number':None,'text':f'Sheet: {sheet_name}; no data rows.','section':sheet_name,
                          'content_type':'table','source_kind':'spreadsheet','sheet_name':str(sheet_name)})
    return pages, len(sheets)



def _extract_docx(path: Path) -> tuple[list[dict[str, Any]], int]:
    from docx import Document as WordDocument

    doc = WordDocument(path)
    parts: list[str] = []
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)
    for table_index, table in enumerate(doc.tables, start=1):
        rows = []
        for row in table.rows:
            values = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(values):
                rows.append(" | ".join(values))
        if rows:
            parts.append(f"Table {table_index}:\n" + "\n".join(rows))
    return [{"page_number": None, "text": "\n\n".join(parts), "content_type": "document"}], 1


def _extract_html(path: Path) -> tuple[list[dict[str, Any]], int]:
    from bs4 import BeautifulSoup

    html = path.read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for node in soup(["script", "style", "noscript"]):
        node.decompose()
    text = "\n".join(x.strip() for x in soup.stripped_strings if x.strip())
    return [{"page_number": None, "text": text, "content_type": "html"}], 1

def build_chunks(
    path: Path,
    original_filename: str | None = None,
    progress_callback: ProgressCallback | None = None,
    owner_sub: str | None = "demo-public",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    filename = original_filename or path.name
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        _emit(progress_callback, "llamaparse", 14, "LlamaParse Agentic is parsing pages, tables, charts and footnotes. This cloud step can take a few minutes.")
        pages, page_count = _extract_pdf(path)
        _emit(progress_callback, "extraction", 36, f"PDF extraction covered {len(pages)} of {page_count} pages; checking recovered text and table/figure quality.")
    elif suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        _emit(progress_callback, "llamaparse", 14, "Reading the financial image/table/chart.")
        try:pages, page_count = _extract_with_llamaparse(path)
        except Exception as exc:
            logger.info('Image OCR unavailable: %s',type(exc).__name__)
            pages,page_count=[],1
        image_ocr_used=bool(pages)
        visual_bundle=None
        # Exactly one vision generation attempt, reused for tables and structured facts.
        # There is no paid validator/caption/structured-extraction fallback.
        from app.services.source_locations import visual_markdown,visual_payload
        image_seed=visual_payload({})
        try:
            from app.services.llm_service import llm_service
            mime = {".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".webp":"image/webp"}.get(suffix, "image/png")
            image_bytes = path.read_bytes()
            visual_bundle = llm_service.analyze_financial_image(image_bytes, mime=mime)
            if visual_bundle:
                extracted=visual_bundle.get('extraction') or {}
                image_seed=visual_payload(extracted)
                visual_text = (
                    "## FinDoc structured visual extraction\n```json\n"
                    + json.dumps(visual_bundle.get("extraction") or {}, ensure_ascii=False, indent=2)
                    + "\n```\n\n## FinDoc visual validation\n```json\n"
                    + json.dumps(visual_bundle.get("validation") or {}, ensure_ascii=False, indent=2)
                    + "\n```\n\n"+visual_markdown(extracted)
                )
                if pages:
                    pages[0]["text"] = (pages[0].get("text") or "") + "\n\n" + visual_text
                    pages[0]["content_type"] = "image_multimodal_structured"
                    pages[0]["visual_validation"] = visual_bundle.get("validation") or {}
                else:
                    pages = [{"page_number":1,"text":visual_text,"content_type":"image_multimodal_structured","section":"FinDoc visual extraction","visual_validation":visual_bundle.get("validation") or {}}]
                    page_count = 1
        except Exception as exc:
            logger.info("Image cross-check unavailable; LlamaParse evidence retained: %s", type(exc).__name__)
        for page in pages:page['source_kind']='image'
        if pages:
            pages[0]['parse_report']={'parser':('Image OCR + one-pass vision' if visual_bundle else 'Image OCR (vision unavailable)') if image_ocr_used else 'One-pass vision',
                'llamaparse_used':image_ocr_used,'fallback':not image_ocr_used,'fallback_reason':None if image_ocr_used else 'Image OCR unavailable',
                'pages':1,'vision_generation_budget':1,'independent_pixel_validation':False,'vision_result_returned':bool(visual_bundle)}
            if not visual_bundle:pages[0]['ingestion_warnings']=['Vision extraction was unavailable; the original OCR text was retained.']
        _emit(progress_callback, "extraction", 36, "Image text and tables recovered; check uncertain values against the original image.")
    elif suffix in {".csv", ".xlsx", ".xls"}:
        _emit(progress_callback, "extraction", 22, "Reading spreadsheet sheets, headers and financial tables.")
        pages, page_count = _extract_spreadsheet(path)
        _emit(progress_callback, "extraction", 36, f"Spreadsheet extraction completed across {page_count} sheet(s).")
    elif suffix == ".docx":
        _emit(progress_callback, "extraction", 22, "Reading Word paragraphs and financial tables.")
        pages, page_count = _extract_docx(path)
        _emit(progress_callback, "extraction", 36, "Word document extraction completed.")
    elif suffix in {".html", ".htm"}:
        _emit(progress_callback, "extraction", 22, "Reading HTML financial disclosures and tables.")
        pages, page_count = _extract_html(path)
        _emit(progress_callback, "extraction", 36, "HTML extraction completed.")
    else:
        _emit(progress_callback, "extraction", 22, "Reading text financial content.")
        text = path.read_text(encoding="utf-8", errors="ignore")
        pages, page_count = [{"page_number": None, "text": text, "content_type": "text"}], 1
        _emit(progress_callback, "extraction", 36, "Text extraction completed.")

    # Text read with the wrong encoding is repaired once, here, for every parser (MASTER RUN 4, 2.1).
    from app.services.document_reading import fix_mojibake
    for page in pages:
        if isinstance(page.get("text"), str):
            page["text"] = fix_mojibake(page["text"])
    all_text = " ".join(p.get("text", "") for p in pages)
    meta = infer_metadata(filename, all_text)
    extraction_warnings = [str(w) for page in pages for w in page.get("ingestion_warnings", []) if w]
    parse_info = next((page["parse_report"] for page in pages if page.get("parse_report")), None) or {
        "parser": {".pdf": "PDF", ".png": "LlamaParse + vision", ".jpg": "LlamaParse + vision", ".jpeg": "LlamaParse + vision",
                   ".webp": "LlamaParse + vision", ".csv": "Spreadsheet reader", ".xlsx": "Spreadsheet reader", ".xls": "Spreadsheet reader",
                   ".docx": "Word reader", ".html": "HTML reader", ".htm": "HTML reader"}.get(suffix, "Text reader"),
        "llamaparse_used": suffix in {".png", ".jpg", ".jpeg", ".webp"}, "fallback": False, "fallback_reason": None,
        "pages": page_count, "tables_found": None, "image_charts_read": 0}
    # Failing early is safer than marking an unreadable file as successfully ingested.
    if not any(str(page.get("text") or "").strip() for page in pages):
        raise ValueError("No readable source content was recovered")
    # Stable identity is based on the source bytes, not parser output. Re-running
    # LlamaParse therefore updates the same document instead of creating duplicates.
    # Keep public sample IDs stable, but isolate private uploads by owner.
    owner_partition = "" if owner_sub in (None, "demo-public") else f"{owner_sub}|"
    doc_uid = _uid(f"{owner_partition}{filename}|{_file_digest(path)}")
    chunks: list[dict[str, Any]] = []
    index = 0

    total_pages = max(1, len(pages))
    used_parents: set[str] = set()
    for page_index, page in enumerate(pages, start=1):
        pct = 40 + int((page_index - 1) / total_pages * 14)
        _emit(progress_callback, "chunking", pct, f"Table-aware hierarchical chunking page {page_index} of {total_pages}.")
        raw = (page.get("text") or "").strip()
        if not raw:
            continue
        page_no = page.get("page_number")
        parent_uid = f"{doc_uid}-page-{page_no if page_no is not None else page_index:04d}"
        # A page can carry more than one passage (its text and values read from a chart image, 2.1): keep ids unique.
        if parent_uid in used_parents:
            base = f"{parent_uid}-{re.sub(r'[^a-z0-9]+', '-', str(page.get('content_type') or 'extra').lower())}"
            parent_uid, n = base, 2
            while parent_uid in used_parents:
                parent_uid, n = f"{base}-{n}", n + 1
        used_parents.add(parent_uid)
        parent_meta = {
            "document_id": doc_uid,
            "company_name": meta["company_name"],
            "fiscal_year": meta["fiscal_year"],
            "page_number": page_no,
            "content_type": "page_parent",
            "source_filename": filename,
            "section": page.get("section"),
            "chunk_level": "page_parent",
            "parser": page.get("content_type"),
            "parent_uid": None,
            "chunk_index": -1,
        }
        from app.services.source_locations import fields as location_fields
        parent_meta.update(location_fields(page))
        # Page parents are persisted for hierarchy/context expansion but are not
        # embedded. This avoids duplicate parent/leaf vectors while retaining full
        # page context for broad questions.
        chunks.append({
            "chunk_uid": parent_uid,
            "document_uid": doc_uid,
            "chunk_text": raw,
            "company_name": meta["company_name"],
            "fiscal_year": meta["fiscal_year"],
            "page_number": page_no,
            "section": page.get("section"),
            "content_type": "page_parent",
            "source_filename": filename,
            "metadata_json": parent_meta,
        })
        index += 1

        leaves = _page_leaf_chunks(page)
        for local_index, leaf in enumerate(leaves):
            text = leaf["text"]
            content_type = leaf.get("content_type", "narrative")
            section = leaf.get("section") or page.get("section")
            metadata = {
                "document_id": doc_uid,
                "company_name": meta["company_name"],
                "fiscal_year": meta["fiscal_year"],
                "page_number": page_no,
                "content_type": content_type,
                "source_filename": filename,
                "section": section,
                "chunk_level": "leaf",
                "parser": page.get("content_type"),
                "parent_uid": parent_uid,
                "chunk_index": local_index,
            }
            metadata.update(location_fields(page))
            if leaf.get('table_id') and 'table_id' not in metadata:metadata['table_id']=leaf['table_id']
            chunks.append({
                "chunk_uid": f"{doc_uid}-{index:05d}",
                "document_uid": doc_uid,
                "chunk_text": text,
                "company_name": meta["company_name"],
                "fiscal_year": meta["fiscal_year"],
                "page_number": page_no,
                "section": section,
                "content_type": content_type,
                "source_filename": filename,
                "metadata_json": metadata,
            })
            index += 1

    _emit(progress_callback, "chunking", 55, f"Semantic chunking completed: {len(chunks)} traceable chunk(s).")
    return chunks, {"document_uid": doc_uid, "filename": filename, "page_count": page_count,
                    "extraction_warnings": extraction_warnings, "extracted_pages": len(pages), "parse_report": parse_info,
                    "_table_pages": [p for p in pages if "|" in str(p.get("text") or "")],
                    **({'_visual_seed':image_seed} if suffix in {'.png','.jpg','.jpeg','.webp'} else {}), **meta}


class DocumentTooLarge(ValueError):
    """A polite refusal shown to the user as is."""


def limits_text() -> str:
    pages, mb = int(settings.max_ingest_pages or 0), int(settings.max_upload_mb)
    return f"FinDoc reads PDF reports up to {pages} pages (max {mb} MB)." if pages else f"FinDoc reads files up to {mb} MB."


def too_large_message(*, pages: int | None = None, size_bytes: int | None = None) -> str:
    what = (f"This report has {pages} pages." if pages is not None
            else f"This file is {max(1, round((size_bytes or 0) / 2**20))} MB.")
    return (f"{what} {limits_text()} Upload the financial statements section or the quarterly results PDF instead, "
            "and FinDoc will read it in a few minutes.")


def check_size_limit(size_bytes: int | None) -> None:
    if size_bytes is not None and size_bytes > int(settings.max_upload_mb) * 2**20:
        raise DocumentTooLarge(too_large_message(size_bytes=size_bytes))


def pdf_page_count(path: Path) -> int | None:
    if Path(path).suffix.lower() != ".pdf":
        return None
    try:
        from pypdf import PdfReader
        return len(PdfReader(str(path)).pages)
    except Exception:
        return None                              # unreadable here: the parser reports its own error


def check_page_limit(path: Path) -> None:
    """Refuse an over-limit PDF before any parsing (512 MB plan: a 384-page annual report restarted the instance,
    13 Nov). Checked when the upload or link arrives and again in the job. MAX_INGEST_PAGES=0 disables it."""
    check_size_limit(Path(path).stat().st_size if Path(path).is_file() else None)
    limit = int(settings.max_ingest_pages or 0)
    pages = pdf_page_count(path) if limit else None
    if pages is not None and pages > limit:
        raise DocumentTooLarge(too_large_message(pages=pages))


def persist_chunks(
    path: Path,
    original_filename: str | None = None,
    attempt_vector: bool = True,
    progress_callback: ProgressCallback | None = None,
    owner_sub: str | None = "demo-public",
    storage_ref: str | None = None,
) -> dict[str, Any]:
    check_page_limit(path)
    chunks, meta = build_chunks(path, original_filename, progress_callback=progress_callback, owner_sub=owner_sub)
    if not chunks:
        raise ValueError("No readable text/table content could be extracted from the document")

    _emit(progress_callback, "persisting", 58, "Persisting document metadata and chunks to PostgreSQL.")
    # A re-upload must replace *all* old retrieval and structured artifacts. Deleting
    # only SQL chunk rows leaves stale pgvector nodes and normalized metrics behind,
    # which can silently contaminate later answers.
    with SessionLocal() as db:
        existing_rows = list(db.scalars(select(DocumentRecord).where(or_(
            and_(DocumentRecord.document_uid == meta["document_uid"], DocumentRecord.owner_sub == owner_sub),
            and_(DocumentRecord.filename == meta["filename"], DocumentRecord.owner_sub == owner_sub),
        ))).all())
        existing_uids = [row.document_uid for row in existing_rows]
        retired_references = {row.stored_path for row in existing_rows
                              if row.stored_path and row.stored_path != (storage_ref or str(path))}

    if existing_uids:
        try:
            from app.services.document_delete_service import _delete_vector_rows
            _delete_vector_rows(existing_uids)
        except Exception as exc:
            logger.warning("Could not clean stale pgvector nodes during replacement; continuing with DB cleanup: %s", type(exc).__name__)

    with SessionLocal() as db:
        if existing_uids:
            from app.services.storage_lifecycle import retire
            for reference in retired_references:
                retire(db, owner_sub, reference, reason='document_replaced')
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_uid.in_(existing_uids)))
            db.execute(delete(DocumentMetric).where(DocumentMetric.document_uid.in_(existing_uids)))
            db.execute(delete(DocumentSegment).where(DocumentSegment.document_uid.in_(existing_uids)))
            db.execute(delete(DocumentRisk).where(DocumentRisk.document_uid.in_(existing_uids)))
            db.execute(delete(DocumentQuality).where(DocumentQuality.document_uid.in_(existing_uids)))
            db.execute(delete(DocumentRecord).where(DocumentRecord.document_uid.in_(existing_uids)))
            db.flush()
        record = DocumentRecord(
            document_uid=meta["document_uid"],
            owner_sub=owner_sub,
            filename=meta["filename"],
            stored_path=storage_ref or str(path),
            company_name=meta["company_name"],
            fiscal_year=meta["fiscal_year"],
            file_type=path.suffix.lower().lstrip("."),
            page_count=meta["page_count"],
            chunk_count=len(chunks),
            vector_indexed=False,
            status="processed",
        )
        db.add(record)
        # Chunk RLS requires the owned parent row to exist first; with no ORM
        # foreign key, SQLAlchemy would otherwise insert chunks before documents.
        db.flush()
        db.add_all([DocumentChunk(**c) for c in chunks])
        # Report tables as rows for exact rankings and totals (MASTER RUN 4, 2.2); optional until neon_setup.sql adds the table.
        table_pages = meta.pop("_table_pages", [])
        from app.db.init_db import table_available
        if table_available("findoc_document_table_rows"):
            from app.services import table_rows
            if existing_uids:
                from app.db.models import DocumentTableRow
                db.execute(delete(DocumentTableRow).where(DocumentTableRow.document_uid.in_(existing_uids), DocumentTableRow.owner_sub == owner_sub))
            meta["table_rows"] = table_rows.store(db, meta["document_uid"], owner_sub, table_pages)
        else:
            meta["table_rows"] = None
        db.commit()

    _emit(progress_callback, "persisting", 62, "PostgreSQL document store is ready.")
    vector_ok = False
    if attempt_vector:
        _emit(progress_callback, "vector", 66, "Preparing document search; retaining source metadata for combined retrieval.")
        try:
            vector_ok = index_chunks_vector(chunks)
        except Exception as exc:
            logger.warning("Vector indexing degraded; BM25 remains available: %s", type(exc).__name__)
    if vector_ok:
        _emit(progress_callback, "vector", 80, "Document search indexing completed.")
        with SessionLocal() as db:
            rec = db.scalar(select(DocumentRecord).where(DocumentRecord.document_uid == meta["document_uid"]))
            if rec:
                rec.vector_indexed = True
                db.commit()
    elif attempt_vector:
        _emit(progress_callback, "vector", 80, "pgvector indexing was unavailable; document remains available to lexical retrieval.")
    structured = {}
    image_seed=meta.pop('_visual_seed',None)
    _emit(progress_callback, "structured", 84, "Normalizing statements, metrics, segments and deterministic financial formulas.")
    try:
        from app.services.structured_extraction_service import structured_extractor
        structured = structured_extractor.extract(meta["document_uid"],**({'extracted_payload':image_seed} if image_seed is not None else {}))
    except Exception as exc:
        logger.warning("Structured financial extraction degraded; RAG remains available: %s", type(exc).__name__)
        structured = {"warnings": [str(exc)]}
    _emit(progress_callback, "quality", 96, "Running completeness and data-quality checks; preserving missing values instead of inventing them.")
    result = {**meta, "chunk_count": len(chunks), "vector_indexed": vector_ok, "structured": structured}
    _emit(progress_callback, "complete", 100, "Financial intelligence workspace is ready for dashboard, RAG, SQL and hybrid analysis.")
    return result


@handle_errors('embedding')
def index_chunks_vector(chunks: list[dict[str, Any]]) -> bool:
    if not chunks or not settings.model_configured:
        return False
    from llama_index.core import StorageContext, VectorStoreIndex
    from llama_index.core.schema import TextNode
    from app.core.model_provider import llama_embeddings
    from llama_index.vector_stores.postgres import PGVectorStore
    from app.services.embedding_cache import embedding_cache

    embed = llama_embeddings(embeddings_cache=embedding_cache())
    vector_store = PGVectorStore.from_params(
        database=settings.db_name,
        host=settings.db_host,
        password=settings.db_password,
        port=settings.db_port,
        user=settings.db_user,
        table_name=settings.vector_table,
        embed_dim=settings.embed_dim,
    )
    # Embed and insert in batches (live 13 Nov: a 384-page report restarted the 512 MB instance while
    # VectorStoreIndex held every node and every 1536-float embedding at once). Nodes are built per batch
    # from the chunk dicts, inserted, then dropped; gc runs between batches.
    import gc
    wanted = [c for c in chunks if (c.get("metadata_json") or {}).get("chunk_level") != "page_parent"]
    if not wanted:
        return False
    batch = max(8, int(settings.vector_batch_size or 64))
    for start in range(0, len(wanted), batch):
        part = wanted[start:start + batch]
        nodes = [TextNode(text=c["chunk_text"], id_=c["chunk_uid"], metadata=c["metadata_json"]) for c in part]
        vectors = embed.get_text_embedding_batch([n.get_content(metadata_mode="embed") for n in nodes])
        for node, vector in zip(nodes, vectors):
            node.embedding = vector
        vector_store.add(nodes)
        del nodes, vectors, part
        gc.collect()
    return True


def save_upload(upload_file) -> Path:
    """Store each upload under a unique physical path.

    The user-facing filename remains unchanged in DocumentRecord, but a failed re-upload
    can never overwrite the source file belonging to an already indexed report.
    """
    upload_dir = PROJECT_ROOT / "storage" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_. -]", "_", upload_file.filename or "upload").strip()
    safe = (safe or "upload")[:180]
    target = upload_dir / f"{uuid.uuid4().hex[:12]}__{safe}"
    max_bytes = int(settings.max_upload_mb) * 2**20
    written = 0
    with target.open("wb") as out:
        while True:
            chunk = upload_file.file.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                out.close()
                target.unlink(missing_ok=True)
                raise ValueError(too_large_message(size_bytes=written))
            out.write(chunk)
    return target
