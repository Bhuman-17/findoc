"""Phase 2b: retrieval-only calibration on the judge set's DEV split (never the held-out split).

For each setting (composer top-k, minimum relative score) it runs the same retrieval the answers use and reports page
precision and recall of the passages the composer would receive. Embedding calls only (no chat model, no judge).
Usage: python scripts/evaluation/retrieval_calibration.py --user-sub <sub>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user-sub", required=True)
    ap.add_argument("--k", default="4,6,8")
    ap.add_argument("--ratios", default="0,0.6,0.7,0.8,0.85,0.9")
    args = ap.parse_args()
    from app.core.settings import settings
    from app.db.scope import PRINCIPAL
    from app.services import cache_service
    from app.services.retrieval import FusionRetriever
    cache_service.enabled = lambda: False
    PRINCIPAL.set(args.user_sub)
    data = json.loads((ROOT / "evaluation" / "datasets" / "judge_set.v2.json").read_text(encoding="utf-8"))
    cases = [c for c in data["items"] if c["split"] == "dev"]
    ks = [int(x) for x in args.k.split(",")]
    ratios = [float(x) for x in args.ratios.split(",")]
    top = max(ks)
    settings.retrieval_min_relative_score = 0.0
    raw = {}
    for c in cases:                                     # one retrieval per case at the widest setting; cutoffs applied after
        found = FusionRetriever().retrieve(c["question"], top_k=top, owner_sub=args.user_sub)
        raw[c["id"]] = [(r.document_id, r.page_number, r.score) for r in found]
    rows = []
    for k in ks:
        for ratio in ratios:
            prec, rec = [], []
            for c in cases:
                refs = {(r["document_id"], r["physical_page"]) for r in c["references"]}
                got = raw[c["id"]][:k]
                if got:
                    best = got[0][2]
                    got = [g for i, g in enumerate(got) if i == 0 or g[2] >= ratio * best]
                pages = {(d, p) for d, p, _ in got}
                prec.append(len(pages & refs) / len(pages) if pages else 0.0)
                rec.append(len(pages & refs) / len(refs) if refs else 0.0)
            rows.append({"top_k": k, "min_relative_score": ratio, "precision": round(mean(prec), 3), "recall": round(mean(rec), 3)})
    out = ROOT / ".findoc" / "qa" / "retrieval_calibration.json"
    out.write_text(json.dumps({"rows": rows, "raw": raw}, indent=1, default=str), encoding="utf-8")
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
