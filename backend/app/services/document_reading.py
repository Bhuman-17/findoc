"""Document reading at upload (MASTER RUN 4, 2.1): which parser read each PDF, OCR for scanned pages, and values read from
chart images — all recorded so the user and the admin can see how a document was read.

- Page profile: text layer size and image coverage per page (PyMuPDF, no model call).
- Scanned pages (little or no text layer) are transcribed at upload with the vision model (Tesseract only as a second
  choice when installed); the passage is marked as OCR and is never presented as a verified table.
- Chart images: the largest images on text pages are read with the vision model; the values it can read become a
  passage marked "read from image" with the page number. A value with no visible label is reported as missing, never
  estimated.
- parse_report: parser used (LlamaParse or a named fallback and its reason), pages per method, markdown tables found,
  chart images read. Stored with the ingestion job result and shown in My reports and Admin.
The reader is injectable so unit tests use local fixture PDFs with the provider calls mocked.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

SCANNED_TEXT_CHARS = 40        # fewer visible characters than this = no usable text layer
CHART_MIN_AREA = 0.10          # an image covering at least 10% of the page may be a chart
SCAN_MIN_AREA = 0.50           # a scan is a near-full-page image
MAX_VISION_OCR_PAGES = 12      # cost and time bounds per document
MAX_CHART_IMAGES = 6
NO_CHART = "NO_CHART"

# reader(image_bytes, purpose) -> markdown or None; purpose is "ocr" or "chart"
Reader = Callable[[bytes, str], Optional[str]]


def default_reader(image_bytes: bytes, purpose: str) -> Optional[str]:
    from app.core.settings import settings
    if not (settings.model_configured):
        return None
    from app.services.llm_service import llm_service
    return llm_service.read_page_image(image_bytes, purpose=purpose)


def _fitz():
    try:
        import pymupdf
    except ImportError:  # pragma: no cover - older wheels
        import fitz as pymupdf
    return pymupdf


def page_profiles(path: Path) -> list[dict[str, Any]]:
    """Per page: visible text length and the images that cover a large share of the page."""
    pm = _fitz()
    out = []
    with pm.open(str(path)) as pdf:
        for i, page in enumerate(pdf, start=1):
            area = max(1.0, page.rect.width * page.rect.height)
            text = page.get_text().strip()
            big = []
            for info in page.get_image_info(xrefs=True):
                bbox = info.get("bbox")
                if not bbox:
                    continue
                w, h = max(0.0, bbox[2] - bbox[0]), max(0.0, bbox[3] - bbox[1])
                ratio = (w * h) / area
                if ratio >= CHART_MIN_AREA:
                    big.append({"xref": info.get("xref"), "bbox": list(bbox), "ratio": round(ratio, 3)})
            big.sort(key=lambda b: -b["ratio"])
            full_page = bool(big) and big[0]["ratio"] >= SCAN_MIN_AREA
            out.append({"page": i, "text_chars": len(text), "images": big,
                        "scanned": (len(text) < SCANNED_TEXT_CHARS and full_page) or (not text and bool(page.get_images()))})
    return out


def _render(path: Path, page_no: int, clip: Optional[list[float]] = None, zoom: float = 2.0) -> bytes:
    pm = _fitz()
    with pm.open(str(path)) as pdf:
        page = pdf[page_no - 1]
        rect = pm.Rect(*clip) if clip else None
        return page.get_pixmap(matrix=pm.Matrix(zoom, zoom), clip=rect, alpha=False).tobytes("png")


def ocr_page(path: Path, page_no: int, reader: Reader = default_reader) -> tuple[str, str]:
    """(text, method) for a scanned page: vision first, then Tesseract if installed; ('', '') when neither reads it."""
    try:
        text = (reader(_render(path, page_no), "ocr") or "").strip()
        if text and text.upper() != NO_CHART:
            return text, "vision OCR"
    except Exception as exc:  # the provider is optional at upload; the page is reported as unreadable instead
        logger.info("Vision OCR unavailable for page %d: %s", page_no, type(exc).__name__)
    try:
        import pytesseract
        from PIL import Image
        import io
        text = pytesseract.image_to_string(Image.open(io.BytesIO(_render(path, page_no, zoom=1.7))), config="--psm 3").strip()
        if text:
            return text, "Tesseract OCR"
    except Exception:
        pass
    return "", ""


def read_charts(path: Path, profiles: list[dict[str, Any]], reader: Reader = default_reader,
                limit: int = MAX_CHART_IMAGES) -> list[dict[str, Any]]:
    """Values read from chart images on text pages, as passages with their page number."""
    candidates = [(p["page"], img) for p in profiles if not p["scanned"] for img in p["images"][:2]]
    candidates.sort(key=lambda c: -c[1]["ratio"])
    out = []
    for page_no, img in candidates[:limit]:
        try:
            md = (reader(_render(path, page_no, clip=img["bbox"]), "chart") or "").strip()
        except Exception as exc:
            logger.info("Chart reading unavailable on page %d: %s", page_no, type(exc).__name__)
            continue
        if not md or NO_CHART in md.upper()[:40]:
            continue
        out.append({"page_number": page_no, "content_type": "chart_image_values", "section": f"Read from image (p. {page_no})",
                    "text": f"## Values read from a chart image on page {page_no} (read from image)\n{md}"})
    return out


_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$")   # "|---|" and LlamaParse compact "|-|"


def count_tables(pages: list[dict[str, Any]]) -> int:
    """Markdown tables (a header row followed by a |---| separator) across the parsed pages."""
    n = 0
    for p in pages:
        lines = str(p.get("text") or "").splitlines()
        n += sum(1 for i in range(1, len(lines)) if _TABLE_SEP.match(lines[i]) and "|" in lines[i - 1])
    return n


def parse_report(*, page_count: int, pages: list[dict[str, Any]], llamaparse_error: Optional[str], llamaparse_configured: bool,
                 recovered: list[int], ocr: dict[int, str], unreadable: list[int], charts: list[dict[str, Any]]) -> dict[str, Any]:
    llama_pages = sorted({int(p["page_number"]) for p in pages if str(p.get("content_type", "")).startswith("llamaparse")})
    if llama_pages and not (recovered or ocr):
        parser = "LlamaParse"
    elif llama_pages:
        parser = "LlamaParse + page recovery"
    else:
        parser = "Local text recovery" if recovered else ("OCR" if ocr else "None")
    reason = None
    if not llama_pages:
        reason = "LLAMA_CLOUD_API_KEY is not set" if not llamaparse_configured else _short_reason(llamaparse_error)
    return {
        "parser": parser, "llamaparse_used": bool(llama_pages), "fallback": not llama_pages, "fallback_reason": reason,
        "pages": page_count, "llamaparse_pages": len(llama_pages), "recovered_pages": recovered,
        "ocr_pages": sorted(ocr), "ocr_method": sorted(set(ocr.values())), "unreadable_pages": unreadable,
        "tables_found": count_tables(pages), "image_charts_read": len(charts),
        "chart_pages": sorted({c["page_number"] for c in charts}),
    }


def _short_reason(error: Optional[str]) -> str:
    """A short, secret-free reason (no URLs, tokens or keys) for the admin and the document header."""
    text = re.sub(r"https?://\S+", "[url]", str(error or "LlamaParse did not return pages"))
    text = re.sub(r"(?i)(api[_-]?key|token|secret|password)\S*", "[redacted]", text)
    text = re.sub(r"\b[A-Za-z0-9_\-]{32,}\b", "[redacted]", text)
    return " ".join(text.split())[:200]


_MARKERS = ("â‚", "â€", "Ã", "Â")


def fix_mojibake(text: str) -> str:
    """Repair UTF-8 text that was decoded as Windows-1252 ("â‚¹14,942" → "₹14,942"). Only applied when the repaired text
    has fewer broken markers than the original; otherwise the text is returned unchanged."""
    if not text or not any(m in text for m in _MARKERS):
        return text
    def bad(t):
        return sum(t.count(m) for m in _MARKERS)
    try:
        fixed = text.encode("cp1252").decode("utf-8")
        if bad(fixed) < bad(text):
            return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    # Mixed text: repair the broken runs one by one.
    def repair(m):
        try:
            return m.group(0).encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return m.group(0)
    return re.sub(r"[âÃÂ][\x80-\xbfŒ-™]{1,3}", repair, text)
