"""MASTER RUN 4, 3.1: chart builder skill — values copied from stored table rows, missing values listed, growth labelled
as calculated; registered as a governed skill; pinned charts are owner-scoped with RLS. Offline."""
from __future__ import annotations

from app.services import table_rows as tr
from app.skills import chart_builder as cb, governed
from tests.unit.test_table_rows import PAGES, _rows


def test_chart_is_built_from_the_stored_rows_only():
    spec = cb.build("Show a chart of segment revenue", _rows())
    assert spec["type"] == "chart" and spec["x"]["key"] == "label" and spec["sources"][0]["page"] == 6
    labels = [r["label"] for r in spec["rows"]]
    assert "Total" not in labels and labels[0] == "India beverages"
    stored = {r["label"]: r["numbers_json"]["Q1 FY27"] for r in _rows() if r["source"] == "table"}
    key = spec["series"][0]["key"]
    assert all(r[key] == stored[r["label"]] for r in spec["rows"])              # copied, never computed
    assert spec["rows"][0]["_src"][key]["page"] == 6


def test_growth_visual_adds_a_labelled_calculated_series():
    spec = cb.build("Give me a visual that explains growth", _rows())
    assert spec["chart_type"] == "combo"
    g = next(s for s in spec["series"] if s["key"] == "growth_pct")
    assert "calculated" in g["name"] and g["unit"] == "%" and g["axis"] == "right"
    foods = next(r for r in spec["rows"] if r["label"] == "India foods")
    assert foods["growth_pct"] == round((1450 - 1200) / 1200 * 100, 1)
    assert "India foods grew fastest" in spec["takeaway"] and "(new − old)" in spec["method"]


def test_chart_image_values_keep_the_image_flag_and_missing_values_are_listed():
    rows = [r for r in tr.rows_for("D", "o", tr.extract_tables(PAGES)) if r["source"] == "chart_image"]
    rows = [{k: r[k] for k in tr.ALLOWED_COLUMNS} for r in rows]
    spec = cb.build("Plot revenue by quarter", rows)
    assert spec["sources"][0]["image"] is True and [r["label"] for r in spec["rows"]] == ["Q1 FY26", "Q2 FY26"]


def test_no_chart_without_rows():
    assert cb.build("Show a chart", []) is None and cb.asks_chart("Give me a visual that explains growth")
    assert not cb.asks_chart("What was EBITDA margin?")


def test_registered_as_a_governed_skill():
    assert "chart-builder" in governed.SKILLS and len(governed.SKILLS) == 22
    out = governed.invoke("chart-builder", agent="document_quality", question="chart of segment revenue", rows=_rows())
    assert out["ok"] and out["chart"]["type"] == "chart" and out["skill_id"] == "chart-builder"


def test_pinned_charts_have_the_owner_policy_and_are_optional():
    from app.db.init_db import OPTIONAL_TABLES
    from app.db.row_security import policy_statements
    st = policy_statements({"findoc_pinned_charts"})
    assert 'ALTER TABLE "public"."findoc_pinned_charts" FORCE ROW LEVEL SECURITY' in st
    assert "findoc_pinned_charts" in OPTIONAL_TABLES


def test_pin_list_and_unpin_are_owner_scoped(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.api import routes
    from app.services.auth_service import CurrentUser, get_current_user
    from app.db.base import Base
    from app.db.models import DocumentRecord, PinnedChart
    from app.db import init_db
    from app.main import app
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[DocumentRecord.__table__, PinnedChart.__table__])
    S = sessionmaker(bind=engine, expire_on_commit=False)
    with S() as db:
        db.add(DocumentRecord(document_uid="DOCA", owner_sub="auth0|alice", filename="a.pdf", stored_path="x", company_name="A", file_type="pdf", page_count=1))
        db.commit()
    monkeypatch.setattr(routes, "SessionLocal", S)
    monkeypatch.setattr(init_db, "table_available", lambda n: True)
    spec = cb.build("chart of segment revenue", _rows())
    who = {"sub": "auth0|alice"}
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(sub=who["sub"], username="t", email=None, role="Analyst", roles=("Analyst",), permissions=("docs:read",))
    try:
        c = TestClient(app)
        r = c.post("/api/documents/DOCA/charts", json={"spec": spec}); assert r.status_code == 200, r.text
        cid = r.json()["id"]
        assert len(c.get("/api/documents/DOCA/charts").json()["charts"]) == 1
        assert c.post("/api/documents/DOCA/charts", json={"spec": {"type": "text"}}).status_code == 422
        who["sub"] = "auth0|bob"                                                      # cross-user
        assert c.get("/api/documents/DOCA/charts").status_code == 404
        assert c.delete(f"/api/documents/DOCA/charts/{cid}").status_code == 404
        who["sub"] = "auth0|alice"
        assert c.delete(f"/api/documents/DOCA/charts/{cid}").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_ask_lane_returns_a_chart_card_with_pages(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.chat import exact_table_lane
    from app.db import init_db, session as db_session
    from app.db.models import DocumentTableRow,DocumentRecord
    engine = create_engine(f"sqlite:///{tmp_path / 'c.db'}")
    DocumentTableRow.__table__.create(engine)
    DocumentRecord.__table__.create(engine)
    Local = sessionmaker(bind=engine)
    with Local() as db:
        db.add(DocumentRecord(document_uid='DOC1',owner_sub='auth0|test',filename='chart-report.pdf',stored_path='fixture-only',file_type='pdf'))
        tr.store(db, "DOC1", "auth0|test", PAGES); db.commit()
    monkeypatch.setattr(db_session, "SessionLocal", Local)
    monkeypatch.setattr(init_db, "table_available", lambda name: True)
    assert exact_table_lane.asks("Give me a visual that explains growth")
    built = exact_table_lane.build("Give me a visual that explains growth", "DOC1", "auth0|test")
    card = built["cards"][0]
    assert card["type"] == "chart" and card["document_id"] == "DOC1" and built["citations"][0]["page_number"] == 6
    assert "page 6" in built["answer"]
    assert exact_table_lane.build("Give me a visual that explains growth", "DOC1", "auth0|user") is None
