"""MASTER RUN 4, 2.8: the judge set — 50 dev + 10 held-out cases, references pinned to real policy pages, no overlap."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = json.loads((ROOT / "evaluation" / "datasets" / "judge_set.v2.json").read_text(encoding="utf-8"))


def test_sizes_and_splits():
    dev = [c for c in DATA["items"] if c["split"] == "dev"]
    held = [c for c in DATA["items"] if c["split"] == "heldout"]
    assert len(dev) == 50 and len(held) == 10
    assert sum(c.get("origin") == "capstone_50.v1" for c in dev) == 25


def test_every_case_has_a_pinned_page_with_its_text():
    for c in DATA["items"]:
        assert c["references"], c["id"]
        for r in c["references"]:
            assert r["document_id"].startswith("capstone-policy-") and r["physical_page"] >= 1 and len(r["source_excerpt"]) > 200


def test_questions_are_unique_and_heldout_is_disjoint():
    qs = [c["question"].strip().lower() for c in DATA["items"]]
    assert len(qs) == len(set(qs))
    ids = [c["id"] for c in DATA["items"]]
    assert len(ids) == len(set(ids))


def test_new_reference_answers_come_from_the_cited_page():
    import re
    for c in DATA["items"]:
        if c.get("origin") != "judge_set.v2":
            continue
        page = " ".join(c["references"][0]["source_excerpt"].split())
        nums = re.findall(r"\d+(?:\.\d+)?", c["reference_answer"])
        assert all(n in page for n in nums), (c["id"], [n for n in nums if n not in page])
        words = {w for w in re.findall(r"[A-Za-z]{6,}", c["reference_answer"])}
        assert sum(w.lower() in page.lower() for w in words) >= max(1, len(words) // 2), c["id"]


def test_report_uses_the_dev_split_and_keeps_heldout_separate():
    src = (ROOT / "scripts" / "evaluation" / "slo_report.py").read_text(encoding="utf-8")
    assert "judge_set.v2.json" in src and 'split="heldout"' in src and "Held-out judge cases" in src
