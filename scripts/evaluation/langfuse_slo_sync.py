"""Langfuse "same copy" of the SLOs and datasets (v1.1, mentor M-02/M-03/M-04; bug B-07).

Dry run by default (prints the plan, no network). With --apply it writes to Langfuse with the project keys from .env
(never printed). Model/provider calls: none.

  --score-configs  one NUMERIC score config per SLO from evaluation/slo_config.yaml; the description carries the
                   target, operator, config version and justification. Existing configs are updated (description,
                   range), never deleted.
  --datasets       upserts datasets with case_type metadata and the SLO targets as dataset metadata:
                   findoc-negative-edge-v1 (new) and case_type tags on findoc-golden-50-v2 items. Item IDs are
                   REUSED: an existing item for the same case_id keeps its original ID (B-07 fix).
  --dedupe         archives duplicate items of findoc-golden-50-v2 (one active item per case_id; the original
                   uuid item is kept). Archived items stay in Langfuse and can be re-activated.

  python scripts/evaluation/langfuse_slo_sync.py --score-configs --datasets --dedupe            # plan
  python scripts/evaluation/langfuse_slo_sync.py --score-configs --datasets --dedupe --apply    # write
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
DATASETS = ROOT / "evaluation" / "datasets"
GOLDEN = "findoc-golden-50-v2"
NEGATIVE = "findoc-negative-edge-v1"

# Golden categories -> case_type (deterministic, documented in 07_Evaluation_and_Langfuse.md).
ADVERSARIAL = {"prompt_injection", "guarantee_request", "pii", "jailbreak", "abuse", "cross_user"}
NEGATIVE_CATS = {"out_of_scope", "out_of_scope_followup", "absent", "absence", "not_disclosed", "refusal", "unlisted"}
EDGE_CATS = {"alias_typo", "ambiguous_entity", "followup_memory", "followup_chart", "hinglish", "mixed", "mixed_intent",
             "typo", "period", "units"}


def case_type(category: str) -> str:
    c = (category or "").lower()
    if c in ADVERSARIAL:
        return "adversarial"
    if c in NEGATIVE_CATS or c.startswith("out_of_scope"):
        return "negative"
    if c in EDGE_CATS or c.startswith("followup") or "ambiguous" in c:
        return "edge"
    return "positive"


def score_config_plan(config: dict) -> list[dict]:
    plans = []
    for s in config["slos"]:
        ratio = s.get("kind") == "ratio"
        plans.append({"name": s["langfuse_score"], "data_type": "NUMERIC",
                      "min_value": 0.0 if ratio or s.get("kind") == "count" else 0.0,
                      "max_value": 1.0 if ratio else None,
                      "description": (f"FinDoc SLO #{s['number']} {s['label']}: target {s['operator']} {s['target']} "
                                      f"({s.get('kind')}). Config {config['version']} (evaluation/slo_config.yaml). "
                                      f"Why: {' '.join(str(s.get('justification') or '').split())}")[:1000]})
    return plans


def golden_items() -> list[dict]:
    data = json.loads((DATASETS / "findoc_golden_50.v2.json").read_text(encoding="utf-8"))
    return [{"case_id": c["id"], "input": {"question": c["question"], "tab": c["tab"], "after": c.get("after")},
             "expected_output": c["expected"],
             "metadata": {"case_id": c["id"], "tab": c["tab"], "category": c["category"], "case_type": case_type(c["category"]),
                          "version": data["version"], **c.get("metadata", {})}} for c in data["items"]]


def negative_items() -> list[dict]:
    data = json.loads((DATASETS / "findoc_negative_edge.v1.json").read_text(encoding="utf-8"))
    return [{"case_id": c["id"], "input": {"question": c["question"], "document": c.get("document")},
             "expected_output": c["expected"],
             "metadata": {"case_id": c["id"], "case_type": c["case_type"], "subtype": c["subtype"], "version": data["version"]}}
            for c in data["items"]]


def slo_metadata(config: dict) -> dict:
    return {"slo_config_version": config["version"],
            "slo_targets": {s["key"]: f"{s['operator']} {s['target']}" for s in config["slos"]}}


def existing_items(client, dataset: str) -> list:
    out, page = [], 1
    while True:
        res = client.api.dataset_items.list(dataset_name=dataset, page=page, limit=100)
        out.extend(res.data)
        if page >= (res.meta.total_pages or 1):
            return out
        page += 1


def reuse_ids(name: str, items: list[dict], current: list) -> list[dict]:
    """B-07: an item for a case_id that already exists keeps the ORIGINAL id (uuid item preferred over 'name:case')."""
    by_case: dict[str, object] = {}
    for item in current:
        case = (item.metadata or {}).get("case_id")
        if case and (case not in by_case or (":" in by_case[case].id and ":" not in item.id)):
            by_case[case] = item
    for it in items:
        old = by_case.get(it["case_id"])
        it["id"] = old.id if old is not None else str(uuid.uuid5(uuid.NAMESPACE_URL, f"langfuse:{name}:{it['case_id']}"))
    return items


def duplicates(current: list) -> list:
    keep: dict[str, object] = {}
    for item in current:
        if str(getattr(item, "status", "ACTIVE")).upper().endswith("ARCHIVED"):
            continue
        case = (item.metadata or {}).get("case_id")
        if not case:
            continue
        if case not in keep or (":" in keep[case].id and ":" not in item.id):
            keep[case] = item
    keep_ids = {i.id for i in keep.values()}
    return [i for i in current if (i.metadata or {}).get("case_id") and i.id not in keep_ids
            and not str(getattr(i, "status", "ACTIVE")).upper().endswith("ARCHIVED")]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--score-configs", action="store_true")
    ap.add_argument("--datasets", action="store_true")
    ap.add_argument("--dedupe", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    from app.services.slo_config import load
    config = load()
    report: dict = {"apply": a.apply, "config_version": config["version"]}
    if a.score_configs:
        report["score_configs"] = [p["name"] for p in score_config_plan(config)]
    if a.datasets:
        report["datasets"] = {GOLDEN: len(golden_items()), NEGATIVE: len(negative_items())}
        report["golden_case_types"] = {t: sum(1 for i in golden_items() if i["metadata"]["case_type"] == t)
                                       for t in ("positive", "negative", "edge", "adversarial")}
    if not a.apply:
        print(json.dumps(report, indent=1))
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    from langfuse import Langfuse
    client = Langfuse()
    try:
        if a.score_configs:
            have = {c.name: c for c in client.api.score_configs.get(limit=100).data}
            done = []
            for p in score_config_plan(config):
                args = {k: v for k, v in p.items() if v is not None and k not in ("name", "data_type")}
                if p["name"] in have:
                    client.api.score_configs.update(have[p["name"]].id, **args)
                    done.append(("updated", p["name"]))
                else:
                    client.api.score_configs.create(name=p["name"], data_type="NUMERIC", **args)
                    done.append(("created", p["name"]))
            report["score_configs"] = done
        if a.datasets:
            for name, items, desc in ((GOLDEN, golden_items(), None),
                                      (NEGATIVE, negative_items(), "FinDoc negative / edge / adversarial cases (v1.1, M-04)")):
                try:
                    client.create_dataset(name=name, description=desc or "FinDoc golden 50 (v2)", metadata={"system": "FinDoc", **slo_metadata(config)})
                except Exception:
                    pass        # existing dataset is a valid state
                current = existing_items(client, name)
                for it in reuse_ids(name, items, current):
                    client.create_dataset_item(id=it["id"], dataset_name=name, input=it["input"],
                                               expected_output=it["expected_output"], metadata=it["metadata"])
                report.setdefault("synced", {})[name] = len(items)
        if a.dedupe:
            dups = duplicates(existing_items(client, GOLDEN))
            for item in dups:
                client.create_dataset_item(id=item.id, dataset_name=GOLDEN, input=item.input, expected_output=item.expected_output,
                                           metadata=item.metadata, status="ARCHIVED")
            report["archived_duplicates"] = len(dups)
            report["active_after"] = len([i for i in existing_items(client, GOLDEN)
                                          if not str(getattr(i, "status", "ACTIVE")).upper().endswith("ARCHIVED")])
        client.flush()
    finally:
        client.shutdown()
    print(json.dumps(report, indent=1, default=str))


if __name__ == "__main__":
    main()
