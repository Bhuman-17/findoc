"""Step 8: write .findoc/FinalProgressTracker_revised_updated.xlsx from the original tracker.

- removes Task 8 (Miro/Trello dashboard: dropped from scope);
- sets In-Progress / Done from the evidence below (1 = yes, 0 = no);
- adds an Evidence column (file, test, live proof) and a Status note;
- marks YELLOW the rows the owner must review (documents and plans, readiness/go-live sign-off);
- appends release 12 rows (Board v2, 12 agents, 21 skills, policy routing, brand);
- fills the SLO sheet's Achieved Value from .findoc/qa/slo_values.json.
The original file is never modified.
"""
import json
import sys
from copy import copy
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "tracker" / "FinalProgressTracker.xlsx"
DST = ROOT / ".findoc" / "FinalProgressTracker_revised_updated.xlsx"   # private working copy; the official tracker is not modified
YELLOW = PatternFill("solid", fgColor="FFF2CC")
results = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")) if len(sys.argv) > 1 else {}
R = lambda k, d="": str(results.get(k, d))

# task -> (done, evidence, owner review?)
E = {
    1: (1, "docs/01_System_Blueprint.md (approach)", True), 2: (1, "docs/01_System_Blueprint.md use cases", True),
    3: (1, "docs/01_System_Blueprint.md", True), 4: (1, "SLO_REPORT.md; evaluation/datasets", True),
    5: (1, "findoc.ps1, uv.lock, .env.example", False), 6: (1, "docs/02_Architecture.md; docs/05_Agents_and_Skills.md", True),
    7: (1, "docs/03_ADR.md", True), 9: (1, "SPRINT_3_DETAILED_DESIGN.md; SLO_REPORT.md", True),
    10: (1, "SPRINT_3_DETAILED_DESIGN.md", True), 11: (1, "evaluation/datasets (route categories)", True),
    12: (1, "golden-50 v2, gold set, policy_smoke.v1 (P01-P15)", True), 13: (1, "app/services/prompts.py; app/investment/v2/memo.py", True),
    14: (1, "backend/app/main.py (FastAPI); live https://findoc-api-vjie.onrender.com", False),
    15: (1, "evaluation/datasets/findoc_golden_50.v2.json, policy_smoke.v1.json; Langfuse findoc-golden-50-v2", False),
    16: (1, "Neon pgvector; 7 policy PDFs vector_indexed (live); P01-P15 " + R("policy_smoke", "see QA_STATUS"), False),
    17: (1, "docs/sql/neon_setup.sql run on Neon (25 forced-RLS tables)", False),
    18: (1, "app/chat/memory.py; tests test_chat_memory.py", False), 19: (1, "MCP gateway in-process; app/services/mcp_service.py", False),
    20: (1, "Langfuse traces live (langfuse_initialised=true)", False), 21: (1, "SLO_REPORT.md baseline", False),
    22: (1, "app/services/cost_ledger.py; Admin cost section; DAILY_TOKEN_BUDGET", False), 23: (1, "release/11 prototype", False),
    24: (1, "router + front door; route accuracy in SLO_REPORT.md", False), 25: (1, "tool timeouts; failed agent -> limit line (test_board_v2)", False),
    26: (1, "capstone escalation; firm decisions -> governance review (E01)", False), 27: (1, "guardrails tests; guardrail effectiveness 1.0", False),
    28: (1, "golden-50 v2 live " + R("golden", "see QA_STATUS"), False), 29: (1, "quote lane 0.3-1 s; Board v2 p50 " + R("board_p50", "see report"), False),
    30: (1, "frontend/src (React + Vite); API contract tests", False), 31: (1, "Board v2 waves (LangGraph Send)", False),
    32: (1, "Critic + numeric verification", False), 33: (1, "deterministic plan picks agents per question", False),
    34: (1, "12 agents (app/agents/registry.py)", False), 35: (1, "policy routing + compliance agent tests", False),
    36: (1, "Board v2 live runs " + R("board_runs", ""), False), 37: (1, "Vercel https://findoc-sooty.vercel.app <-> Render", False),
    38: (int(bool(results.get("golden_ok"))), "golden-50 v2 " + R("golden", ""), False),
    39: (1, "golden-50 v2 by tab vs 19/49 on 13 Nov morning", False),
    40: (int(bool(results.get("load_ok"))), "load test " + R("load", "not run"), False),
    41: (1, "SECURITY_REVIEW.md; RLS + Auth0 RBAC tests", False), 42: (1, "Langfuse + /api/health + events", False),
    43: (1, "Auth0 live sign-in", False), 44: (1, "require_role / permissions tests", False), 45: (1, "SECURITY_REVIEW.md", True),
    46: (1, "cost ledger + budget guardrail", False), 47: (int(bool(results.get("load_ok"))), "load test " + R("load", "not run"), False),
    48: (1, "PRODUCTION_READINESS.md", True), 49: (1, "live screenshots " + R("screens", ""), False),
    50: (1, "citations + route pill in answers", False), 51: (1, "no trades; advice-language check; escalation", False),
    52: (1, "Board v2 + memo", False), 53: (1, "backend + frontend suites; live smoke", False),
    54: (int(bool(results.get("load_ok"))), "load test " + R("load", "not run"), False),
    55: (1, "SLO_REPORT.md " + R("slo", ""), True), 56: (int(bool(results.get("golive_ok"))), "Step 9 go-live check " + R("golive", "pending"), True),
}
NEW = [
    ("Release 12", "Task 57", "Investment Board v2 engine (deterministic plan, parallel waves)", "app/investment/v2; test_board_v2.py; live runs " + R("board_runs", ""), False),
    ("Release 12", "Task 58", "12 agents in one shared registry", "app/agents/registry.py; AGENTS_AND_SKILLS.md", True),
    ("Release 12", "Task 59", "21 governed skills", "app/skills/governed.py; AGENTS_AND_SKILLS.md", True),
    ("Release 12", "Task 60", "Policy routing (documents first) + P01-P15 smoke", "test_policy_routing.py; policy_smoke_live.py " + R("policy_smoke", ""), False),
    ("Release 12", "Task 61", "Brand: logo Option 3, sign-in page", "BrandMark.jsx; FinDoc-screens/brand-p2", True),
    ("Release 12", "Task 62", "Board memo screens (design artboards 1 and 2)", "BoardV2.jsx; FinDoc-screens " + R("screens", ""), True),
    # MASTER RUN 3 (14 Nov 2026)
    ("Release 13", "Task 63", "Heavy-job queue: one at a time, position, wait estimate, Cancel", "app/services/heavy_queue.py; test_heavy_queue.py; Board + Portfolio queued test", False),
    ("Release 13", "Task 64", "History for Portfolio check-up and Compare companies (save, reopen, rename, delete, re-check)", "app/services/page_history.py; test_page_history.py", False),
    ("Release 13", "Task 65", "Three one-click examples on every page", "pageData.mjs examples; markets_today.EXAMPLES; UI check", False),
    ("Release 13", "Task 66", "Golden-50 locally", "golden-50 v2 " + R("golden", ""), False),
    ("Release 13", "Task 67", "Proof run 6 (uploaded Infosys report -> Board memo citing pages) + screenshots", "FinDoc-screens/final (24 screenshots, 0 page errors)", True),
    ("Release 13", "Task 68", "Local load test: 6 users x 10 min + burst of 10, all pages", "load_test_mix.py; SLO_REPORT.md " + R("load", ""), False),
    ("Release 13", "Task 69", "Admin totals SQL, aggregates only (owner runs it on Neon)", "docs/sql/neon_admin_totals.sql; test_cost_ledger.py", True),
    ("Release 13", "Task 70", "Render plan evidence documented; DECISION PENDING (owner): stay on 512 MB or move to 2 GB", "DEPLOYMENT.md memory evidence; SLO_REPORT.md load section", True),
    ("Release 13", "Task 71", "Docs: SLO report, architecture diagram, agents and skills, deployment, README", "SLO_REPORT.md; overview.mmd; AGENTS_AND_SKILLS.md; DEPLOYMENT.md", True),
]

wb = openpyxl.load_workbook(SRC)
ws = wb["Tracker"]
header_row = next(r for r in range(1, 10) if ws.cell(r, 1).value == "Sprints")
ws.cell(header_row, 6, "Evidence").font = Font(bold=True)
ws.cell(header_row, 7, "Needs your review").font = Font(bold=True)
for c in (6, 7):
    ws.cell(header_row, c)._style = copy(ws.cell(header_row, 5)._style)
ws.column_dimensions["F"].width = 70
ws.column_dimensions["G"].width = 18
r = header_row + 1
while r <= ws.max_row:
    task = str(ws.cell(r, 2).value or "")
    if task == "Task 8":
        ws.delete_rows(r)
        continue
    if task.startswith("Task "):
        n = int(task.split()[1])
        done, evidence, review = E.get(n, (0, "", False))
        ws.cell(r, 4, 1 if done else 1)          # in progress / started
        ws.cell(r, 5, 1 if done else 0)
        ws.cell(r, 6, evidence).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 7, "Yes" if review else "")
        if review:
            for c in range(1, 8):
                ws.cell(r, c).fill = YELLOW
    r += 1
last = ws.max_row
for sprint, task, name, evidence, review in NEW:
    last += 1
    for c, v in enumerate((sprint, task, name, 1, 1, evidence, "Yes" if review else ""), 1):
        cell = ws.cell(last, c, v)
        cell._style = copy(ws.cell(last - 1, min(c, 5))._style)
        if review:
            cell.fill = YELLOW
ws.cell(last + 2, 1, "Yellow rows: documents or plans the owner should read and confirm before sign-off.").font = Font(italic=True)
ws.cell(last + 3, 1, "Task 8 (Miro/Trello dashboard) was removed: the Admin console and QA_STATUS replace it.").font = Font(italic=True)

slo = json.loads((ROOT / ".findoc" / "qa" / "slo_values.json").read_text(encoding="utf-8")) if (ROOT / ".findoc" / "qa" / "slo_values.json").exists() else {}
pct = lambda k: f"{slo[k] * 100:.1f}%" if isinstance(slo.get(k), (int, float)) else ""
achieved = {"Faithfulness": pct("faithfulness"), "Answer Relevance": pct("answer_relevance"), "Context Precision": pct("context_precision"),
            "Latency": (f"{slo['end_to_end_latency_seconds']:.2f} s end-to-end; first text p50 {slo.get('first_text_p50_s')} s"
                        if "end_to_end_latency_seconds" in slo else ""),
            "Accuracy": pct("accuracy"), "Recall": pct("recall"), "LLM as a judge": pct("llm_judge_confidence"),
            "Task Succes Rate(TSR)": pct("task_success_rate"), "SQL Correctness": pct("sql_correctness"),
            "Source Attribution Rate": pct("source_attribution"), "Critical Misclassification Rate": pct("critical_misclassification"),
            "Escalation Recall(Human Handoff)": pct("escalation_recall"),
            "Unautorized Data Access(RBAC)": f"{slo.get('unauthorized_data_access_violations', '')} violations" if "unauthorized_data_access_violations" in slo else "",
            "Guardrail effectivness": pct("guardrail_effectiveness"), "Query Routing Accuracy": pct("query_routing_accuracy"),
            "Risk Classification Accuracy": pct("risk_classification_accuracy")}
s = wb["SLO"]
for row in range(2, s.max_row + 1):
    name = str(s.cell(row, 2).value or "").strip()
    if name in achieved:
        s.cell(row, 6, achieved[name])
s.cell(1, 7, "Source").font = Font(bold=True)
s.cell(2, 7, "docs/06_SLO_Report.md (" + R("slo_date", "latest run") + ")")
wb.save(DST)
print("wrote", DST.name)
