from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_bootstrap_prefers_superuser_and_repairs_findoc_ownership():
    source = (ROOT / "scripts" / "maintenance" / "bootstrap.py").read_text(encoding="utf-8")
    assert "rolsuper" in source
    assert "_repair_app_object_ownership" in source
    assert "c.relname LIKE %s" in source
    assert '("findoc_%", settings.vector_table' in source
    assert "OWNER TO" in source
    assert "GRANT USAGE, CREATE ON SCHEMA public" in source


def test_bootstrap_does_not_reassign_all_database_objects():
    source = (ROOT / "scripts" / "maintenance" / "bootstrap.py").read_text(encoding="utf-8")
    assert "REASSIGN OWNED" not in source
    assert "GRANT ALL PRIVILEGES ON ALL TABLES" not in source
