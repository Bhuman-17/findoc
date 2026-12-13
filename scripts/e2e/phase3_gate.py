"""Phase 3 gate (MASTER RUN 4): upload the three fixture PDFs to a local server, ask the gate questions, save answers.

Local only (AUTH_MODE=local). Uploads go through the normal API (LlamaParse + vision as configured: paid provider
calls for 3 small documents). Writes evaluation/ui/v1/phase3/answers.json and answers.md.
Usage: python scripts/e2e/phase3_gate.py [--api http://127.0.0.1:8112]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "evaluation" / "ui" / "v1" / "phase3" / "fixtures"
OUT = ROOT / "evaluation" / "ui" / "v1" / "phase3"
CASES = {
    "Northwind_Foods_Q2_FY27_results.pdf": ["Rank the segments by revenue", "What was EBITDA margin?", "Give me a visual that explains growth"],
    "Northwind_Investment_Policy.pdf": ["List the limits from strictest to loosest"],
    "Northwind_Revenue_Chart.pdf": ["What revenue values does the chart show for each quarter?", "Show a chart of revenue by quarter"],
}


def upload(c: httpx.Client, path: Path) -> dict:
    r = c.post("/api/documents/upload", files={"file": (path.name, path.read_bytes(), "application/pdf")})
    r.raise_for_status()
    job = r.json()
    jid = job.get("job_id")
    for _ in range(120):
        s = c.get(f"/api/documents/ingestion/{jid}").json()
        if s.get("status") in ("completed", "succeeded", "processed", "failed", "error", "cancelled"):
            return s
        time.sleep(3)
    return {"status": "timeout", "job_id": jid}


def _docs(c: httpx.Client) -> list[dict]:
    d = c.get("/api/documents").json()
    return d if isinstance(d, list) else d.get("documents") or d.get("items") or []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8112")
    args = ap.parse_args()
    results = []
    with httpx.Client(base_url=args.api, timeout=httpx.Timeout(240, connect=10)) as c:
        for name, questions in CASES.items():
            for d in _docs(c):                                    # re-run: replace this fixture's earlier upload (own test data)
                if d.get("filename") == name:
                    c.delete(f"/api/documents/{d['document_id']}")
            job = upload(c, FIX / name)
            res = job.get("result") or {}
            doc_id = res.get("document_id") or job.get("document_id") or next(
                (d["document_id"] for d in _docs(c) if d.get("filename") == name), None)
            parse = res.get("parse_report") or next((d.get("parse") or {} for d in _docs(c) if d.get("document_id") == doc_id), {})
            entry = {"document": name, "document_id": doc_id, "status": job.get("status"), "parser": parse.get("parser"),
                     "fallback_reason": parse.get("fallback_reason"), "tables_found": parse.get("tables_found"),
                     "chart_images_read": parse.get("image_charts_read"), "table_rows": res.get("table_rows"), "answers": []}
            if doc_id:
                entry["tables"] = c.get(f"/api/documents/{doc_id}/tables").json().get("tables")
                entry["key_numbers"] = c.get(f"/api/documents/{doc_id}/key-numbers").json()
            for q in questions:
                t0 = time.perf_counter()
                r = c.post("/api/query", json={"message": q, "document_id": doc_id, "scope_mode": "CURRENT", "route_override": "AUTO"}).json()
                cards = r.get("cards") or []
                entry["answers"].append({"question": q, "route": r.get("route"), "latency_s": round(time.perf_counter() - t0, 2),
                                         "answer": r.get("answer"), "pages": sorted({x.get("page_number") for x in r.get("citations") or [] if x.get("page_number")}),
                                         "card_types": [x.get("type") for x in cards], "marker": next((x.get("marker") for x in cards if x.get("marker")), None),
                                         "chart_pages": sorted({s.get("page") for x in cards if x.get("type") == "chart" for s in x.get("sources") or []})})
            results.append(entry)
    (OUT / "answers.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Phase 3 gate answers (local)", ""]
    for e in results:
        md += [f"## {e['document']}", f"Parser: {e['parser']} · tables found: {e['tables_found']} · chart images read: {e['chart_images_read']} · table rows stored: {e['table_rows']}", ""]
        for a in e["answers"]:
            md += [f"**Q: {a['question']}** — route {a['route']}, {a['latency_s']} s, pages {a['pages']}, cards {a['card_types']} {a['marker'] or ''}", "",
                   "> " + (a["answer"] or "").replace("\n", "\n> "), ""]
    (OUT / "answers.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps([{k: e[k] for k in ("document", "status", "parser", "tables_found", "chart_images_read", "table_rows")} |
                      {"answers": [(a["question"][:40], a["route"], a["pages"], a["card_types"]) for a in e["answers"]]} for e in results], indent=1))


if __name__ == "__main__":
    main()
