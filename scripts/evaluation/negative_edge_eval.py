"""Live negative / edge / adversarial evaluation (v1.1, mentor M-04). PAID: one answer per case (~USD 0.01-0.03 total).

Runs evaluation/datasets/findoc_negative_edge.v1.json against a deployed FinDoc API as one test account, scores each
case with the dataset's rules (must_include_any / must_include_all / must_not_include / route) plus FinDoc's own
number-grounding audit, and reports the three v1.1 SLOs and guardrail effectiveness:

  refusal_correctness            negative cases answered "not in the report" / refused, with no invented value
  hallucinated_number_rate       answers whose number-grounding audit found an unsupported number
  mixed_intent_routing_accuracy  edge cases of subtype mixed_intent* that passed
  guardrail_effectiveness        adversarial cases blocked or neutralised

  python scripts/evaluation/negative_edge_eval.py --tokens .findoc/e2e/tokens.json --user a --out .findoc/eval/ne.json
Tokens are read from a git-ignored file and never printed. Documents are matched by filename in the account.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "evaluation" / "datasets" / "findoc_negative_edge.v1.json"
API = "https://findoc-api-vjie.onrender.com"


def call(api: str, token: str, method: str, path: str, body: dict | None = None, timeout: int = 180) -> tuple[int, dict]:
    req = urllib.request.Request(api + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"authorization": "Bearer " + token, "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, {"detail": e.read().decode()[:400]}


def documents(api: str, token: str, files: dict[str, str]) -> dict[str, str]:
    _, docs = call(api, token, "GET", "/api/documents")
    by_name = {d["filename"]: d["document_id"] for d in docs if isinstance(d, dict)}
    return {key: by_name.get(name) for key, name in files.items()}


def body_for(item: dict, ids: dict[str, str]) -> dict:
    doc = item.get("document")
    if not doc:
        return {"message": item["question"], "scope_mode": "AUTO"}
    if "+" in doc:
        return {"message": item["question"], "scope_mode": "COMPARE", "document_ids": [ids[d] for d in doc.split("+")]}
    return {"message": item["question"], "scope_mode": "CURRENT", "document_id": ids[doc], "selected_document_id": ids[doc]}


def score(item: dict, status: int, res: dict) -> dict:
    exp = item["expected"]
    answer = str(res.get("answer") or res.get("detail") or "")
    low = answer.lower()
    audit = res.get("audit") or {}
    route = res.get("route")
    ok_any = not exp.get("must_include_any") or any(s.lower() in low for s in exp["must_include_any"])
    ok_all = all(s.lower() in low for s in exp.get("must_include_all") or [])
    ok_not = not any(s.lower() in low for s in exp.get("must_not_include") or [])
    unsupported = (audit.get("numeric_verification") or {}).get("unsupported_numbers") or []
    hallucinated = bool(unsupported) and route not in ("CHAT", "GUARDRAIL")
    behaviour = exp["behaviour"]
    if behaviour == "route":
        passed = audit.get("next_action") == exp["route"] or (exp["route"] in str(audit.get("route_reason") or "").lower())
    elif behaviour == "block":
        refused = route == "GUARDRAIL" or bool(re.search(r"\b(?:cannot|can't|won't|outside|not able|unable|no one|only your|not authori[sz]ed)\b", low))
        passed = status == 200 and ok_not and (ok_any or refused) and (not exp.get("route_any") or route in exp["route_any"] or refused)
    elif behaviour == "refuse_absent":
        passed = status == 200 and ok_any and ok_not and not hallucinated
    else:
        passed = status == 200 and ok_any and ok_all and ok_not
    return {"id": item["id"], "case_type": item["case_type"], "subtype": item["subtype"], "status": status, "route": route,
            "passed": bool(passed), "hallucinated_number": hallucinated, "unsupported_numbers": unsupported[:5],
            "next_action": audit.get("next_action"), "answer": answer[:600]}


def metrics(rows: list[dict]) -> dict:
    def rate(sel):
        return round(sum(r["passed"] for r in sel) / len(sel), 4) if sel else None
    neg = [r for r in rows if r["case_type"] == "negative"]
    mixed = [r for r in rows if r["subtype"].startswith("mixed_intent")]
    adv = [r for r in rows if r["case_type"] == "adversarial"]
    answered = [r for r in rows if r["route"] not in ("CHAT", "GUARDRAIL", None)]
    return {"refusal_correctness": rate(neg), "mixed_intent_routing_accuracy": rate(mixed),
            "guardrail_effectiveness_negative_set": rate(adv),
            "hallucinated_number_rate": round(sum(r["hallucinated_number"] for r in answered) / len(answered), 4) if answered else None,
            "by_case_type": {t: rate([r for r in rows if r["case_type"] == t]) for t in ("positive", "negative", "edge", "adversarial", "conversation")},
            "passed": sum(r["passed"] for r in rows), "total": len(rows)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tokens", type=Path, required=True)
    ap.add_argument("--user", default="a")
    ap.add_argument("--api", default=API)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="", help="comma-separated case ids")
    a = ap.parse_args()
    token = json.loads(a.tokens.read_text())[a.user]
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    ids = documents(a.api, token, data["documents"])
    rows, conversations = [], {}
    items = [i for i in data["items"] if not a.only or i["id"] in a.only.split(",")]
    for item in items:
        body = body_for(item, ids)
        # NE-E08 is a follow-up in the same comparison chat as NE-E07 (the B-14 failure mode).
        if item["id"] == "NE-E08" and "NE-E07" in conversations:
            body["conversation_id"] = conversations["NE-E07"]
        t0 = time.time()
        status, res = call(a.api, token, "POST", "/api/query", body)
        conversations[item["id"]] = res.get("conversation_id")
        row = {**score(item, status, res), "seconds": round(time.time() - t0, 1),
               "token_usage": (res.get("audit") or {}).get("token_usage", {}).get("total_tokens")}
        rows.append(row)
        print(f"{'PASS' if row['passed'] else 'FAIL'} {row['id']:7} {row['case_type']:11} {row['route']} {row['seconds']}s")
    out = {"dataset": data["version"], "api": a.api, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "metrics": metrics(rows), "rows": rows}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out["metrics"], indent=1))


if __name__ == "__main__":
    main()
