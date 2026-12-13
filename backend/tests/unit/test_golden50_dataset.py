import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = json.loads((ROOT / "evaluation/datasets/findoc_golden_50.v2.json").read_text(encoding="utf-8"))
ITEMS = DATA["items"]


def test_fifty_unique_items_cover_every_tab():
    assert len(ITEMS) == 50
    assert len({c["id"] for c in ITEMS}) == 50
    tabs = {c["tab"].split(" (")[0] for c in ITEMS}
    assert {"Ask FinDoc", "Markets & news", "Compare reports", "Portfolio", "Investment Board"} <= tabs


def test_followups_point_to_earlier_cases():
    order = [c["id"] for c in ITEMS]
    for case in ITEMS:
        if case.get("after"):
            assert order.index(case["after"]) < order.index(case["id"])


def test_every_case_has_reference_and_route():
    # "any": the route is not part of the expectation (golden50_live.py skips the route check).
    routes = {"general", "research", "documents", "board", "fast_lane", "guardrail", "calculator", "any"}
    for case in ITEMS:
        assert case["expected"]["route"] in routes, case["id"]
        assert case["expected"]["reference_answer"], case["id"]


def test_every_test_change_is_recorded_with_evidence():
    """MASTER RUN 3: a golden expectation changes only with evidence, listed in the dataset."""
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[3] / "evaluation/datasets/findoc_golden_50.v2.json").read_text(encoding="utf-8"))
    changes = {c["id"]: c for c in data.get("test_changes_master_run3", [])}
    assert set(changes) == {"X01", "P02", "all (must_not_include)"} and all(len(c["evidence"]) > 80 for c in changes.values())
    runner = (Path(__file__).resolve().parents[3] / "scripts/evaluation/golden50_live.py").read_text(encoding="utf-8")
    assert "m in answer if m.isupper()" in runner          # audit labels are matched as written
    by_id = {c["id"]: c for c in data["items"]}
    assert by_id["X01"]["expected"]["route"] == "general" and by_id["P02"]["expected"]["route"] == "any"


def test_calculator_references_are_correct():
    numeric = {c["id"]: c["expected"]["numeric_answer"]["value"] for c in ITEMS if c["expected"]["numeric_answer"]}
    sip = 10000 * ((1.01 ** 120 - 1) / 0.01) * 1.01
    r = 0.09 / 12
    emi = 2_000_000 * r * (1 + r) ** 240 / ((1 + r) ** 240 - 1)
    assert math.isclose(numeric["K01"], sip, rel_tol=1e-4)
    assert math.isclose(numeric["K02"], emi, rel_tol=1e-4)
    assert math.isclose(numeric["K03"], (2 ** 0.2 - 1) * 100, rel_tol=1e-3)
    assert math.isclose(numeric["K04"], 500000 * (1 + 0.07 / 4) ** 12, rel_tol=1e-5)
