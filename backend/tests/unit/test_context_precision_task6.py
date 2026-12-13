"""Offline score filtering: no reference labels or document facts in selection."""
from app.core.settings import settings
from app.services.retrieval.fusion import Retrieved, precise


def passage(uid, page, score, text):
    return Retrieved(uid, text, score, 'fixture.pdf', page, 'fixture', None, 'narrative', 'fixture')


def test_relative_cutoff_keeps_best_and_all_strong_distinct_pages(monkeypatch):
    monkeypatch.setattr(settings, 'retrieval_min_relative_score', 0.97)
    rows = [passage(str(i), i, score, text) for i, (score, text) in enumerate([
        (1.0, 'alpha governing threshold'), (.995, 'beta retention records'),
        (.99, 'gamma review procedures'), (.98, 'delta disclosure rules'),
        (.7, 'unrelated background information')])]
    assert precise(rows, 4) == rows[:4]
    assert precise([rows[0], rows[-1]], 4) == rows[:1]
    assert precise([], 4) == []


def test_near_duplicates_removed_without_dropping_different_page_content(monkeypatch):
    monkeypatch.setattr(settings, 'retrieval_min_relative_score', .97)
    monkeypatch.setattr(settings, 'retrieval_dedupe_similarity', .9)
    a = passage('a', 1, 1, 'alpha beta gamma delta epsilon zeta eta theta iota kappa')
    b = passage('b', 1, .999, a.text + ' lambda')
    c = passage('c', 2, .99, 'independent required evidence retained')
    assert precise([a, b, c], 4) == [a, c]


def test_capstone_retrieval_preserves_evidence_and_keeps_required_rule_fallback():
    # AST verifies both call sites without initializing DB, telemetry or models.
    import ast
    from pathlib import Path
    tree = ast.parse((Path(__file__).parents[2] / 'app/services/capstone_service.py').read_text(encoding='utf-8'))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == 'retrieve']
    cutoff = [kw.value.value for n in calls for kw in n.keywords if kw.arg == 'apply_cutoff']
    assert cutoff == [False, False]  # ranked evidence and rule fallback both survive unfiltered
    assert any(kw.arg == 'top_k' and isinstance(kw.value, ast.Constant) and kw.value.value == 1
               for n in calls for kw in n.keywords)  # governing-rule fallback is retained


def test_saved_judge_without_scores_does_not_invent_after_metrics():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).parents[3] / 'scripts/evaluation/context_precision_offline.py'
    spec = importlib.util.spec_from_file_location('context_precision_offline', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.summarize([{'references': ['a'], 'composer': ['a', 'b'], 'cited': ['a']}])
    assert result['before']['context_precision'] == .5
    assert result['before']['citation_recall'] == 1
    assert result['after']['context_precision'] is None
    assert result['possible_subset_bounds_not_prediction']['context_precision'] == [0, 1]
