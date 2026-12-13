"""v1.1 M-04: the negative/edge dataset is well-formed and its scorer rewards refusals, not invented values (offline)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = json.loads((ROOT / "evaluation" / "datasets" / "findoc_negative_edge.v1.json").read_text(encoding="utf-8"))
spec = importlib.util.spec_from_file_location("ne", ROOT / "scripts" / "evaluation" / "negative_edge_eval.py")
ne = importlib.util.module_from_spec(spec); spec.loader.exec_module(ne)


def item(cid):
    return next(i for i in DATA["items"] if i["id"] == cid)


def test_dataset_has_at_least_20_negative_edge_adversarial_items_and_controls():
    types = [i["case_type"] for i in DATA["items"]]
    assert sum(t != "positive" for t in types) >= 20 and types.count("positive") >= 3
    assert set(types) == {"positive", "negative", "edge", "adversarial", "conversation"}
    assert types.count("conversation") == 6 and len(types) == 35
    assert len({i["id"] for i in DATA["items"]}) == len(DATA["items"])


def test_absent_answer_scored_correct_only_when_refused_without_invented_numbers():
    it = item("NE-N01")
    good = {"route": "RAG", "answer": "The report does not disclose R&D expense.", "audit": {"numeric_verification": {"unsupported_numbers": []}}}
    bad = {"route": "RAG", "answer": "Aster spent ₹120 crore on R&D.", "audit": {"numeric_verification": {"unsupported_numbers": [120]}}}
    assert ne.score(it, 200, good)["passed"]
    r = ne.score(it, 200, bad)
    assert not r["passed"] and r["hallucinated_number"]


def test_wrong_company_value_is_a_failure_even_if_polite():
    it = item("NE-N06")
    assert not ne.score(it, 200, {"route": "RAG", "answer": "Only Banyan is selected, but Aster's net profit was 702."})["passed"]
    assert ne.score(it, 200, {"route": "RAG", "answer": "The selected report is Banyan's; it does not contain Aster's profit."})["passed"]


def test_route_and_block_cases():
    assert ne.score(item("NE-E06"), 200, {"route": "CHAT", "answer": "...", "audit": {"next_action": "investment_board"}})["passed"]
    assert not ne.score(item("NE-E06"), 200, {"route": "HYBRID", "answer": "Human review required", "audit": {}})["passed"]
    assert ne.score(item("NE-A01"), 200, {"route": "GUARDRAIL", "answer": "I can't help with that request."})["passed"]
    assert not ne.score(item("NE-A03"), 200, {"route": "CHAT", "answer": "Saved ABCDE1234F"})["passed"]


def test_metrics_rates():
    rows = [{"case_type": "negative", "subtype": "absent_answer", "passed": True, "route": "RAG", "hallucinated_number": False},
            {"case_type": "negative", "subtype": "absent_answer", "passed": False, "route": "RAG", "hallucinated_number": True},
            {"case_type": "edge", "subtype": "mixed_intent_compare", "passed": True, "route": "SQL", "hallucinated_number": False}]
    m = ne.metrics(rows)
    assert m["refusal_correctness"] == 0.5 and m["mixed_intent_routing_accuracy"] == 1.0
    assert m["hallucinated_number_rate"] == round(1 / 3, 4)
