"""Docs sync ignores CRLF/LF differences but still protects real manual mirror edits (offline, tmp dir)."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "maintenance" / "sync_production_docs.py"


@pytest.fixture
def sync(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("sync_production_docs_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    canon = tmp_path / "Production Docs" / "docs"
    canon.mkdir(parents=True)
    (canon / "GUIDE.md").write_bytes(b"# Guide\n\nLine one.\nLine two.\n")
    (canon / "flow.mmd").write_bytes(b"graph TD\n  A-->B\n")
    (canon / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n binary")
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "CANON", canon)
    monkeypatch.setattr(mod, "STATE", tmp_path / "Production Docs" / "sync-manifest.json")
    monkeypatch.setattr(mod, "ALIASES", {})
    mod.synchronize()
    return mod


def _crlf(path):
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))


def test_crlf_checkout_of_mirrors_is_not_an_edit(sync, tmp_path):
    for name in ("GUIDE.md", "flow.mmd"):
        _crlf(tmp_path / "docs" / name)
    assert sync.drift() == []
    assert sync.synchronize() == []          # no conflict, nothing rewritten
    sync.assert_synchronized()


def test_crlf_canonical_produces_the_same_mirror(sync, tmp_path):
    _crlf(tmp_path / "Production Docs" / "docs" / "GUIDE.md")
    assert sync.synchronize() == []
    assert b"\r\n" not in sync.expected_mirrors()[tmp_path / "docs" / "GUIDE.md"]


def test_real_manual_mirror_edit_is_still_protected(sync, tmp_path):
    mirror = tmp_path / "docs" / "GUIDE.md"
    mirror.write_bytes(mirror.read_bytes() + b"\nmanual edit\n")
    with pytest.raises(RuntimeError, match="Manual mirror edits preserved"):
        sync.synchronize()


def test_canonical_change_updates_the_mirror(sync, tmp_path):
    (tmp_path / "Production Docs" / "docs" / "GUIDE.md").write_bytes(b"# Guide\n\nNew text.\n")
    assert sync.synchronize() == ["docs/GUIDE.md"]
    assert b"New text." in (tmp_path / "docs" / "GUIDE.md").read_bytes()


def test_binary_files_are_compared_byte_for_byte(sync):
    assert sync.normalized("a.png", b"x\r\n") == b"x\r\n"
    assert sync.normalized("a.md", b"x\r\n") == b"x\n"
    assert sync.digest(b"x\r\n", "a.md") == sync.digest(b"x\n", "a.md")
