"""Offline tests for the Langfuse v4 experiment replay; no real client, no model calls."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import langfuse_experiments_v4 as v4
from test_langfuse_dataset_runs import fixtures
import langfuse_dataset_runs as replay


def item(case, uid):
    return SimpleNamespace(id=uid, metadata={"case_id": case}, dataset_id="d")


class Fake:
    def __init__(self, plans, duplicate_golden=True):
        self.runs, self.flushed, self.sets = [], False, {}
        for dataset, entries in plans:
            ids = [e[0] for e in entries]
            items = [item(c, f"{dataset}:{c}") for c in ids]
            if duplicate_golden and dataset == "findoc-golden-50-v2":
                items += [item(c, f"uuid-{c}") for c in ids]       # same case uploaded twice
            self.sets[dataset] = SimpleNamespace(items=items)

    def get_dataset(self, name):
        return self.sets[name]

    def run_experiment(self, **kw):
        results = []
        for it in kw["data"]:
            out = kw["task"](item=it)
            results.append((it, out, kw["evaluators"][0](input=None, output=out)))
        self.runs.append((kw, results, kw["run_evaluators"][0](item_results=results)))

    def flush(self):
        self.flushed = True


def test_replays_saved_scores_with_requested_names_and_one_item_per_case():
    plans = replay.prepare(*fixtures())
    fake = Fake(plans)
    assert v4.publish(fake, plans, {d: v4.averages(e) for d, e in plans}) == {
        "findoc-golden-50-v2": 50, "findoc-slo-judge-50": 50, "findoc-slo-heldout-10": 10}
    names = [kw["name"] for kw, *_ in fake.runs]
    assert names == ["v1.0-azure-golden-50-v2", "v1.0-azure-slo-judge-50", "v1.0-azure-slo-heldout-10"]
    golden_items = [it.id for it, *_ in fake.runs[0][1]]
    assert all(i.startswith("uuid-") for i in golden_items)        # original item preferred over the duplicate
    judge_scores = {e.name: e.value for e in fake.runs[1][1][0][2]}
    assert judge_scores == {"faithfulness": .8, "answer_relevance": 1.0, "judge_score": .9,
                            "context_precision": .5, "context_recall": .5}
    assert fake.runs[1][1][0][1]["answer"] == "saved answer"
    meta = fake.runs[1][0]["metadata"]
    assert meta["provider"] == "azure-foundry" and meta["model"] == "gpt-5-mini" and meta["commit"] == "585777d"
    assert all(isinstance(v, str) for v in meta.values())
    assert {e.name for e in fake.runs[0][2]} == {"avg_pass", "avg_latency_s", "avg_route_correct"}
    assert fake.flushed


def test_missing_item_is_an_error_not_a_silent_skip():
    plans = replay.prepare(*fixtures())
    fake = Fake(plans, duplicate_golden=False)
    fake.sets["findoc-slo-heldout-10"].items.pop()
    try:
        v4.publish(fake, plans, {d: v4.averages(e) for d, e in plans})
    except ValueError as exc:
        assert "missing" in str(exc)
    else:
        raise AssertionError("expected ValueError")
