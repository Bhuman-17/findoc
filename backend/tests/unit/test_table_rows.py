"""MASTER RUN 4, 2.2: report tables as rows — extraction, exact rank / top-N / sum / growth, and owner isolation."""
from __future__ import annotations

from app.services import table_rows as tr

SEGMENTS = """## Segment revenue (₹ crore)
| Segment | Q1 FY27 | Q1 FY26 |
|---|---|---|
| India beverages | 1,820 | 1,610 |
| India foods | 1,450 | 1,200 |
| International | 1,210 | 1,180 |
| Non-branded | 869 | 902 |
| Total | 5,349 | 4,892 |
"""
CHART = """## Values read from a chart image on page 7 (read from image)
Chart: Revenue by quarter (₹ cr)
| series | category or period | value | unit |
|---|---|---|---|
| Revenue | Q1 FY26 | 4,892 | ₹ cr |
| Revenue | Q2 FY26 | 5,010 | ₹ cr |
| Revenue | Q3 FY26 | not printed | ₹ cr |
"""
PAGES = [{"page_number": 6, "text": SEGMENTS, "content_type": "llamaparse_markdown"},
         {"page_number": 7, "text": CHART, "content_type": "chart_image_values"}]


def _rows(owner="auth0|alice"):
    stored = tr.rows_for("DOC1", owner, tr.extract_tables(PAGES))
    return [{k: r[k] for k in tr.ALLOWED_COLUMNS} for r in stored]


def test_numbers_are_normalised():
    assert tr.number("1,234.5") == 1234.5 and tr.number("(12.0)") == -12.0 and tr.number("−3%") == -3.0
    assert tr.number("₹5,349 cr") == 5349.0 and tr.number("Rs 410 crore") == 410.0
    assert tr.number("India foods") is None and tr.number("not printed") is None


def test_tables_keep_title_headers_unit_period_and_page():
    t = tr.extract_tables(PAGES)
    seg = t[0]
    assert seg["title"] == "Segment revenue (₹ crore)" and seg["page"] == 6 and seg["unit"] == "₹ cr" and seg["period"] == "Q1 FY27"
    assert seg["headers"] == ["Segment", "Q1 FY27", "Q1 FY26"] and len(seg["rows"]) == 5
    rows = _rows()
    chart = [r for r in rows if r["source"] == "chart_image"]
    assert [r["label"] for r in chart] == ["Q1 FY26", "Q2 FY26"]          # 'not printed' is left out, never estimated
    assert chart[0]["numbers_json"] == {"Revenue": 4892.0} and chart[0]["page"] == 7


def test_rank_segments_by_revenue_is_exact_with_page():
    a = tr.answer("Rank the segments by revenue", _rows())
    assert a["kind"] == "rank" and a["page"] == 6 and a["column"] == "Q1 FY27"
    assert [x["label"] for x in a["rows"]] == ["India beverages", "India foods", "International", "Non-branded"]  # Total excluded
    assert a["rows"][0]["value"] == 1820 and round(a["rows"][0]["share"], 1) == round(1820 / 5349 * 100, 1)
    assert "India beverages is the largest at 1,820 ₹ cr" in a["headline"]
    assert a["query"].startswith("SELECT") and ":owner" in a["query"] and "LIMIT :limit" in a["query"]


def test_top_n_sum_and_growth():
    rows = _rows()
    top2 = tr.answer("Top 2 segments by revenue", rows)
    assert [x["label"] for x in top2["rows"]] == ["India beverages", "India foods"]
    total = tr.answer("What is the total segment revenue?", rows)
    assert total["kind"] == "sum" and "5,349" in total["headline"]
    growth = tr.answer("Which segment grew fastest?", rows)
    assert growth["kind"] == "growth" and growth["rows"][0]["label"] == "India foods"
    assert round(growth["rows"][0]["growth"], 1) == round((1450 - 1200) / 1200 * 100, 1)
    assert growth["rows"][-1]["label"] == "Non-branded" and growth["rows"][-1]["growth"] < 0


def test_no_matching_table_returns_none():
    assert tr.answer("Rank the airlines by fleet size", _rows()) is None
    assert tr.asks_exact("Rank the segments by revenue") and not tr.asks_exact("What does the company do?")


def test_rows_are_stored_and_read_only_for_their_owner(tmp_path):
    """Cross-user: user@ never reads test@'s rows — the owner filter is in every query (RLS adds the same on Postgres)."""
    from app.db.models import DocumentTableRow
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    engine = create_engine(f"sqlite:///{tmp_path / 'rows.db'}")
    DocumentTableRow.__table__.create(engine)
    with Session(engine) as db:
        assert tr.store(db, "DOC1", "auth0|test", PAGES) == 7
        tr.store(db, "DOC1", "auth0|user", [{"page_number": 1, "text": "| Name | Value |\n|---|---|\n| Mine | 1 |\n| Other | 2 |"}])
        db.commit()
        mine = tr.load_rows(db, "auth0|test", "DOC1")
        theirs = tr.load_rows(db, "auth0|user", "DOC1")
        assert len(mine) == 7 and all(r["label"] != "Mine" for r in mine)
        assert [r["label"] for r in theirs] == ["Mine", "Other"]
        assert tr.load_rows(db, "auth0|nobody", "DOC1") == []
        tr.store(db, "DOC1", "auth0|test", PAGES)                         # re-upload replaces, never duplicates
        db.commit()
        assert len(tr.load_rows(db, "auth0|test", "DOC1")) == 7


def test_table_has_the_document_owner_policy():
    from app.db.row_security import policy_statements
    st = policy_statements({"findoc_document_table_rows"})
    assert 'ALTER TABLE "public"."findoc_document_table_rows" FORCE ROW LEVEL SECURITY' in st
    assert any("owner_sub=NULLIF(current_setting('findoc.subject',true),'')" in s and "findoc_fence" in s for s in st)


def test_new_table_is_optional_at_production_start_up():
    from app.db.init_db import OPTIONAL_TABLES
    assert "findoc_document_table_rows" in OPTIONAL_TABLES


def test_chat_lane_answers_exactly_for_the_owner_only(tmp_path, monkeypatch):
    """The Ask lane: EXACT marker, page chip citation, steps and the safe query; another user gets no answer."""
    from app.chat import exact_table_lane
    from app.db import init_db
    from app.db import session as db_session
    from app.db.models import DocumentRecord, DocumentTableRow
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine(f"sqlite:///{tmp_path / 'lane.db'}")
    DocumentTableRow.__table__.create(engine)
    DocumentRecord.__table__.create(engine)
    Local = sessionmaker(bind=engine)
    with Local() as db:
        db.add(DocumentRecord(document_uid='DOC1',owner_sub='auth0|test',filename='segment-report.pdf',stored_path='fixture-only',file_type='pdf'))
        db.flush()
        tr.store(db, "DOC1", "auth0|test", PAGES)
        db.commit()
    monkeypatch.setattr(db_session, "SessionLocal", Local)
    monkeypatch.setattr(init_db, "table_available", lambda name: True)
    built = exact_table_lane.build("Rank the segments by revenue", "DOC1", "auth0|test")
    card = built["cards"][0]
    assert card["type"] == "exact" and card["marker"] == "EXACT · calculated from table rows"
    assert card["page"] == 6 and card["steps"] and card["query"] == tr.SAFE_QUERY
    assert built["citations"][0]["page_number"] == 6 and built["citations"][0]["citation_id"] in built["answer"]
    assert built['citations'][0]['title']=='segment-report.pdf'
    assert built["answer"].startswith("India beverages is the largest")
    assert exact_table_lane.build("Rank the segments by revenue", "DOC1", "auth0|user") is None       # cross-user
    monkeypatch.setattr(init_db, "table_available", lambda name: False)
    assert exact_table_lane.build("Rank the segments by revenue", "DOC1", "auth0|test") is None       # table not installed


def test_ingestion_marks_table_pages_for_row_storage(tmp_path, monkeypatch):
    from app.core.settings import settings
    from app.services import ingestion_service as ing
    monkeypatch.setattr(settings, "llama_cloud_api_key", "configured")
    monkeypatch.setattr(settings, "read_chart_images", False)
    import pymupdf
    doc = pymupdf.open(); doc.new_page().insert_text((72, 72), "Segment revenue", fontsize=11)
    path = tmp_path / "seg.pdf"; doc.save(str(path))
    monkeypatch.setattr(ing, "_extract_with_llamaparse", lambda p: ([{"page_number": 1, "text": SEGMENTS, "content_type": "llamaparse_markdown"}], 1))
    _, meta = ing.build_chunks(path, "seg.pdf", owner_sub="auth0|test")
    pages = meta["_table_pages"]
    assert [p["page_number"] for p in pages] == [1]
    assert len(tr.rows_for("DOC1", "auth0|test", tr.extract_tables(pages))) == 5


def test_llamaparse_compact_tables_are_found():
    """Phase 3 gate: LlamaParse's compact markdown ('|-|-|', bold cells) produced 0 stored rows."""
    from app.services import document_reading as dr
    md = "## Segment revenue (Rs crore)\n|Segment|Q2 FY27|Q2 FY26|\n|-|-|-|\n|**Packaged foods**|1,240|1,060|\n|Beverages|820|760|\n|Total|2,860|2,528|"
    t = tr.extract_tables([{"page_number": 2, "text": md}])
    assert len(t) == 1 and t[0]["rows"][0][0] == "Packaged foods" and dr.count_tables([{"text": md}]) == 1
    a = tr.answer("Rank the segments by revenue", [{k: r[k] for k in tr.ALLOWED_COLUMNS} for r in tr.rows_for("D", "o", t)])
    assert [x["label"] for x in a["rows"]] == ["Packaged foods", "Beverages"] and a["page"] == 2


def test_a_table_read_twice_on_a_page_is_stored_once():
    md = "## Revenue by quarter (Rs crore)\n|Quarter|Revenue|\n|-|-|\n|Q1 FY27|2,690|\n|Q2 FY27|2,860|"
    chart = "Chart: Revenue by quarter (Rs crore)\n| series | category or period | value | unit |\n|---|---|---|---|\n| Revenue | Q1 FY27 | 2,690 | ₹ cr |\n| Revenue | Q2 FY27 | 2,860 | ₹ cr |"
    rows = tr.rows_for("D", "o", tr.extract_tables([{"page_number": 1, "text": md}, {"page_number": 1, "text": chart, "content_type": "chart_image_values"}]))
    assert [r["label"] for r in rows] == ["Q1 FY27", "Q2 FY27"]
    other_page = tr.rows_for("D", "o", tr.extract_tables([{"page_number": 1, "text": md}, {"page_number": 2, "text": md}]))
    assert len(other_page) == 4
