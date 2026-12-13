from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_linked_sequences_are_not_forced_to_change_owner():
    source = (ROOT / "scripts" / "maintenance" / "bootstrap.py").read_text(encoding="utf-8")
    assert "linked_to_table" in source
    assert "GRANT USAGE, SELECT, UPDATE ON SEQUENCE" in source
    assert "if owner != settings.db_user and not linked_to_table" in source
    assert "c.relkind IN ('r','p','v','m')" in source


def test_prepare_only_creates_app_tables_before_exit():
    source = (ROOT / "scripts" / "maintenance" / "bootstrap.py").read_text(encoding="utf-8")
    main = source[source.index("def main() -> None:"):]
    assert main.index("create_app_tables()") < main.index("if args.prepare_only")


def test_setup_does_not_block_ui_on_optional_demo_ingestion_failure():
    source = (ROOT / "scripts/runtime/setup.ps1").read_text(encoding="utf-8")
    assert "$bootstrapOk = $true" in source
    assert "Optional demo ingestion/indexing did not complete" in source
    assert "Assert-NativeSuccess 'FinDoc bootstrap'" not in source


def test_frontend_starts_before_backend_readiness_wait():
    source = (ROOT / "findoc.ps1").read_text(encoding="utf-8")
    assert source.index("Start-Terminal 'FinDoc Frontend'") < source.index("Waiting for FastAPI backend")
    assert "The frontend remains open" in source


def test_frontend_auth_mode_follows_backend_local_mode():
    source = (ROOT / "frontend" / "src" / "main.jsx").read_text(encoding="utf-8")
    importer = (ROOT / "scripts" / "maintenance" / "import_existing_env.py").read_text(encoding="utf-8")
    assert "VITE_AUTH_MODE" in source
    assert "backend_auth_mode" in importer
    assert 'front_current["VITE_AUTH_MODE"]' in importer
