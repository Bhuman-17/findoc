# FinDoc bug log after v1.0.1 — v1.1 status (live at aff535f, 21 Nov 2026)

Source: the owner's `FinDoc_Bug_Log_after_v1.0.1.md` (20 Nov 2026). This file tracks each item's v1.1 status.
Fixes are general (no test question is special-cased); each fixed item has a regression test in
`backend/tests/unit/test_v11_*.py`. "Live" means re-checked on the deployed site (see QA_STATUS.md).

| ID | Sev | What | v1.1 fix | Test | Status |
|---|---|---|---|---|---|
| B-01 | P1 | ₹10 lakh Tata/Reliance + "check against our investment policy" → policy dump, no Board | A personal lump-sum decision (`board_intent.personal_decision`) is no longer captured by the policy/capstone path; it goes to the Investment Board, whose Compliance & Policy agent checks the proposed mix inside the memo. Named uploaded reports of listed companies are bound to Board v2 (`request_binding.named_report_decision`). | test_v11_phase1_bugs (b01, b16) | FIXED (live aff535f: handoff + Board memo with split; policy-pack 10% check added) |
| B-02 | P2 | Policy answers paste whole pages | Tried a question-matched line quote; a simulation on the 25 capstone policy cases showed 9 would lose required facts (rules sit in tables), so it was reverted. Needs a table-aware summariser. | simulation 21 Nov | KNOWN LIMITATION (v1.2: deferred; needs a table-aware summariser) |
| B-03 | P1 | "Share of revenue from top 5 customers" → adds Gross Margin + Operating Margin + EPS | Exact-table lane refuses a table that does not contain the question's subject (customers, segments…) and never adds/ranks rows of different unit kinds (%, per-share, money); the report text answers instead. | test_v11_phase1_bugs (b03) | FIXED (live 91e35f5: 31% / largest 9%, both wordings) |
| B-04 | P2 | Chart follow-up plotted YoY %, "2023.00" axis, `<br/>` and long "Missing" list | Chart builder charts reported amounts, not derived % columns (unless asked); labels cleaned (HTML, float years); same-unit rows only; one short "not shown" line. | test_v11_phase1_bugs (b04) | FIXED (source) |
| B-05 | P2 | "Rank these rows" → "confirm the metric" | Table follow-ups bind to the previous exact-table card (title + column); the metric follow-up resolver leaves them alone. | test_v11_phase1_bugs (b05) | FIXED (source) |
| B-06 | ? | Site not working on another laptop | Needs details from the owner (URL used, browser, error text or screenshot). | — | KNOWN LIMITATION (v1.2: deferred until the owner sends details) |
| B-07 | P3 | golden-50-v2 has 100 items | `scripts/evaluation/langfuse_slo_sync.py --dedupe` archived the 50 duplicates (50 active); dataset sync now reuses the original item ID per case. | dry-run + live apply 20 Nov 23:00 IST | FIXED (Langfuse) |
| B-08 | P3 | Duplicate docs | Done 20 Nov (ad6f647). | — | DONE |
| B-09 | P3 | Production guard looseness | Kept; new table uses the strict pg_has_role fence. | test_v11_checkpoint_guard | v1.2 |
| B-10 | P1 | RIL Q2 FY25 vs Tata Q1 FY27 growth "not comparable" | v1.2: quarterly/half-year reports get growth calculated from the same period of the previous fiscal year (stored revenue cells, same scope and unit; a printed % is never a substitute). Growth over different periods is shown side by side with a period-mismatch caveat and no "highest" claim; a report without calculable growth is named while the others are shown. | test_v12_b10_cross_period | FIXED (source, v1.2; live check after merge) |
| B-11 | P2 | Same PDF uploaded twice | Upload hashes the bytes; an existing report of this user with the same bytes returns a completed job pointing at it ("Already uploaded — opened the existing report"). | test_v11_phase1_bugs (b11) | FIXED (live aff535f: same bytes, other filename → "Already uploaded" in 0.6 s) |
| B-12 | P1 | Banyan answer named "Aster Foods Limited" | Output guardrail "company boundary": in a single-report answer, another of the user's companies that appears nowhere in the cited evidence is replaced by the selected report's company; recorded in the audit. | test_v11_phase1_bugs (b12) | FIXED (source; not reproducible via API — guard verified in tests and visible as guardrail:company_boundary in traces) |
| B-13 | P2 | Empty "3)", orphan "(Derived; inputs …)", "commentary:." | Final layout pass removes these leftovers and renumbers lists. | test_v11_phase1_bugs (b13) | FIXED (source + live re-tidy after the sentence filter) |
| B-14 | P1 | Compare ignores the question (balance sheet → revenue growth; margins missing) | Follow-ups that name a new topic are not rewritten to the previous metric; "growth and margins" goes to the hybrid answer with the calculated growth table on top. | test_v11_phase1_bugs (b14) | FIXED (live: growth table + margins; balance-sheet follow-up answered) |
| B-15 | P2 | Raw-rupee formula; "Live data" label on report figures | Formula shown in ₹ crore; report-derived figures labelled "From your reports". | test_v11_phase1_bugs (b15), designV2.test.mjs | FIXED (live: formula in ₹ crore; label is a UI change, build only) |
| B-16 | P1 | Board with Aster + Banyan attached fails ("unavailable report", schema) | Named companies are bound to the user's own reports before any model call; a model-invented report ID is replaced, never fatal. | test_v11_phase1_bugs (b16) | FIXED (live: intent binds both reports; memo favours Aster with pages) |
| B-17 | P2 | "FinDoc educational policy" ×7 in Board report pickers | Policy documents removed from company-report pickers; report display names used. | build | FIXED (source) |
| B-18 | P1 | "yes" after an offer → "outside scope" | Persistent conversation checkpoint stores the pending offer; "yes / ok / sure / go ahead / do it" executes it on the same topic. | test_v11_chat_checkpoint | FIXED (live: API and UI logout/login chains; "yes" executes the offer) |
| B-19 | P2 | XIRR "won't compute", $ example | XIRR added to the governed calculator (₹ default, labelled illustrative example); composer contract asks for ₹ and an offer instead of a refusal. | test_v11_chat_checkpoint (b19) | FIXED (live: XIRR 13.46% in ₹, labelled illustrative) |
| B-20 | P3 | Evidence card shows raw markdown table | Excerpts with markdown tables render as a small table (quote box and source cards). | designV2.test.mjs | FIXED (source, build) |
| B-21 | P3 | "Compare these two" button on the boundary refusal | Needs a scope switch on click (Selected only → Compare); not added blind overnight. | — | KNOWN LIMITATION (v1.2: deferred; the user switches scope to Compare manually) |
| B-22 | Feature | Ask about this under Compare/Portfolio | `POST /api/pages/ask` loads the user's own result server-side (job or history id); charts (bar/pie), what-if sell and riskiest holding are computed in code from the result's numbers; other questions answered by the model from the result only and number-grounded. UI: "Ask about this" card with examples, Download PNG, Add to dashboard for report comparisons. | test_v11_context_ask | FIXED (live: compare chart, sector pie, riskiest, what-if sell ITC) |
| B-23 | Question | Where upload stages and live data come from | Upload dialog: "What happens to my file?" explains Reading pages / Finding tables / Ready and that live prices come from public market data, never from documents. Markets already names its source. | build | FIXED (source) |
| B-24 | P3 | Old Langfuse run not visible | Documented (Langfuse v4 experiments) in 07. | — | NOTE |
| B-25 | P3 | No tests for B-01/B-02 | B-01 regression tests added. | test_v11_phase1_bugs | PARTLY (B-02 pending) |

Found while fixing (evaluator self-test, M-04): number grounding rejected "fell 14.6%" when the source said "−14.6%"
(sign mismatch). Fixed: magnitudes are compared; the self-test now scores 11/11 known-right/known-wrong cases correctly.

Independent review (Codex CLI, read-only, 20 Nov ~23:30 IST) of the v1.1 diff found 10 issues; all fixed before
deploy with tests: a TypeError in the new guardrail ledger when the research critic drops a sentence (would have
broken research answers), XIRR overflow for very long horizons, company guard checking only excerpts (now full
passages), explicitly signed figures (+14.6% vs -14.6%) now must match sign, stale checkpoint no longer used after a
failed write, XIRR example only when asked, |abs| kept in displayed formulas and currency taken from the report,
what-if uses the portfolio's own issuer limit (5% for high-risk) and handles a single holding, charts never mix %
and amount columns.

Also fixed after live checks (not in the original log): XIRR card HTTP 500 (d357cfc); a short follow-up in a reopened
report chat used the newest upload instead of the chat's report (UI E2E, fixed 91e35f5); "Selected only" question routed to
live quotes (NE-N05); structured answers without units (NE-E03); crore/lakh scales missing in number grounding.


## v1.2 controlled fixes (22 Nov 2026, branch feat/v1-layouts-slo)

One commit per fix, each with a regression test. Paid measurements (negative-edge re-run, judge-50) run on the
deployed API after the owner merges to release/11.

| Fix | What | Commit | Test |
|---|---|---|---|
| 1 | Hallucinated-number scorer v2: a number passes only if printed in the cited source or recomputed in one step from cited figures; v1 kept unchanged. Saved v1.1 answers re-scored (no model calls): rate 0.190 → 0.048 (1/21: NE-N05 quotes page-2 figures not in its cited pages). Published as `v1.2-negative-edge-scorer-v2-rescore`; `v1.1-openai-negative-edge` unchanged. | 9526ea3 | test_v12_scorer_v2 |
| 2 | Absent information: the first sentence says the report does not contain it (prompt rule 19; Langfuse findoc-answer-synthesis v23 = candidate, promote after merge); the sentence filter no longer removes that sentence. Refusal matched by meaning (evaluator self-test), not by the model's exact phrase. | 97aa63c | test_v12_refusal |
| 3 | EBITDA margin: derived at ingestion; calculated from stored rows for older reports in chat (incl. "growth and margins"); EBITDA and EBITDA Margin rows in Compare (derived in memory, never persisted). | 1a9e910 | test_v12_ebitda_margin |
| 4 | Unit labels: crore/lakh report figures read "₹ crore" / "₹ lakh", not "(INR)" (unit text, extraction scale, or stored-rupee/printed ratio; never guessed). | 746f4de | test_v12_unit_labels |
| 5 | B-10 cross-period growth comparisons (above). | e1a7c1a | test_v12_b10_cross_period |
| 6 | Context precision (controlled try): 3 composer passages for simple single-fact questions (was 6); 14/50 dev, 6/10 held-out affected. Kept only if judge-50 recall ≥ 0.75 and faithfulness ≥ 0.80, otherwise `retrieval_simple_fact_top_k = 0` and logged as a known limitation. | 9ea516a | test_v12_simple_fact_passages |

## v1.2 demo fixes (27 Nov 2026, branch feat/v1-layouts-slo; not merged to release/11 yet)

The newer bug-log file (B-26 … B-48) was not received as a file; these fixes follow the owner's written bug
descriptions in the 27 Nov task. One commit per fix, each with an offline regression test (no model or provider
calls). Rollback point for the owner: tag `pre-demo-rollback` = e114fc4 (release/11 before these fixes).

| ID | Sev | What | Fix | Commit | Test | Status |
|---|---|---|---|---|---|---|
| B-31, B-36 | P1 | "Shall I invest in gold?" → Board planned 100% Reliance | Gold/silver are a commodity asset class: the Board answers with a commodity view (one-year public price history, allocation view bounded by the profile caps, drivers, no prediction); never a stock, an earlier selection or the open report. Hard check: a Board mix above the profile's single-holding cap (45% balanced) that the user did not ask for is re-planned (cut to the cap, rest in cash) and the reason is shown. | 883c6d3 | test_v12_demo_board_commodity | FIXED (source) |
| B-37, B-38 | P1 | Same question → three different lanes | "Should / shall / can I invest in / buy X?" goes to the Investment Board by a fixed rule before any planner call (savings plans, calculations and firm decisions excluded). With a report selected, a gold question says gold is not in the report and uses public data. | ba2bca4 | test_v12_demo_routing_memory | FIXED (source); the general "question unrelated to the selected report" message beyond gold was not changed |
| B-32 | P1 | "So shall I invest in it?" lost the subject | "it / its / that" takes the subject of this conversation's previous exchange (owner-scoped history only); the Board receives the resolved objective. | ba2bca4 | test_v12_demo_routing_memory | FIXED (source) |
| B-34 | P1 | "What do I do now?" went straight to the Board | Continues from the last answer (2-3 research-only next steps) or asks one short question in a new chat. | ba2bca4 | test_v12_demo_routing_memory | FIXED (source) |
| B-43 | P1 | Fixed, repeated chit-chat replies | Conversation agent (agent 13): model-written reply from the versioned prompt `findoc-conversation-agent` (Langfuse v1 published as `candidate`, promote to production after the merge; local fallback until then), 1-3 sentences, uses chat memory; off-topic questions are still blocked by the scope guardrail and declined in the agent's words. +6 cases in findoc-negative-edge-v1 (NE-C01…C06, case_type `conversation`; 35 items). | 62ac927 | test_v12_conversation_agent | FIXED (source) |
| B-48 | P1 | Voice input transcribed in another language | ElevenLabs Scribe is pinned to English (`languageCode: 'en'`; Scribe takes ISO-639 codes, so en-IN is not valid there). | ea61f02 | voiceLanguage.test.mjs | FIXED (source) |
| B-39 | P2 | "Will gold go up or down?" | One-year trend, drivers and an explicit "no prediction"; runs before the scope gate (which had refused it as off-topic). | 89adfb9 | test_v12_demo_routing_memory | FIXED (source) |
| B-40 | P2 | News intent vs "rate" | Partly: gold/silver questions, including news, now pass the scope gate without a classifier call. The news-vs-rate routing itself needs the bug-log details to reproduce. | 89adfb9 | test_v12_demo_routing_memory | PARTLY |
| B-41 | P2 | Duplicate news items | The same article (canonical URL or headline) from several searches is listed once. | 7a611a9 | test_v12_news_dedup | FIXED (source) |
| B-46 | P2 | Account menu cut off at the left edge | Menu anchored to the account card's left edge, inside the sidebar; checked with Playwright at 1366×768 and 390×844. | 5366ea4 | loginLayout.test.mjs | FIXED (source) |
| B-47 | P2 | Sign-in icon above the label | A laptop-height rule for the robot also hit the button icon; scoped to the robot. Checked at 1366×768 and 390×844. | 5366ea4 | loginLayout.test.mjs | FIXED (source) |
| B-33, B-35, B-44, B-27 | P2 | Step labels, date format, RIL revenue layout, ₹ crore labels | Not changed: the bug-log details were not received, so no blind change was made before the demo (B-27 is probably covered by v1.2 fix 4, 746f4de). | — | — | DEFERRED |
| B-26 … B-30, B-42, B-45 | ? | — | Not in the 27 Nov task. | — | — | NOT TRIAGED |
