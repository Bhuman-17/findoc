"""v1.1 M-04: evaluators must accept known-right and reject known-wrong answers (offline, no paid calls)."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "evaluation" / "evaluator_selftest.py"


def _module():
    spec = importlib.util.spec_from_file_location("evaluator_selftest", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_known_right_answer_is_accepted_and_every_known_wrong_rejected():
    out = _module().run()
    assert out["all_correct"], [c for c in out["cases"] if not c["correct"]]
    assert out["total"]["FP"] == 0 and out["total"]["FN"] == 0
    assert set(out["confusion"]) == {"numbers", "citation", "company", "absence"}


def test_sign_of_a_reported_decline_does_not_reject_the_figure():
    from app.services.guardrails import financial_guardrails as g
    assert g.verify_numbers("Net profit fell 14.6%.", [], ["Net profit 368 431 -14.6%"])["verified"]
    assert not g.verify_numbers("Net profit fell 41.6%.", [], ["Net profit 368 431 -14.6%"])["verified"]


def test_explicit_sign_must_match_the_source():
    from app.services.guardrails import financial_guardrails as g
    assert not g.verify_numbers("Net profit changed +14.6%.", [], ["Net profit 368 431 -14.6%"])["verified"]
    assert g.verify_numbers("Net profit changed -14.6%.", [], ["Net profit 368 431 -14.6%"])["verified"]
    assert g.verify_numbers("Revenue rose +5.7%.", [], ["Revenue 6,150 5,820 +5.7%"])["verified"]
