"""Upload the FinDoc golden-50 dataset to Langfuse (dataset 'findoc-golden-50-v2').

Only questions and expected behaviour are uploaded: no model, market or provider calls are made.
Item IDs are stable (uuid5 of dataset name + case id), so re-running updates the same 50 items.

    uv run python scripts/evaluation/publish_golden50.py            # upload
    uv run python scripts/evaluation/publish_golden50.py --dry-run  # validate only
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "evaluation" / "datasets" / "findoc_golden_50.v2.json"


def load() -> dict:
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    items = data["items"]
    ids = [c["id"] for c in items]
    if len(items) != 50 or len(set(ids)) != 50:
        raise SystemExit(f"Expected 50 unique items, found {len(items)} ({len(set(ids))} unique)")
    missing = [c["after"] for c in items if c.get("after") and c["after"] not in ids]
    if missing:
        raise SystemExit(f"Follow-up cases point to unknown ids: {missing}")
    return data


def payload(data: dict) -> list[dict]:
    return [{
        "id": c["id"],
        "question": {"question": c["question"], "tab": c["tab"], "after": c.get("after")},
        "expected_output": c["expected"],
        "metadata": {"case_id": c["id"], "tab": c["tab"], "category": c["category"],
                     "version": data["version"], **c["metadata"]},
    } for c in data["items"]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    data = load()
    print(json.dumps({"items": len(data["items"]), "tabs": Counter(c["tab"] for c in data["items"])}, indent=1))
    if args.dry_run:
        return
    sys.path.insert(0, str(ROOT / "backend"))
    from app.services.langfuse_service import sync_dataset

    result = sync_dataset(data["dataset_name"], data["description"], payload(data),
                          metadata={"system": "FinDoc", "version": data["version"], "purpose": "golden evaluation"})
    if not result.get("synced") or result.get("items") != 50:
        raise SystemExit(f"Langfuse upload failed: {result}")
    print(f"[OK] Langfuse dataset ready: {result['dataset']} ({result['items']} items)")


if __name__ == "__main__":
    main()
