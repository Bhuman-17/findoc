"""MASTER RUN 4, 2.1: document reading at upload — parser record, OCR for scanned pages, values from chart images.
Offline: local fixture PDFs (one text page, one scanned page, one page with a bar chart); LlamaParse and the vision
reader are mocked, so no provider is called."""
from __future__ import annotations

import io

import pytest

from app.core.settings import settings
from app.services import document_reading as dr, ingestion_service as ing


def _image(draw_fn, size=(900, 600)) -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", size, "white")
    draw_fn(ImageDraw.Draw(img))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _scan(d):
    for i, line in enumerate(["STATEMENT OF ACCOUNT", "Opening balance 12,500.00", "Closing balance 14,320.50"]):
        d.text((60, 80 + i * 60), line, fill="black")


def _bars(d):
    for i, h in enumerate([200, 260, 320, 380]):
        d.rectangle([100 + i * 180, 520 - h, 220 + i * 180, 520], fill=(76, 141, 255))
        d.text((110 + i * 180, 530), f"Q{i + 1}", fill="black")


@pytest.fixture
def fixture_pdf(tmp_path):
    """Page 1: text with a financial table; page 2: a scanned image only; page 3: text + a large bar chart image."""
    import pymupdf
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Tata Consumer Products Q1 FY27 results\nRevenue from operations Rs 5,349 crore\nEBITDA Rs 730 crore", fontsize=11)
    p2 = doc.new_page()
    p2.insert_image(p2.rect, stream=_image(_scan, (1240, 1754)))
    p3 = doc.new_page()
    p3.insert_text((72, 60), "Revenue by quarter (chart below)", fontsize=11)
    p3.insert_image(pymupdf.Rect(60, 90, 540, 410), stream=_image(_bars))
    path = tmp_path / "fixture.pdf"
    doc.save(str(path))
    return path


class Reader:
    def __init__(self, chart="Chart: Revenue by quarter (₹ cr)\n| series | category or period | value | unit |\n|---|---|---|---|\n| Revenue | Q1 | 4,812 | ₹ cr |"):
        self.calls, self.chart = [], chart

    def __call__(self, image_bytes, purpose):
        assert image_bytes[:8] == b"\x89PNG\r\n\x1a\n"            # a rendered page or chart image, nothing else
        self.calls.append(purpose)
        return "| Item | Amount |\n|---|---|\n| Opening balance | 12,500.00 |" if purpose == "ocr" else self.chart


def test_profiles_find_the_scanned_page_and_the_chart(fixture_pdf):
    prof = {p["page"]: p for p in dr.page_profiles(fixture_pdf)}
    assert not prof[1]["scanned"] and prof[2]["scanned"] and not prof[3]["scanned"]
    assert prof[3]["images"] and prof[3]["images"][0]["ratio"] >= dr.CHART_MIN_AREA


def test_fallback_is_recorded_with_its_reason_and_scanned_pages_are_ocred(fixture_pdf, monkeypatch):
    monkeypatch.setattr(settings, "llama_cloud_api_key", "")
    monkeypatch.setattr(settings, "read_chart_images", True)
    reader = Reader()
    pages, count = ing._extract_pdf(fixture_pdf, reader=reader)
    report = pages[0]["parse_report"]
    assert count == 3
    assert report["parser"] == "Local text recovery" and report["fallback"] is True
    assert report["fallback_reason"] == "LLAMA_CLOUD_API_KEY is not set"            # a fallback is never silent
    assert report["ocr_pages"] == [2] and report["ocr_method"] == ["vision OCR"]
    assert report["image_charts_read"] == 1 and report["chart_pages"] == [3]
    by_type = {p["content_type"]: p for p in pages}
    assert by_type["vision_ocr_unverified"]["page_number"] == 2
    chart = by_type["chart_image_values"]
    assert chart["page_number"] == 3 and "read from image" in chart["text"] and "4,812" in chart["text"]
    assert any("Read without LlamaParse" in w for w in pages[0]["ingestion_warnings"])
    assert report["tables_found"] == 2                                                # OCR table + chart table


def test_llamaparse_success_is_recorded_as_llamaparse(fixture_pdf, monkeypatch):
    monkeypatch.setattr(settings, "llama_cloud_api_key", "configured")
    monkeypatch.setattr(settings, "read_chart_images", False)
    md = "| Line item | Q1 FY27 |\n|---|---|\n| Revenue | 5,349 |"
    monkeypatch.setattr(ing, "_extract_with_llamaparse", lambda path: ([{"page_number": i, "text": md if i == 1 else f"page {i}", "content_type": "llamaparse_markdown"}
                                                                       for i in (1, 2, 3)], 3))
    reader = Reader()
    pages, _ = ing._extract_pdf(fixture_pdf, reader=reader)
    report = pages[0]["parse_report"]
    assert report["parser"] == "LlamaParse" and report["fallback"] is False and report["fallback_reason"] is None
    assert report["llamaparse_pages"] == 3 and report["tables_found"] == 1 and report["image_charts_read"] == 0
    assert reader.calls == []                                                         # no OCR and no chart call needed


def test_llamaparse_failure_with_a_key_surfaces_a_secret_free_reason(fixture_pdf, monkeypatch):
    monkeypatch.setattr(settings, "llama_cloud_api_key", "configured")
    monkeypatch.setattr(settings, "read_chart_images", False)
    def boom(path):
        raise RuntimeError("401 from https://api.cloud.llamaindex.ai/parse api_key=llx-abcdefghijklmnopqrstuvwxyz0123456789 invalid")
    monkeypatch.setattr(ing, "_extract_with_llamaparse", boom)
    pages, _ = ing._extract_pdf(fixture_pdf, reader=Reader())
    reason = pages[0]["parse_report"]["fallback_reason"]
    assert pages[0]["parse_report"]["fallback"] is True and "401" in reason
    assert "llx-" not in reason and "https://" not in reason


def test_a_picture_that_is_not_a_chart_adds_nothing(fixture_pdf, monkeypatch):
    monkeypatch.setattr(settings, "llama_cloud_api_key", "")
    monkeypatch.setattr(settings, "read_chart_images", True)
    pages, _ = ing._extract_pdf(fixture_pdf, reader=Reader(chart="NO_CHART"))
    assert pages[0]["parse_report"]["image_charts_read"] == 0
    assert not any(p["content_type"] == "chart_image_values" for p in pages)


def test_unreadable_scan_without_any_reader_is_reported_not_invented(fixture_pdf, monkeypatch):
    monkeypatch.setattr(settings, "llama_cloud_api_key", "")
    monkeypatch.setattr(settings, "read_chart_images", False)
    monkeypatch.setattr(dr, "ocr_page", lambda path, page_no, reader=None: ("", ""))
    pages, _ = ing._extract_pdf(fixture_pdf, reader=lambda b, p: None)
    assert pages[0]["parse_report"]["unreadable_pages"] == [2]
    assert all(p["page_number"] != 2 for p in pages)


def test_mojibake_is_repaired_at_ingestion():
    assert dr.fix_mojibake("Rose from â‚¹14,942 crore â€” up") == "Rose from ₹14,942 crore — up"
    assert dr.fix_mojibake("Profit â‚¹427 cr and ₹ fine") == "Profit ₹427 cr and ₹ fine"
    assert dr.fix_mojibake("plain ₹ text") == "plain ₹ text"


def test_chunks_stay_unique_when_a_page_has_text_and_chart_values(fixture_pdf, monkeypatch):
    """Live check found duplicate chunk ids: page 3 has its text and a chart passage. Every chunk id must be unique."""
    monkeypatch.setattr(settings, "llama_cloud_api_key", "")
    monkeypatch.setattr(settings, "read_chart_images", True)
    monkeypatch.setattr(dr, "default_reader", Reader())
    chunks, meta = ing.build_chunks(fixture_pdf, "fixture.pdf", owner_sub="auth0|fixture-alice")
    uids = [c["chunk_uid"] for c in chunks]
    assert len(uids) == len(set(uids))
    assert any(c["metadata_json"].get("parser") == "chart_image_values" and c["metadata_json"].get("page_number") == 3 for c in chunks)
    assert meta["parse_report"]["image_charts_read"] == 1 and meta["parse_report"]["fallback"] is True
