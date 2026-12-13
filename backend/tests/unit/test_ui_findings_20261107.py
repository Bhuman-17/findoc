"""Regressions for UI findings from the 2026-11-07 live authenticated run."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKSPACE = (ROOT / 'frontend/src/app/WorkspaceApp.jsx').read_text(encoding='utf-8')
FINANCIAL = (ROOT / 'backend/app/services/document_financial_service.py').read_text(encoding='utf-8')


def test_upload_dialog_describes_owner_bound_workspace_not_a_shared_one():
    assert 'shared financial workspace' not in WORKSPACE
    assert 'your private financial workspace' in WORKSPACE


def test_escape_closes_the_ingest_dialog():
    effect = re.search(r"if \(!showUpload\) return undefined;.*?\}, \[showUpload\]\);", WORKSPACE, re.S)
    assert effect and "event.key === 'Escape'" in effect.group(0) and 'setShowUpload(false)' in effect.group(0)
    assert 'removeEventListener' in effect.group(0)


def test_evidence_labels_never_expose_internal_table_names():
    for label in re.findall(r"['\"]source['\"]\s*:\s*(f?['\"][^'\"]*['\"])", FINANCIAL):
        assert 'findoc_' not in label, label
