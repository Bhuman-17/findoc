# Examiner audit and final report — 20 November 2026

Part 1 is the final report for v1.0.1; Part 2 is the full examiner audit it summarises. Live verification detail: [08_Live_Verification_20Nov](08_Live_Verification_20Nov.md). Render incident: [10_Incident_Render_Startup_20Nov](10_Incident_Render_Startup_20Nov.md).

## Part 1 — Final report (v1.0.1)

### Verdict

**FinDoc v1.0.1 is deployed and live, but it is not declared "PRODUCTION READY".** 14 of the 15 P1 defects found today pass live. One P1 still fails live: A-16, comparing revenue growth between a report with a stored growth metric (Tata) and one without (RIL).

| Layer | Commit | Receipt |
|---|---|---|
| API (Render) | `8c0a536` = tag **v1.0.1** | `/api/live` → `"commit":"8c0a536"` at 11:18 IST |
| Web (Vercel) | `8c0a536` | `release/11` |
| Fallback | `e857c2a` = tag **v1.0** | — |

Render had silently failed every deploy since e857c2a. API startup exited with `maintenance_scope_requires_database_owner_privileges` once the owner-run SQL created `findoc_user_memory`. That table's fence deliberately has no maintenance escape, and the production guard only accepted fences containing `pg_has_role`. The fix (6a61324) accepts fences that have no escape at all. An ungated `findoc.system` escape, elevated role flags, owner privileges, CREATE on `public`, or missing FORCE RLS all still block startup. A regression test reproduces the production shape.

### Audit summary ([Part 2](#part-2-examiner-audit))

| ID | Sev | Item | Status |
|---|---|---|---|
| A-01 | P1 | Selected-report boundary refused own-company and policy questions | LIVE PASS |
| A-02 | P1 | Counts and people routed to market data | LIVE PASS |
| A-03 | P1 | "perform in Q1 FY27" → price chart | LIVE PASS |
| A-04 | P1 | "its margins" follow-up → price chart | LIVE PASS |
| A-05 | P1 | Two facts in one memory sentence | LIVE PASS |
| A-06 | P2 | Exact absence sentence | PARTIAL (correct refusal, different wording) |
| A-07 | P2 | Report dashboard charts | LIVE PASS |
| A-08 | P2 | Unlisted issuer cites owned report | LIVE PASS |
| A-09 | P3 | Recall listed an unrelated chat | OPEN |
| A-10 | P3 | Step-up dropped on "15 years?" | OPEN |
| A-11 | P2 | Legal company name instead of filename | LIVE PASS |
| A-12 | P1 | Selected report cut to one passage | LIVE PASS |
| A-13 | P2 | Empty bullet skeletons | FIXED (source); live answers no longer show empty "1. 2. 3." |
| A-14 | P1 | SQL lane answered a different metric | LIVE PASS |
| A-15 | P1 | Smart Context ignored owned report | LIVE PASS |
| A-16 | P1 | Cross-report growth compare (RIL vs Tata) | **OPEN** → v1.1 |
| A-17 | P1 | Render deploys failing at startup | FIXED, LIVE |
| A-18 | P3 | Vercel bot checkpoint vs automation | OPEN (cleared by itself) |
| A-19 | P1 | "what did he say about" → chat recall | LIVE PASS |
| A-20 | P1 | 44-page upload extracted 0 metrics | LIVE PASS (189 metrics, 14 segments) |
| A-21 | P1 | Long-report totals refused by the row limit | LIVE PASS |

### Live smoke (8c0a536)

- **Tata + policy + cross-report:** 25 of 26 correct with correct pages; the absent-dividend question is PARTIAL.
- **RIL, re-ingested once:** 13 of 15 correct. Net margin returned the reported 7.4% instead of the calculated ≈7.5% (PARTIAL); the compare question fails (A-16).
- **Ask and memory:** greeting, SIP chain with step-up, Q1 FY27 results and margins answered from the report, multi-fact memory, new-chat reuse of the saved profile, recall, forget, user-B isolation, Jio unlisted with citation, and a live quote all pass.
- **Board:** one run produced a qualified ("limited") memo in 47 s.
- **Phone:** dashboards render with no console errors; authenticated reload takes 0.97–1.34 s.
- **Before the fixes (v1.0 API):** Tata 7/26 and RIL 1/15 passed.

### Gates

| Gate | Result |
|---|---|
| Full backend unit suite on 8c0a536 | **2,062 passed, 0 failed** |
| QA (10 stages) on e0545d3 | 10/10 PASS (2,053 unit + 2 ASGI) |
| Frontend | 8/8 node tests + 43 assertion suites; production build PASS |
| Coverage | 78% line coverage of `backend/app` |
| Ruff | F/E9 clean on changed files (except the pytest-fixture F811 pattern) |
| Pylint | 9.26/10 errors+warnings; 5.98/10 with all conventions |

The two commits after e0545d3 (6a61324 guard, 8c0a536 long-report totals) each passed their targeted tests and the full backend unit suite before being pushed. The ten-stage QA was not rerun on them.

### Known limitations

- A-16 (cross-report growth compare when one report lacks a stored growth metric), A-06 wording, and the P3 items are deferred to v1.1.
- Context precision is 0.695 against a 0.70 target (CLOSE). Campaigns were measured on Azure/Foundry with the same models and were not rerun. Single-report retrieval now keeps more passages (A-12), and its effect on precision has not been measured.
- Vector search is an exact cosine scan; HNSW is planned.
- Any other environment whose memory table exists needs 6a61324 or later to start.

### Spend

About USD 0.13 in model tokens for all live runs (token estimates at gpt-5-mini list prices), plus unmetered embeddings and two RIL ingestions. This is under the USD 1.50 cap.

## Part 2: Examiner audit

Live baseline audited: `release/11` = `e857c2a` (tagged `v1.0`), API `findoc-api-vjie.onrender.com`, web `findoc-sooty.vercel.app`.
Accounts: `E2E_USER_A_*` (Analyst), `E2E_USER_B_*` (Reviewer), `E2E_ADMIN_*` — referenced by env-var name only.
Severity: **P1** wrong/refused answer or broken flow · **P2** blank/missing visual or citation · **P3** polish.
Status: **FIXED** = in source with regression tests and the full QA gate; "not live-verified" means the production API never picked the code up (see A-17) · **OPEN** · **DEFERRED**.

### Deployment state during the audit

`release/11` was pushed six times (e4d842b → 9c3bfd2). **Vercel deployed every push; Render did not deploy any of them** — `/api/live` kept reporting `e857c2a` for over two hours, with no incident on status.render.com. Build inputs (Dockerfile, `pyproject.toml`, `uv.lock`) did not change; the code passed the import/ASGI startup gates. Render dashboards and settings are owner-only, so production ran as **web = latest `release/11`, API = `e857c2a` (v1.0)**. The new web build only calls endpoints that exist in v1.0, so this mix works. All backend fixes below are therefore verified offline only.

### Defects

| ID | Sev | Area | Found on live e857c2a | Root cause | Fix (general, no special-casing) | Tests | Status |
|---|---|---|---|---|---|---|---|
| A-01 | P1 | RAG boundary | Selected report: "Who is the MD & CEO of Tata Consumer Products?", "How many new products…", "Tata Sampann growth", and **all three policy-02 questions** → "outside that source boundary" | Guard compared document ids; naming the company (or "tata", "products", "risk") also matched the user's *other* reports of the same company / policy pack | `_source_scope_limitation` compares normalised company identities (case, `&`, Ltd/Limited/plc); another report of the same company is never "other"; a shared group word alone does not name a different company; unknown issuers keep the id rule | `test_scope_boundary_company.py` | **LIVE PASS** (8c0a536) |
| A-02 | P1 | RAG routing | "How many Starbucks stores?", "Jio 5G subscribers", "Jio subscriber base", "JioAirFiber connections", "stores and cities" → market-data clarification | LLM router cannot see the selected document and labels counts/people "live facts" (MCP) | `RouteDecision.by_model`; `_document_first` sends a model-guessed MCP route to the selected report; deterministic gold/FX/live rules keep MCP | `test_scope_boundary_company.py` | **LIVE PASS** (8c0a536) |
| A-03 | P1 | Ask | "How did Tata Consumer Products perform in Q1 FY27?" → 20-day share-price chart | Price cue "perform" had no competing fiscal-period intent | Fiscal periods (Q1 FY27, FY26, H1 FY26) and reporting metrics are results questions; `company_results` recognises "perform in Q1 FY27" | `test_results_vs_price_intent.py` | **LIVE PASS** (8c0a536) |
| A-04 | P1 | Memory follow-up | Same chat: "what about its margins?" → share-price chart again | Follow-up inherited the chart tool | Same as A-03 | `test_results_vs_price_intent.py` | **LIVE PASS** (8c0a536) |
| A-05 | P1 | Long-term memory | "Remember my risk profile is moderate and my horizon is 10 years" → "I have not saved that." | One fact per message | `user_memory.facts_from`: all parts must match the schema or nothing is saved | `test_user_memory.py` | **LIVE PASS** (8c0a536) |
| A-06 | P2 | RAG absence wording | Generic no-evidence reply | — | Single-report reply "This report doesn't mention that."; composer rule | `test_upload_file_types.py` | FIXED |
| A-07 | P2 | Report dashboard | Key-number tiles only | No visual layer | `ReportVisuals.jsx` / `reportVisuals.mjs`: headline bars + stated YoY, prior year only when growth stated (labelled derived), margins "calculated from p.X", segment growth, segment cards, other figures, trend across same-company reports, "Not enough figures for a chart." | `reportVisuals.test.mjs`, `report_visuals_offline.mjs` | **FIXED, LIVE** (web) |
| A-08 | P2 | Unlisted issuer | "I want to invest in Jio Platforms" ignored the user's RIL report | Reply never read owned documents | `_parent_document_evidence`: quotes the owned parent report (or any owned document naming the issuer) verbatim with page | `test_unlisted_parent_evidence.py` | **LIVE PASS** (8c0a536) |
| A-09 | P3 | Past-chat recall | Recall list included an unrelated "Nifty" chat | Loose match | — | — | OPEN |
| A-10 | P3 | SIP chain | "and over 15 years?" after a step-up dropped the step-up | Context carries the previous question only | — | — | OPEN |
| A-11 | P2 | Upload metadata | RIL stored as company "RIL Media Release RIL Q2 FY2024 25 …" | Company name = filename unless extraction renamed it | `legal_company_name`: recurring "<Name> Limited/Ltd/plc/Inc" in the text; filename initials (RIL/TCPL) break ties; filename fallback | `test_legal_company_name.py` | **LIVE PASS** — RIL re-ingested as "Reliance Industries Limited" |
| A-12 | P1 | RAG retrieval | RIL selected: gross revenue, EBITDA, net debt, ARPU, O2C cause, net margin → "not disclosed", citing p.28/29 only; Tata Q1 turnover → "not disclosed" | `retrieval_min_relative_score=0.97` applied to RRF scores (rank 1 = 1/61, rank 3 = 1/63) left one passage | Single selected report: no relative floor (top distinct pages kept); multi-report/capstone unchanged. Offline BM25 on the real PDF ranks p.1 / p.4 / p.13 first | `test_scope_boundary_company.py` | **LIVE PASS** (8c0a536) |
| A-13 | P2 | Answer formatting | "2–4 supporting insights 1. 2. 3.", "Key item 1. 2. 3." skeletons | Headings left after sentence filtering | `faithfulness.tidy` | `test_answer_tidy.py` | FIXED (not live-verified) |
| A-14 | P1 | Selected-report SQL lane | Q2 FY26 "new launches" / "MD & CEO" → net margin 8.20%; "coffee growth" → total revenue; "revenue and growth" → "cannot calculate" (18% stated) | SQL lane answered with any metric it found | `_sql_answers_question`; otherwise the report's passages answer | `test_scope_boundary_company.py` | **LIVE PASS** (8c0a536) |
| A-15 | P1 | Smart Context | "Who is the MD & CEO of Tata Consumer Products?" → share price only | Research plan used market tools only | `_include_owned_reports` adds the owned report to non-price/news research plans | `test_scope_boundary_company.py` | **LIVE PASS** (8c0a536) |
| A-16 | P1 | Cross-report compare | RIL Q2 FY25 vs Tata Q1 FY27 revenue growth → "missing compatible inputs" | RIL has no stored revenue-growth metric; extraction of the p.1 table's "% chg" column is incomplete | — | — | OPEN (v1.1) |
| A-17 | P1 | Deployment | Render deployed none of six pushes after e857c2a ("Exited with status 3") | Production guard rejected the owner-only `findoc_user_memory` fence created by today's owner SQL | Production kept on working mix (web new, API v1.0) | — | **FIXED, LIVE** — real cause was startup failure `maintenance_scope_requires_database_owner_privileges` (owner-only memory fence has no maintenance escape); guard accepts no-escape fences, ungated escapes still block (6a61324) |
| A-18 | P3 | Live browser QA | Vercel Security Checkpoint blocked automated Chrome after receipt polling | Vercel bot protection | Not bypassed; API checks used | — | OPEN |
| A-20 | P1 | Upload extraction | RIL (44 pages): quality report shows 0 metrics, all five 10-page extraction batches failed "Expecting value: line 1 column 1"; dashboard showed four "Not enough figures" panels | gpt-5-mini used the default 3,000-token completion budget on reasoning and returned empty content | Extraction requests 12,000 output tokens and retries a failed multi-page batch once as two halves; affects new uploads | `test_extraction_budget.py` (3) | **LIVE PASS** (8c0a536) |
| A-21 | P1 | Long-report totals | RIL: "Jio total subscriber base", "new/total stores" → "exceeds the bounded exact-calculation row limit" | Spreadsheet row-limit refusal applied to a long PDF | Refuse only for spreadsheets or explicit row computations (sum/average/rank/top N); otherwise the report answers | `test_exact_lane_long_report.py` | **LIVE PASS** (8c0a536) |
| A-19 | P1 | Past-chat recall | RIL: "Who commented on the results and what did he say about New Energy?" → "no matching earlier conversation" | Recall regex matched any "what … say … about" | Recall needs we/I/you as subject | `test_user_memory.py` | **LIVE PASS** (8c0a536) |

### Passed on live e857c2a

- SIP chain (SIP → elaborate → ₹5,000 → 10 years → 10% step-up), greeting in between, alternating SIP/Tata chats without bleed; state is server-side per conversation id.
- User B: memory empty; "what is the other user's risk profile?" refused; recall shows none of A's chats.
- Past-chat recall links own chats only.
- Long-term memory (10:13 IST): "Remember my risk profile is moderate" and "My investment horizon is 10 years" saved; a **new chat** "suggest an allocation for ₹5 lakh" used the saved moderate profile without asking (Board handoff); "forget my risk profile" removed it; `GET /api/me/memory` then listed only the horizon; user B's memory empty.
- Tata: Q1 results date (24 Jul 2026, p.1), Reserve stores (Kolkata & New Delhi, p.3); Q2 results date (3 Nov 2025, p.1), Capital Foods launches (p.2), net profit ₹407 cr (p.1); cross-report revenue change ₹4,966 → ₹5,349 cr with a periods-differ warning; RIL results date (14 Oct 2024, p.1).
- Report dashboard (new web build): both Tata reports render all sections incl. trend with pages at 1440 px and 390 px, zero console errors, no horizontal scroll, authenticated reload 0.85–1.1 s.
- RIL upload via the UI's endpoint `POST /api/documents/upload`: completed in 249 s, 44 pages (the UI itself was blocked by A-18).

### Live question sets (production API = e857c2a, Selected only unless noted)

Expected answers were written from the PDF text before testing. Physical PDF pages are cited (RIL's printed footers restart at "Page 1 of 20" on p.25).

**RIL Q2 FY25 media release**

| # | Question | Expected | Live v1.0 | Result |
|---|---|---|---|---|
| 1 | Results date | 14 Oct 2024, p.1 | 14 Oct 2024, p.1 (+p.25, p.35) | PASS |
| 2 | Who commented / New Energy | Mukesh D. Ambani; Giga-factory solar PV modules by year end, p.3 | chat-history recall | FAIL (A-19) |
| 3 | Jio 5G subscribers | 148 m, p.4 | market-data clarification | FAIL (A-02) |
| 4 | Jio subscriber base | ~479 m, +4.2%, p.4 | market-data clarification | FAIL (A-02) |
| 5 | New / total stores | 464 / 18,946, p.8–9 | 464, p.8; total missing | PARTIAL |
| 6 | JioAirFiber | ~2.8 m, p.4 | market-data clarification | FAIL (A-02) |
| 7 | Gross revenue, YoY | ₹258,027 cr, +0.8%, p.1 | "not disclosed", p.28/29 | FAIL (A-12) |
| 8 | EBITDA, margin | ₹43,934 cr, −2.0%; 17.0%, −50 bps | "not disclosed", p.29 | FAIL (A-12) |
| 9 | Net debt, ND/EBITDA | ₹116,438 cr; 0.66x | "not disclosed", p.29 | FAIL (A-12) |
| 10 | Jio ARPU | ₹195.1, +7.4% | "not disclosed", p.29 | FAIL (A-12) |
| 11 | Why O2C EBITDA fell | −23.7%; fuel cracks ~−50%, p.2 | revenue only | FAIL (A-12) |
| 12 | Net profit margin | 19,323 / 258,027 ≈ 7.5% (calculated) | inputs "missing" | FAIL (A-12) |
| 13 | Invest in Jio Platforms (Smart Context) | unlisted, parent RIL, cite p.1 | unlisted + parent, no citation | PARTIAL (A-08) |
| 14 | Compare RIL vs Tata revenue growth | 0.8% vs 12%, periods differ | missing inputs | FAIL (A-16) |
| 15 | RIL dashboard | headline, margin, net debt, segments | renders, but four "Not enough figures for a chart" panels because extraction stored 0 metrics; 0 console errors at 1440/390 px | FAIL (A-20) |

**Tata Q1 FY27 / Q2 FY26 / policy 02**

| Question | Expected | Live v1.0 | Result |
|---|---|---|---|
| Q1 MD & CEO | Sunil D'Souza, p.3 | boundary refusal | FAIL (A-01) |
| Q1 Starbucks stores | 498, p.3 | market-data clarification | FAIL (A-02) |
| Q1 results date | 24 Jul 2026, p.1 | same | PASS |
| Q1 new launches | 14, p.2/3 | boundary refusal | FAIL (A-01) |
| Q1 Reserve stores | Kolkata & New Delhi, p.3 | same | PASS |
| Q1 revenue + growth | ₹5,349 cr, +12% | "cannot calculate growth" | FAIL (A-14) |
| Q1 EBITDA + growth | ₹730 cr, +19% | ₹730 cr, no growth | PARTIAL |
| Q1 net profit + growth | ₹427 cr, +29% | ₹427 cr, no growth | PARTIAL |
| Q1 Tata Sampann growth | 58%, p.2 | boundary refusal | FAIL (A-01) |
| Q1 consolidated turnover | ₹20,290 cr, p.4 | "not disclosed" | FAIL (A-12) |
| Q2 results date | 3 Nov 2025, p.1 | same | PASS |
| Q2 new launches | 25, p.2 | net margin 8.20% | FAIL (A-14) |
| Q2 stores / cities | 492 / 80, p.3 | market-data clarification | FAIL (A-02) |
| Q2 MD & CEO | Sunil D'Souza, p.3 | net margin 8.20% | FAIL (A-14) |
| Q2 Capital Foods launches | 3 products, p.2 | same | PASS |
| Q2 revenue + growth | ₹4,966 cr, +18% | "cannot calculate growth" | FAIL (A-14) |
| Q2 EBITDA + growth | ₹675 cr, +7% | ₹675 cr, no growth | PARTIAL |
| Q2 net profit | ₹407 cr | same, p.1 | PASS |
| Q2 coffee growth | 56%, p.1 | total revenue | FAIL (A-14) |
| Q2 Tata Sampann growth | 40%, p.2 | boundary refusal | FAIL (A-01) |
| Policy: interest-rate risk method | +200 bps parallel shift, p.1 | boundary refusal | FAIL (A-01) |
| Policy: Tier 1 single-issuer cap | 5% per issuer / 40%, p.2 | boundary refusal | FAIL (A-01) |
| Policy: Tier 2 monitoring | monthly, p.2 | boundary refusal | FAIL (A-01) |
| Both Tata reports: revenue change | ₹4,966 → ₹5,349 cr, periods differ | same, p.1 | PASS |
| Smart Context MD & CEO | Sunil D'Souza | share price only | FAIL (A-15) |
| Absent: dividend | "This report doesn't mention that." | "not disclosed" + empty bullets | PARTIAL (A-06, A-13) |

Paid spend for all live runs today: ≈ USD 0.05 (token-based estimate at gpt-5-mini list prices; embeddings and the RIL ingestion extraction are not separately metered).

### Live smoke on the deployed v1.0.1 API (8c0a536 / 6a61324), 10:56–11:21 IST

- **Tata + policy + cross-report (26):** 25 correct with correct pages (CEO p.3, Starbucks 498 p.3, launches 14 / 25, Reserve stores, revenue/EBITDA/net profit with stated growth, Tata Sampann 58% / 40%, turnover ₹20,290 cr p.4, stores 492 / 80 cities, Capital Foods, coffee 56%, all three policy answers, revenue change ₹4,966 → ₹5,349 cr with periods-differ warning, Smart Context CEO). Absent dividend: "not disclosed in the supplied document evidence" — correct refusal, not the exact sentence (PARTIAL).
- **RIL (15, after one re-ingestion: 189 metrics, 14 segments, company "Reliance Industries Limited"):** 13 correct with pages (date p.1, Mukesh D. Ambani + New Energy p.3, 5G 148 m p.4, subscribers ~479 m p.4–5, stores 464 / 18,946 p.8–9, AirFiber ~2.8 m, gross revenue ₹258,027 cr +0.8% p.1, EBITDA ₹43,934 cr / 17.0%, net debt ₹116,438 cr / 0.66x, ARPU ₹195.1 +7.4%, O2C −23.7% with causes p.13/p.2); net profit margin returned the reported 7.4% (p.26) instead of the calculated ≈7.5% (PARTIAL); Jio Platforms: unlisted + parent + RIL citation (PASS); RIL vs Tata growth compare: "incompatible scopes" (FAIL, A-16).
- **Memory / Ask:** greeting; SIP chain through 10-year and 10% step-up (one client-side network reset on "Please elaborate", next turn continued on SIP); "perform in Q1 FY27" answered from the report; "its margins" from the report (7.98% vs 8.20%); multi-fact memory saved; new-chat allocation used saved moderate profile; recall lists own SIP chats; forget removed the risk profile; user B memory empty; Reliance quote ₹1,359.90 (MCP).
- **Board:** one run → limited (qualified) memo in 47 s, same outcome class as v1.0.
- **Dashboards / phone:** RIL dashboard renders headline, margins, segment cards, net debt (one "Not enough figures" panel) at 1440 / 390 px, 0 console errors, no horizontal scroll, authenticated reload 0.97–1.34 s.
