"""MASTER RUN 4, 2.5: recall — page / document coverage in selection, chart-image and OCR table passages in hybrid
search, configurable BM25 / vector weights. Offline."""
from __future__ import annotations

from app.core.settings import Settings
from app.services.retrieval import fusion


class N:
    def __init__(self, doc, page, text="x", **md):
        self.text, self.metadata = text, {"document_id": doc, "page_number": page, **md}

    def get_content(self):
        return self.text


def test_selection_covers_distinct_pages_and_documents_first():
    c = [("a1", N("A", 1), 0.10), ("a2", N("A", 1), 0.099), ("a3", N("A", 1), 0.098), ("b1", N("B", 4), 0.08),
         ("c1", N("C", 2), 0.07), ("weak", N("D", 9), 0.02)]
    out = [u for u, _, _ in fusion.diversify(c, 4)]
    assert out == ["a1", "b1", "c1", "a2"]                 # one per page first, then by score
    assert "weak" not in out                               # below 60 % of the best is never promoted


def test_selection_is_unchanged_when_everything_fits():
    c = [("a1", N("A", 1), 0.1), ("a2", N("A", 1), 0.09)]
    assert fusion.diversify(c, 4) == c


def test_chart_image_and_ocr_tables_get_the_table_and_chart_bonus():
    chart = N("A", 7, "| series | period | value |\n| Revenue | Q1 | 4,892 |", content_type="table", parser="chart_image_values")
    ocr = N("A", 2, "| Item | Amount |\n| Opening balance | 12,500 |", content_type="narrative", parser="vision_ocr_unverified")
    plain = N("A", 2, "| Item | Amount |\n| Opening balance | 12,500 |", content_type="narrative", parser="pymupdf_text_recovery")
    bonus = fusion.FusionRetriever._lexical_bonus
    assert bonus("what does the revenue chart show", chart) > bonus("what does the revenue chart show", N("A", 7, chart.text, content_type="narrative"))
    q = next(iter(fusion._NUMERIC_HINTS))
    assert bonus(f"{q} opening balance", ocr) > bonus(f"{q} opening balance", plain)


def test_rrf_weights_are_settings_with_the_previous_defaults():
    f = Settings.model_fields
    assert f["retrieval_bm25_weight"].default == 1.0 and f["retrieval_vector_weight"].default == 1.05
