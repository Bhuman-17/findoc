"""Chunk RLS requires an existing owned parent document row.

PostgreSQL policy (row_security.py) allows a findoc_document_chunks INSERT only
when findoc_documents already holds that document_uid for the current owner.
There is no ORM foreign key, so the parent must be flushed explicitly first;
SQLAlchemy otherwise orders the unrelated tables chunks-before-documents.
Reproduced live on 2026-11-07: authenticated upload failed with
"new row violates row-level security policy for table findoc_document_chunks".
"""
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db import models  # noqa: F401
from app.services import ingestion_service


def test_parent_document_is_inserted_before_its_chunks(monkeypatch, tmp_path):
    engine = create_engine('sqlite://', poolclass=StaticPool)
    Base.metadata.create_all(engine)
    inserts = []

    @event.listens_for(engine, 'before_cursor_execute')
    def record(conn, cursor, statement, params, context, executemany):
        if statement.lstrip().upper().startswith('INSERT INTO'):
            inserts.append(statement.split()[2].strip('"'))

    meta = {'document_uid': 'doc-1', 'filename': 'r.pdf', 'company_name': 'Co', 'fiscal_year': 2025, 'page_count': 1}
    chunks = [{'chunk_uid': f'doc-1-{i}', 'document_uid': 'doc-1', 'chunk_text': 'Revenue 1.0', 'company_name': 'Co',
               'fiscal_year': 2025, 'page_number': 1, 'section': 'S', 'content_type': 'narrative',
               'source_filename': 'r.pdf', 'metadata_json': {}} for i in range(3)]
    monkeypatch.setattr(ingestion_service, 'SessionLocal', sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(ingestion_service, 'build_chunks', lambda *a, **k: (chunks, meta))
    import app.services.structured_extraction_service as structured
    monkeypatch.setattr(structured.structured_extractor, 'extract', lambda uid: {})
    path = tmp_path / 'r.pdf'; path.write_bytes(b'%PDF-1.4')

    ingestion_service.persist_chunks(Path(path), 'r.pdf', attempt_vector=False, owner_sub='owner-a')

    assert 'findoc_documents' in inserts and 'findoc_document_chunks' in inserts
    assert inserts.index('findoc_documents') < inserts.index('findoc_document_chunks'), inserts


def test_database_errors_never_include_bound_parameters():
    """Live 2026-11-07 log contained uploaded chunk text via SQLAlchemy error params."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from app.db import session
    assert session.engine.hide_parameters is True
    e = create_engine('sqlite://', hide_parameters=True)
    try:
        with e.connect() as c:
            c.execute(text('INSERT INTO missing_table VALUES (:secret)'), {'secret': 'PRIVATE-CHUNK-TEXT'})
    except DBAPIError as exc:
        assert 'PRIVATE-CHUNK-TEXT' not in str(exc)
    else:
        raise AssertionError('expected a database error')
