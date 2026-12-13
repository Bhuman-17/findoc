"""Saved reports must never silently spend another live-judge budget."""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace


def test_saved_heldout_report_makes_no_live_calls(monkeypatch, tmp_path):
    path = Path(__file__).parents[3] / 'scripts/evaluation/slo_report.py'
    monkeypatch.syspath_prepend(str(path.parent))
    spec = importlib.util.spec_from_file_location('slo_report_reuse_fixture', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    saved = tmp_path / 'saved'
    saved.mkdir()
    row = {'faithfulness': .9, 'relevance': .9, 'references': ['source'],
           'composer': ['source'], 'cited': ['source']}
    for split in ('dev', 'heldout'):
        (saved / f'judge_cases.{split}.json').write_text(json.dumps([row]), encoding='utf-8')
    (tmp_path / '.findoc/qa').mkdir(parents=True)
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    monkeypatch.setattr(module, 'OUT', tmp_path / 'report.md')
    monkeypatch.setattr(module, 'offline', lambda: {})
    def refuse(*args, **kwargs):
        raise AssertionError('Saved-result report attempted a paid call')
    monkeypatch.setattr(module, 'live_judge', refuse)
    monkeypatch.setitem(sys.modules, 'slo_json', SimpleNamespace(write_json=lambda *a: {'met': 5, 'total': 16}))
    monkeypatch.setattr(sys, 'argv', ['slo_report', '--reuse-live', str(saved), '--heldout'])
    module.main()
    assert 'Held-out judge cases' in module.OUT.read_text(encoding='utf-8')
    values = json.loads((tmp_path / '.findoc/qa/slo_values.json').read_text(encoding='utf-8'))
    assert values['faithfulness'] == .9
    assert values['context_precision'] == 1.0
