"""FINAL RUN step 3a: classify every faithfulness case below 0.8 from a saved paid run (no model call).

(i)   the judge could not see the supporting text: every checkable number in the answer is in the full text of a cited
      page, but not all of them were in the excerpt the judge saw;
(ii)  a claim or number with no support: a number in the answer is in no cited page and no SQL row;
(iii) a "could not find" / refusal answer;
(iv)  other (no checkable numbers; judged on wording or completeness).
Usage: python scripts/evaluation/classify_faithfulness.py <run folder with judge_cases.dev.json> [--out evaluation/faithfulness_cases.md]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
REFUSAL = re.compile(r"could not find|couldn't find|no (?:relevant )?evidence|not (?:in|available in) the (?:sources|documents)|outside .*scope|I can(?:not|'t) (?:help|answer)", re.I)


def page_texts(pages):
    from sqlalchemy import text
    from app.db.session import SessionLocal
    out = {}
    with SessionLocal() as db:
        try:
            db.execute(text("select set_config('findoc.system','on',true)"))
        except Exception:
            pass
        for doc, page in pages:
            rows = db.execute(text("select chunk_text from findoc_document_chunks where document_uid=:d and page_number=:p"),
                              {"d": doc, "p": page}).scalars().all()
            out[(doc, page)] = " ".join(rows)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "evaluation" / "faithfulness_cases.md")
    args = ap.parse_args()
    from app.chat import critic
    rows = json.loads((args.run / "judge_cases.dev.json").read_text(encoding="utf-8"))
    low = [r for r in rows if r["faithfulness"] < 0.8]
    pages = {tuple(json.loads(x.replace("(", "[").replace(")", "]").replace("'", '"').replace("None", "null"))) for r in low for x in r["cited"]}
    pages = {p for p in pages if p[0]}
    texts = page_texts(pages)
    out, counts = [], {"i": 0, "ii": 0, "iii": 0, "iv": 0}
    for r in low:
        ans = r.get("answer") or ""
        cited = [tuple(json.loads(x.replace("(", "[").replace(")", "]").replace("'", '"').replace("None", "null"))) for x in r["cited"]]
        full = " ".join(texts.get(p, "") for p in cited if p[0])
        # SQL rows the answer shows (its markdown table) count as support: they are the D1 source the user sees.
        full += " " + " ".join(l for l in ans.splitlines() if l.strip().startswith("|"))
        corpus = critic._corpus(r.get("question") or "", type("R", (), {"sources": [{"excerpt": full}], "evidence": [], "notes": []})())
        nums = critic.numbers(ans)
        missing = [raw for raw, v, d in nums if not critic._grounded(v, d, corpus)]
        has_sql = any(p[0] is None for p in cited)
        if REFUSAL.search(ans[:300]):
            cls = "iii"
        elif nums and not missing:
            cls = "i"
        elif missing and not has_sql:
            cls = "ii"
        elif missing and has_sql:
            cls = "ii" if len(missing) > 2 else "i"
        else:
            cls = "iv"
        counts[cls] += 1
        out.append((r["id"], r["route"], r["faithfulness"], cls, ", ".join(missing[:4]) or "—", (r.get("note") or "")[:150].replace("|", "/").replace("\n", " ")))
    md = ["# Faithfulness cases below 0.8 (FINAL RUN step 3a)", "",
          f"Source: `{args.run.name}` per-case judge scores (dev split). Classified by code (scripts/evaluation/classify_faithfulness.py), no model call.", "",
          "| Class | Meaning | Cases |", "|---|---|---|",
          f"| (i) | judge could not see the supporting text (numbers are on the cited page) | {counts['i']} |",
          f"| (ii) | claim or number with no support in the cited pages / SQL rows | {counts['ii']} |",
          f"| (iii) | could not find / refusal | {counts['iii']} |",
          f"| (iv) | other (no checkable numbers; wording or completeness) | {counts['iv']} |", "",
          "| Case | Route | Faithfulness | Class | Numbers not on cited pages | Judge note (start) |", "|---|---|---|---|---|---|"]
    md += [f"| {a} | {b} | {c:.2f} | ({d}) | {e} | {f} |" for a, b, c, d, e, f in out]
    args.out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(counts)


if __name__ == "__main__":
    main()
