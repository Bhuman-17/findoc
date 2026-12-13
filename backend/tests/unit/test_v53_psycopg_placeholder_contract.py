from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_ownership_query_parameterizes_like_pattern_for_psycopg3():
    source = (ROOT / "scripts" / "maintenance" / "bootstrap.py").read_text(encoding="utf-8")
    # Psycopg3 treats every literal % in parameterized SQL as a placeholder marker.
    # The LIKE pattern must therefore be passed as a bind parameter instead of
    # embedding "findoc_%" directly in the SQL text.
    assert "c.relname LIKE %s" in source
    assert '("findoc_%", settings.vector_table' in source
    assert "c.relname LIKE 'findoc_%'" not in source


def test_ownership_repair_remains_scoped_to_findoc_objects():
    source = (ROOT / "scripts" / "maintenance" / "bootstrap.py").read_text(encoding="utf-8")
    assert "REASSIGN OWNED" not in source
    assert "GRANT ALL PRIVILEGES ON ALL TABLES" not in source
