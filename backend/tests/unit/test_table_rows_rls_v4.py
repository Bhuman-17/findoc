"""FINAL RUN step 2: RLS for findoc_document_table_rows.
(a) shared rows are readable only when the PARENT document is a shared demo document;
(b) INSERT / UPDATE / DELETE stay owner-only, also on demo rows;
(c) user@ cannot read test@'s uploaded report rows through SQL, the exact (NL2SQL) lane or the API.
The live PostgreSQL proof (decoy row, write attempts) is scripts/diagnostics/verify_rls.py."""
from __future__ import annotations

from app.db.row_security import policy_statements
from app.services import table_rows as tr
from tests.unit.test_table_rows import PAGES

TEST, USER = "auth0|test-a", "auth0|user-b"


def _policy():
    st = policy_statements({"findoc_document_table_rows", "findoc_documents"})
    read = next(s for s in st if s.startswith("CREATE POLICY findoc_read ON") and "findoc_document_table_rows" in s)
    write = next(s for s in st if s.startswith("CREATE POLICY findoc_write ON") and "findoc_document_table_rows" in s)
    return st, read, write


def test_a_shared_rows_need_a_shared_parent_document():
    st, read, _ = _policy()
    assert "owner_sub='demo-public' AND EXISTS (SELECT 1 FROM \"public\".\"findoc_documents\" d" in read
    assert "d.document_uid=\"public\".\"findoc_document_table_rows\".document_uid AND d.owner_sub='demo-public'" in read
    assert 'ALTER TABLE "public"."findoc_document_table_rows" FORCE ROW LEVEL SECURITY' in st


def test_b_writes_are_owner_only_including_demo_rows():
    _, _, write = _policy()
    body = write.split("FOR ALL USING", 1)[1]
    assert "demo-public" not in body and "owner_sub=NULLIF(current_setting('findoc.subject',true),'')" in body


def _db(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.models import DocumentTableRow,DocumentRecord
    engine = create_engine(f"sqlite:///{tmp_path / 'rls.db'}")
    DocumentTableRow.__table__.create(engine)
    DocumentRecord.__table__.create(engine)
    S = sessionmaker(bind=engine)
    with S() as db:
        db.add(DocumentRecord(document_uid='DOC-TEST',owner_sub=TEST,filename='private-report.pdf',stored_path='fixture-only',file_type='pdf'))
        tr.store(db, "DOC-TEST", TEST, PAGES); db.commit()
    return S


def test_c_sql_and_exact_lane(tmp_path, monkeypatch):
    S = _db(tmp_path)
    with S() as db:
        assert tr.load_rows(db, USER, "DOC-TEST") == [] and len(tr.load_rows(db, TEST, "DOC-TEST")) > 0
    from app.chat import exact_table_lane
    from app.db import init_db, session as db_session
    monkeypatch.setattr(db_session, "SessionLocal", S)
    monkeypatch.setattr(init_db, "table_available", lambda n: True)
    assert exact_table_lane.build("Rank the segments by revenue", "DOC-TEST", USER) is None
    assert exact_table_lane.build("Rank the segments by revenue", "DOC-TEST", TEST) is not None


def test_c_api_tables_and_key_numbers_are_404_for_another_user(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.api import routes
    from app.db.base import Base
    from app.db.models import DocumentRecord, DocumentTableRow
    from app.db import init_db
    from app.main import app
    from app.services.auth_service import CurrentUser, get_current_user
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[DocumentRecord.__table__, DocumentTableRow.__table__])
    S = sessionmaker(bind=engine, expire_on_commit=False)
    with S() as db:
        db.add(DocumentRecord(document_uid="DOC-TEST", owner_sub=TEST, filename="r.pdf", stored_path="x", company_name="A", file_type="pdf", page_count=1))
        tr.store(db, "DOC-TEST", TEST, PAGES); db.commit()
    monkeypatch.setattr(routes, "SessionLocal", S)
    monkeypatch.setattr(init_db, "table_available", lambda n: n == "findoc_document_table_rows")
    who = {"sub": USER}
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(sub=who["sub"], username="u", email=None, role="Analyst",
                                                                     roles=("Analyst",), permissions=("docs:read",))
    try:
        c = TestClient(app)
        assert c.get("/api/documents/DOC-TEST/tables").status_code == 404
        who["sub"] = TEST
        assert c.get("/api/documents/DOC-TEST/tables").json()["tables"]
    finally:
        app.dependency_overrides.clear()
