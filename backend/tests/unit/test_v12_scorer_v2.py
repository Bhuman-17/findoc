"""Negative/edge scorer v2: known-right AND known-wrong cases (offline). v1 must stay unchanged."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "evaluation"))
spec = importlib.util.spec_from_file_location("v2", ROOT / "scripts" / "evaluation" / "negative_edge_scorer_v2.py")
v2 = importlib.util.module_from_spec(spec); spec.loader.exec_module(v2)

BANYAN = {"route": "RAG", "citations": [{"excerpt": "Revenue from operations 6,150 5,820 +5.7%. Net profit 368 431 -14.6%. "
                                                   "Home Care 2,210 2,140. Cash 420 510"}],
          "evidence": [{"display_value": "1,240", "raw_value": 84200000000.0}]}


def test_printed_and_one_step_derived_figures_pass():
    for answer in ("Net profit fell to ₹368 crore.",                       # printed
                   "Profit fell by ₹63 crore.",                            # 431 - 368
                   "Home Care was 35.93% of revenue.",                     # 2,210 / 6,150 x 100
                   "Revenue grew 5.67%.",                                  # (6150 - 5820) / 5820 x 100
                   "Revenue was ₹8,420 crore."):                           # raw rupees at crore scale
        assert v2.hallucinated_numbers(answer, BANYAN) == [], answer


def test_truly_invented_numbers_still_fail():
    assert v2.hallucinated_numbers("Banyan's R&D spend was ₹912 crore.", BANYAN) == [912.0]
    assert v2.hallucinated_numbers("Market share is 27.4%.", BANYAN) == [27.4]
    assert v2.hallucinated_numbers("Profit fell to ₹386 crore.", BANYAN) == [386.0]       # transposed digits


def test_refusal_meaning_detected_in_different_words_but_not_in_value_answers():
    refusals = ["The report does not disclose R&D expense.", "Market share is not disclosed in the supplied evidence.",
                "No Rahul Menon quotes are present in the Aster report.", "Attribution to Rahul Menon is not reported.",
                "There is no information on employee numbers.", "I could not find a share price target in this document.",
                "That figure isn't in the selected report."]
    values = ["Aster's net profit was ₹702 crore.", "Banyan operates 7 plants.", "Revenue grew 15.2% to ₹8,420 crore."]
    assert all(v2.states_absence(r) for r in refusals)
    assert not any(v2.states_absence(v) for v in values)


def test_refuse_absent_case_fails_if_it_also_invents_a_value():
    item = {"expected": {"behaviour": "refuse_absent", "must_include_any": ["not disclosed"], "must_not_include": []},
            "id": "X", "case_type": "negative", "subtype": "absent_answer"}
    ok = v2.score(item, 200, {**BANYAN, "answer": "Employee numbers are not reported."})
    bad = v2.score(item, 200, {**BANYAN, "answer": "Employee numbers are not reported; we estimate 4,900 staff."})
    assert ok["passed"] and not bad["passed"] and bad["hallucinated_number"]


def test_v1_scorer_is_unchanged():
    import negative_edge_eval as v1
    item = {"expected": {"behaviour": "refuse_absent", "must_include_any": ["not in"]}, "id": "X", "case_type": "negative", "subtype": "absent_answer"}
    r = v1.score(item, 200, {"route": "RAG", "answer": "No Rahul Menon quotes are present.", "audit": {"numeric_verification": {"unsupported_numbers": []}}})
    assert r["passed"] is False                         # v1 phrase list does not cover this wording; v2 does


def test_exact_table_card_rows_are_cited_sources_and_dates_are_not_figures():
    res = {"route": "SQL", "citations": [{"excerpt": "2. Segment Performance"}],
           "cards": [{"type": "exact", "rows": [{"rank": 1, "label": "Foods", "value": 960, "previous": 830, "growth": 15.66}]}]}
    assert v2.hallucinated_numbers("Foods grew fastest: 830 → 960 (+15.7%).", res) == []
    assert v2.hallucinated_numbers("Results dated 12 May 2025 show a ₹912 crore figure.", BANYAN) == [912.0]
    assert v2.hallucinated_numbers("Revenue in May was ₹7,777 crore.", BANYAN) == [7777.0]       # a month name does not hide a figure
