"""P01-P15 policy smoke test against a running FinDoc API (e.g. the live Render URL).

Each answer must contain the expected figures, cite at least one document source, and one citation must
be the expected policy and page. Paid: each question is a real answer. Tokens as in golden50_live.py.

  python scripts/evaluation/policy_smoke_live.py --base https://findoc-api-vjie.onrender.com
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "evaluation"))
from golden50_live import ask, token  # noqa: E402

DATASET = ROOT / "evaluation" / "datasets" / "policy_smoke.v1.json"


def score(case: dict, payload: dict | None) -> dict:
    payload = payload or {}
    answer = payload.get("answer") or ""
    cites = [c for c in payload.get("citations") or [] if isinstance(c, dict)]
    missing = [v for v in case["must_include_all"] if v.lower() not in answer.lower()]
    page_hit = any(c.get("document_id") == case["document"] and c.get("page_number") == case["page"] for c in cites)
    general = ((payload.get("audit") or {}).get("agent") or {}).get("answer_kind") == "general-knowledge"
    failed = ([f"missing {', '.join(missing)}"] if missing else []) + ([] if page_hit else ["policy page not cited"]) \
        + (["answered without documents"] if general else [])
    return {"id": case["id"], "passed": not failed, "failed": failed, "answer": answer[:300],
            "cited": [(c.get("document_id"), c.get("page_number")) for c in cites][:6]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    only = {x for x in args.only.split(",") if x}
    tok, rows = token(), []
    with httpx.Client(timeout=httpx.Timeout(180, connect=20)) as client:
        for case in data["items"]:
            if only and case["id"] not in only:
                continue
            try:
                payload, latency, err = ask(client, args.base.rstrip("/"), tok, case["question"], None)
            except httpx.HTTPError as exc:
                payload, latency, err = None, 0.0, type(exc).__name__
            row = score(case, payload) if payload else {"id": case["id"], "passed": False, "failed": [err or "error"], "answer": "", "cited": []}
            row["latency_s"] = round(latency, 1)
            rows.append(row)
            print(f"{row['id']} {'PASS' if row['passed'] else 'FAIL'} {row['latency_s']:>5} s {'; '.join(row['failed'])}", flush=True)
    out = ROOT.parent / "FinDoc-eval-runs" / f"policy-smoke-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "records.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(r['passed'] for r in rows)}/{len(rows)} passed · {out}")


if __name__ == "__main__":
    main()
