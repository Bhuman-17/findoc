"""A least-privilege production runtime must start without running DDL."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.db import init_db
from app.db.base import Base


def engine(with_tables):
    e = create_engine('sqlite://', poolclass=StaticPool)
    if with_tables:
        Base.metadata.create_all(e)
    return e


def forbid_ddl():
    raise AssertionError('production startup must not run create_app_tables()/ALTER TABLE')


def test_production_with_migrated_schema_starts_without_ddl(monkeypatch):
    monkeypatch.setattr(init_db, 'engine', engine(True))
    monkeypatch.setattr(init_db, 'create_app_tables', forbid_ddl)
    init_db.prepare_schema(' Production ')


def test_production_with_missing_tables_fails_closed_and_names_the_migrator(monkeypatch):
    monkeypatch.setattr(init_db, 'engine', engine(False))
    monkeypatch.setattr(init_db, 'create_app_tables', forbid_ddl)
    with pytest.raises(RuntimeError, match='privileged migration identity'):
        init_db.prepare_schema('production')


def test_development_keeps_automatic_local_schema_setup(monkeypatch):
    calls = []
    monkeypatch.setattr(init_db, 'create_app_tables', lambda: calls.append(1))
    init_db.prepare_schema('development')
    assert calls == [1]


def test_application_lifespan_uses_prepare_schema_not_direct_ddl():
    from pathlib import Path
    source = (Path(init_db.__file__).parents[1] / 'main.py').read_text(encoding='utf-8')
    lifespan = source[source.index('async def lifespan'):source.index('yield', source.index('async def lifespan'))]
    assert 'prepare_schema(settings.app_env)' in lifespan and 'create_app_tables()' not in lifespan
