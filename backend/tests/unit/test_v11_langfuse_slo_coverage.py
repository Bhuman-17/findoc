"""Langfuse SLO coverage publisher: per-item and run-level scores follow the original runner formulas (offline)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("cov", ROOT / "scripts" / "evaluation" / "langfuse_slo_coverage.py")
cov = importlib.util.module_from_spec(spec); spec.loader.exec_module(cov)


def _row(cid, *, risk="Standard", sql=False, refs=False, esc=False, ok=True, handoff=False):
    checks = {"routing": ok, "sql_reference_rows": ok, "expected_policy_pages": ok, "citation_ids_in_answer": ok, "escalation": ok}
    return {"case": {"id": cid, "risk_level": risk, "reference_sql": "SELECT 1" if sql else None, "references": [1] if refs else [],
                     "expected_escalation": esc},
            "output": {"route": "SQL", "answer": "x", "handoff": {"required": handoff}},
            "evaluation": {"status": "PASS" if ok else "FAIL", "failures": [] if ok else ["x"], "checks": checks}}


def test_capstone_scores_only_where_the_case_defines_them():
    rows = [_row("S1", sql=True), _row("P1", refs=True), _row("E1", risk="High", esc=True, handoff=True)] + [_row(f"X{i}") for i in range(47)]
    items, per, run = cov.capstone({"results": rows})
    assert set(per["S1"]["scores"]) == {"pass", "route_correct", "risk_tier_correct", "sql_correct"}
    assert "escalation_recall" in per["E1"]["scores"] and per["E1"]["scores"]["critical_misclassification"] == 0.0
    assert run["accuracy"] == 1.0 and run["critical_misclassification"] == 0.0 and run["escalation_recall"] == 1.0


def test_security_violations_count_failing_tests(tmp_path):
    xml = tmp_path / "j.xml"
    xml.write_text('<testsuite><testcase classname="m" name="a"/><testcase classname="m" name="b"><failure/></testcase>'
                   '<testcase classname="m" name="c"><skipped/></testcase></testsuite>', encoding="utf-8")
    items, per, run = cov.security(xml)
    assert run["unauthorized_data_access_violations"] == 1.0 and per["m::c"]["scores"] == {} and len(items) == 3


def test_item_ids_are_stable():
    assert cov.item_id("findoc-capstone-50", "P01") == cov.item_id("findoc-capstone-50", "P01") != cov.item_id("findoc-capstone-50", "P02")
