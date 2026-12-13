"""v1.1 M-03/M-08: SLO targets live in evaluation/slo_config.yaml; changing a target flips status without code."""
import copy
import json
from pathlib import Path

from app.services import slo_config

ROOT = Path(__file__).resolve().parents[3]
_ALL = json.loads((ROOT / "backend" / "app" / "data" / "slo_report.json").read_text(encoding="utf-8"))
# These tests pin the 15 Nov 14:33 UTC run (15/16 on Azure); newer runs are added in front of it.
REPORT = {**_ALL, "runs": [r for r in _ALL["runs"] if r["id"] == "2026-11-15T14:33:01Z"]}


def _row(data, key):
    return next(r for r in data["runs"][0]["slos"] if r["key"] == key)


def test_config_has_every_slo_with_target_definition_method_dataset_and_justification():
    cfg = slo_config.load()
    assert cfg and cfg["version"]
    keys = [s["key"] for s in cfg["slos"]]
    assert len(keys) == len(set(keys)) == 19
    stored = {r["key"] for r in REPORT["runs"][0]["slos"]}
    assert stored <= set(keys)                                    # the 16 measured SLOs are all configured
    for s in cfg["slos"]:
        for field in ("label", "definition", "how_measured", "datasets", "operator", "target", "kind", "justification", "langfuse_score"):
            assert s.get(field) not in (None, "", []), (s["key"], field)
        assert s["operator"] in (">=", "<=", "<", "==")


def test_current_config_reproduces_the_stored_15_of_16():
    data = slo_config.evaluate(REPORT)
    run = data["runs"][0]
    measured = [r for r in run["slos"] if r["status"] != "not_measured"]
    assert len(measured) == 16 and sum(r["status"] == "met" for r in measured) == 15
    assert _row(data, "context_precision")["status"] == "close"
    assert data["config"]["path"] == "evaluation/slo_config.yaml"
    assert {r["key"] for r in run["slos"] if r["status"] == "not_measured"} == {
        "refusal_correctness", "hallucinated_number_rate", "mixed_intent_routing_accuracy"}


def test_changing_a_target_flips_status_without_code_changes():
    cfg = copy.deepcopy(slo_config.load())
    assert _row(slo_config.evaluate(REPORT, cfg), "faithfulness")["status"] == "met"      # 0.830 vs 0.80
    next(s for s in cfg["slos"] if s["key"] == "faithfulness")["target"] = 0.90
    flipped = slo_config.evaluate(REPORT, cfg)
    assert _row(flipped, "faithfulness")["status"] == "missed" and _row(flipped, "faithfulness")["target"] == 0.90
    assert flipped["runs"][0]["met"] == 14
    next(s for s in cfg["slos"] if s["key"] == "context_precision")["target"] = 0.65
    assert _row(slo_config.evaluate(REPORT, cfg), "context_precision")["status"] == "met"


def test_preview_does_not_change_the_saved_config():
    before = (ROOT / "evaluation" / "slo_config.yaml").read_text(encoding="utf-8")
    preview = slo_config.evaluate(REPORT, preview={"faithfulness": 0.9})
    assert _row(preview, "faithfulness")["status"] == "missed" and "(preview)" in preview["config"]["version"]
    assert (ROOT / "evaluation" / "slo_config.yaml").read_text(encoding="utf-8") == before


def test_latency_parts_follow_config_targets():
    cfg = copy.deepcopy(slo_config.load())
    lat = next(s for s in cfg["slos"] if s["key"] == "latency")
    next(p for p in lat["parts"] if p["key"] == "research_p95_s")["target"] = 5.0
    assert _row(slo_config.evaluate(REPORT, cfg), "latency")["status"] == "missed"


def test_missing_config_falls_back_to_stored_targets(tmp_path):
    assert slo_config.load(tmp_path / "absent.yaml") is None
    data = slo_config.evaluate(REPORT, config={})
    assert data["runs"][0]["met"] == REPORT["runs"][0]["met"] and data["config"] is None
