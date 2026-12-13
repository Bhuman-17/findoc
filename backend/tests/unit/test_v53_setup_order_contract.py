from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_config_migration_happens_before_database_prepare():
    source = (ROOT / "scripts/runtime/setup.ps1").read_text(encoding="utf-8")
    import_pos = source.index("Reusing existing FinDoc configuration when available")
    db_pos = source.index("Preparing dedicated UTF-8 FinDoc database")
    assert import_pos < db_pos
