# Release notes: v1.0 → v1.4.2

Dates and items are taken from the git history of `release/11` (the branch Render and Vercel deploy). Each version keeps its own validation evidence; later versions do not re-certify earlier numbers.

| Version | Date | Commit | Theme |
|---|---|---|---|
| **v1.4.2** | 13 Dec 2026 | `87b2363` (merges `33dc423`) | Model moved to gpt-5.4-mini (OpenAI retired gpt-5-mini on 11 Dec 2026); router tool-call fix |
| v1.4.1 | 1 Dec 2026 | `c7b891b` (merges `7beeceb`) | Chart tooltip crash fix, chart and app error boundaries, WebGL context restore |
| v1.4 | 1 Dec 2026 | `ec5e074` (merges `d496483` Mobile v3 and `ec5e074` Mobile v3.1) | Premium simple phone layout, boot animation, sign-in scroll fix, top-gainers price fix, iPhone text visibility fix |
| v1.3 | 29 Nov 2026 | `2c39851` (merge of `782f4ad`, `3992cf3`, `66a0fd3`) | Mobile v2: phone and tablet layout; desktop unchanged |
| v1.2 | 22–28 Nov 2026 | `fe4380b`, `8448ba7`, `fd14b7e`, `80d262e` | Demo fixes, Conversation agent (agent 13), human-review email and shared review queue |
| v1.1 | 20–22 Nov 2026 | `d357cfc` … `1a8c153` | Mentor review M-01…M-10: chat memory, SLO config with SLOs #17–19, guardrail tracing |
| v1.0.1 | 20 Nov 2026 | `8c0a536` | Examiner-audit fixes; OpenAI API direct |
| v1.0 | 20 Nov 2026 (code of 19 Nov) | `e857c2a` | First production release |

## v1.4.2 (13 Dec 2026): gpt-5-mini → gpt-5.4-mini

OpenAI retired `gpt-5-mini` on 11 Dec 2026, so FinDoc moved to `gpt-5.4-mini` ([ADR-23](03_ADR.md)).

- Chat, Board, extraction and the evaluation judge use `gpt-5.4-mini` (`OPENAI_LLM_MODEL`; code default and `.env.example`). Embeddings are unchanged (`text-embedding-3-small`, 1536-d), so no report is re-embedded.
- **Fix found while migrating:** gpt-5.4-mini rejects function tools with `reasoning_effort` other than `none` on Chat Completions (HTTP 400). The front-door router now sends `none` for its tool-calling step; every other call keeps `low`. No `temperature`/`top_p`/`max_tokens` is sent.
- Cost ledger defaults: USD 0.75 input / 4.50 output per 1M tokens (gpt-5-mini was 0.25 / 2.00).
- Prompts, retrieval and SLO thresholds are unchanged. SLO results on gpt-5.4-mini: [06_SLO_Report.md](06_SLO_Report.md).
- Validation: QA gate 10/10, frontend 34 files / 61 tests; live on `87b2363`: document question with page citation, 1-year chart, two Investment Board memos, 0 console/page errors, 0 failed model operations.

## v1.4.1 (1 Dec 2026): chart tooltip crash fix

- **Crash**: moving the mouse over a daily-closes chart threw "Cannot read properties of undefined (reading 'unit')" and the uncaught error unmounted React (blank screen). Recharts passes the series *name* to the tooltip formatter, not its dataKey; the code turned the name into an index (`NaN`) and read `.unit` from nothing. Present since v1.3.
- **Fix**: `seriesIndex` / `seriesTooltip` in `frontend/src/features/chat/answerCards.mjs` find the series by dataKey, then name; a series without a unit shows a plain number; the formatters never throw.
- **Error boundaries**: each chart is wrapped in `ChartBoundary` ("Chart unavailable", the rest of the answer stays); the app is wrapped in `AppErrorBoundary` ("Something went wrong" with Reload).
- **3D mascot**: `FinMascot3D` handles `webglcontextlost` / `webglcontextrestored` without throwing.

Validation: QA gate 10/10; 61 frontend tests incl. `chartTooltip.test.mjs`; Playwright Chromium 1440 px, 20 s of mouse sweeps over the chart: v1.4 build 1 page error and an empty `#root`, v1.4.1 build 0 errors with the tooltip showing. Live on `c7b891b` (Vercel `build.json`), `/api/live` 200.

## v1.4 (1 Dec 2026): premium simple mobile layout, boot animation and three fixes

Phones and small tablets (<= 768 px); desktop (>= 1024 px) and the v1.3 tablet range are unchanged. Design: [design/mobile_v3](design/mobile_v3/) (`6f3417f`) simplified to [design/mobile_v3_1](design/mobile_v3_1/) (`ce09d6f`).

- **Simple phone layout**: Ask is a chat thread (blue user bubble on the right, Fin's answer as plain text, one row with a "Sources · n" chip and copy / evidence / how-I-worked-it-out icons, follow-ups in one scrolling row); one-pill composer (+ menu: attach, documents scope, dictation, PDF, memory, voice); Ask home with three starters and recent chats; headers with a title and at most two icons (profile on More); Markets Gainers / Losers switch; Board with one question box, an "Options" link and "How it works"; More grouped Tools / Team / Settings; flat cards, 44 px touch targets, design tokens for dark and light.
- **Boot animation** (all sizes): the FinDoc logo intro is inline in `frontend/index.html`, so it paints before the app loads; one 1.6 s pass, leaves when the app has mounted (hard cap 4 s), once per browser session, skipped for signed-in users, static for reduced motion, removed from the page afterwards.
- **Sign-in scrolls on phones** (it could not scroll at 390, 360 or 768 px); Sign in is pinned above the safe area.
- **Top-gainers fix**: Markets listed Tech Mahindra at +95.60 % (₹1,813.90) because Yahoo's headline price was still on the old basis after a corporate action while the daily bars were already adjusted; the day change now comes from one price basis (regression test `backend/tests/unit/test_markets_top_gainers_basis.py`).
- **iPhone text visibility fix**: the user's own chat bubble text was unreadable (1.22:1 dark, 1.12:1 light in WebKit) because v1.3 drew an inverted bubble whose inner text colour v3 did not reset. The bubble is now white on #2F6FE8 (4.61:1) with `-webkit-text-fill-color`; the composer input sets the theme text colour the same way.

Validation: QA gate 10/10; 57 frontend tests incl. `mobileV3.test.mjs` and `mobileV31.test.mjs` (contrast >= 4.5:1 in light and dark); Playwright WebKit (iPhone 13) and Chromium at 390 px, light and dark, 13 screens each with a typed and sent message: no horizontal scroll, no tap target under 44 px, no clipped or tiny text; desktop 1440 px: 23 of 25 screens pixel-identical, 2 animation-only. Live on `ec5e074` (WebKit, 390 px): "Hi" bubble and typed text readable in light and dark, splash plays once and is removed, sign-in scrolls, `/api/live` 200.

## v1.3 (29 Nov 2026): Mobile v2

Layout and visual change only: no feature, data, chart, history, role or action was removed or hidden. Desktop (≥ 1024 px) renders as before.

- **Phone and tablet shell** (`782f4ad`): header on every page; bottom tab bar Ask · Markets · Board · Portfolio · More; the More page lists Compare, My reports, Review queue (Reviewer/Admin), Admin console (Admin), Evaluation Lab, theme, upload, refresh, token usage and sign-out with the same role checks as desktop; chat history as a slide-in drawer; composer pinned above the tab bar with safe-area insets; evidence inspector as a bottom sheet; modals full-screen; charts responsive with tap-to-expand; wide tables scroll inside their own box; touch targets ≥ 44 px. Design source: [design/mobile_v2](design/mobile_v2/).
- **Chart polish** (`3992cf3`): Ask chart legends keep the % change on one line with the source badge under it; long chart titles show one line with an ellipsis and the full title on tap.
- **No hidden overflow** (`66a0fd3`): scorecard tables keep their screen-reader labels inside the table; Compare face-off values wrap at 360 px; chart lines stay inside their chart.

Validation: QA gate 10/10 on `66a0fd3`; 31 frontend suites pass (including `frontend/src/app/mobileV2.test.mjs`); screenshot audit at 390 × 844 and 360 × 800 clean on 24 screens each (no page-level horizontal scroll, tap targets ≥ 44 px, text ≥ 11 px); desktop 1440 px before/after: 21 of 23 screens pixel-identical, the other two differ only by animation (Markets ticker, Architecture flow).

## v1.2 (22–28 Nov 2026): demo fixes, Conversation agent, human review

**22 Nov: answer-quality fixes**
- Negative/edge scorer v2: a number must be printed in, or recomputed from, the cited figures (`9526ea3`).
- Absent-information answers say so first; the sentence filter no longer removes them (`97aa63c`).
- EBITDA margin extracted at ingestion, calculated for older reports in chat and shown in Compare (`1a9e910`).
- Report figures in crore/lakh read "₹ crore" / "₹ lakh" (`746f4de`); cross-period growth comparisons answer with a period-mismatch caveat instead of refusing (B-10, `e1a7c1a`); 3 composer passages for simple single-fact questions (`9ea516a`).

**27 Nov: demo fixes (bug log B-31 … B-48)**
- **Conversation agent (agent 13, B-43, `62ac927`):** greetings, small talk and off-topic declines are written from the versioned prompt `findoc-conversation-agent` (local fallback); the scope guardrail still decides what is out of scope.
- "Should I invest/buy X" always goes to the Investment Board; "it/its/that" takes the previous subject; vague follow-ups continue from the last answer or ask one short question (B-32/B-34/B-37/B-38, `ba2bca4`, `1aa0cc2`).
- The Board answers gold/silver with a commodity view (price history, caps, no prediction); a hard 45 % single-holding check re-plans over-cap mixes (B-31/B-36, `883c6d3`); "Will gold go up or down?" answers with the one-year trend and drivers, without a prediction (B-39/B-40, `89adfb9`).
- The same news article is listed once (B-41, `7a611a9`); voice input is always transcribed as English (B-48, `ea61f02`); account menu and Sign in layout fixes (B-46/B-47, `5366ea4`).
- Plain "what does the policy say" questions get a written answer with limits and evidence (`ea10611`); the "Load samples" starter reference verifies on Linux and Windows checkouts (`f1e646b`).

**28 Nov: human review**
- **Handoff email** (`86d3245`): a decision-review case (`FD-…`) sends one background email to `SUPPORT_EMAIL` with the existing SMTP settings; the user appears only as a hashed id; fails open; behind `HANDOFF_EMAIL_ENABLED` (default off).
- **Shared review queue** (`d6b71b8`): Reviewer and Admin roles list every human-review case and set a status and a note; the analyst sees both on their "Human review opened" box; analysts still see only their own cases. RLS policy: [sql/v12_review_queue.sql](sql/v12_review_queue.sql).

Validation: QA gate 10/10 on each merge; v1.2 negative/edge rescore 30/35 (scorer v2, Langfuse `v1.2-negative-edge`). The stored SLO scorecard is unchanged from v1.1 (15 of 19 met; see [06](06_SLO_Report.md)).

## v1.1 (20–22 Nov 2026): mentor review

From the mentor review (M-01 … M-10) and the owner bug log after v1.0.1 (`d357cfc`, `91e35f5`, `aff535f`, `efcf739`, `bb49fd8`, `e114fc4`):

- **Memory (M-01):** LangGraph checkpointer on owner-scoped `findoc_chat_checkpoints` (thread = conversation), 6-turn buffer plus rolling summary; owner SQL in [sql/v11_chat_checkpoints.sql](sql/v11_chat_checkpoints.sql).
- **SLOs (M-03/M-08):** one config file, `evaluation/slo_config.yaml`, with **19 SLOs**, each with a written justification. Three new negative/edge SLOs: **#17 refusal correctness**, **#18 hallucinated-number rate**, **#19 mixed-intent routing accuracy** (dataset `findoc-negative-edge-v1`). The Admin scorecard re-scores stored actuals against the current targets and offers a what-if preview.
- **Re-measure on OpenAI direct (`efcf739`):** 15 of 19 met; missed: context precision 0.603 (target 0.70), refusal correctness 0.778 (0.90), hallucinated-number rate 0.190 (≤ 0.02), mixed-intent routing 0.667 (0.90). Rows not re-run are labelled as carried from 15 Nov.
- **Guardrails and tracing (M-05/M-07/M-09/M-10):** guardrail decisions and run steps from the real audit, nested Langfuse observations and scores, "How I worked this out", Admin checkpoints.
- **Fixes:** B-01, B-03 … B-05, B-11 … B-19 (Board over policy wording, exact-table guards, chart labels, duplicate uploads, company-boundary guardrail, crore formulas, XIRR calculator); "Ask about this" under Compare and Portfolio (B-22); evidence tables (B-20); upload stage help (B-23).
- **Langfuse (22 Nov, `fef90e0`, `1a8c153`):** all 19 SLOs published; `findoc-slo-summary` rolls them into one experiment row. Guide: [07 · Langfuse guide](07_Evaluation_and_Langfuse.md#langfuse-guide).

## v1.0.1 (20 Nov 2026)

Fixes from the examiner audit ([09](reports/09_Audit_and_Final_Report_20Nov.md)); every fix is general (no special-cased questions) and has regression tests.

- **Selected-report boundary** compares company identities, so questions about the same company or the policy pack are no longer refused (A-01).
- **Routing:** counts and people questions about a selected report go to the report, not market data (A-02); fiscal-period questions ("perform in Q1 FY27", "its margins") are results questions, not price charts (A-03/A-04); Smart Context includes the user's own reports in research plans (A-15).
- **Retrieval:** a single selected report keeps its top distinct pages (no relative-score cutoff on RRF scores) (A-12); the SQL lane answers only when its metric matches the question (A-14); long PDF reports answer stated totals instead of the spreadsheet row-limit refusal (A-21).
- **Uploads:** structured extraction has an output budget that reasoning models can fill and retries a failed batch as two halves (the 44-page RIL release now yields 189 metrics and 14 segments) (A-20); company names come from the document text ("Reliance Industries Limited"), not the filename (A-11).
- **Memory:** several facts in one sentence are saved together (A-05); "what did he say about…" is answered from the report, not chat recall (A-19).
- **Unlisted issuers** (e.g. Jio Platforms) quote the user's own parent-company report with its page (A-08).
- **Report dashboard** charts: headline bars with stated growth, margins calculated from page X, segment growth and cards, trend across same-company reports (A-07).
- **Answer tidy:** empty "1. 2. 3." skeleton headings removed (A-13).
- **Production start-up guard** accepts owner-only fences with no maintenance escape; ungated escapes still block (A-17, [incident](reports/10_Incident_Render_Startup_20Nov.md)).
- Model provider: OpenAI API direct (gpt-5-mini, text-embedding-3-small, 1536-d), replacing Azure OpenAI / Microsoft Foundry after the institute subscription limit ([ADR-22](03_ADR.md)).

Validation: full backend unit suite 2,062 passed / 0 failed on `8c0a536`; QA 10/10 on `e0545d3`; frontend tests and production build pass; live smoke Tata 25/26, RIL 13/15, policy 3/3 ([08](reports/08_Live_Verification_20Nov.md)). Known open items: [11](11_Known_Limitations_and_Roadmap.md).

## v1.0 (`e857c2a`)

First production release: React/Vite web on Vercel, FastAPI on Render, Neon PostgreSQL + pgvector with FORCE RLS, Auth0 PKCE, Upstash, R2, Langfuse. 12 registered agents, 21 governed skills, 7 Ask specialists (the Conversation agent and a 22nd skill came later); hybrid BM25 + vector retrieval with RRF (k = 60); governed NL2SQL; live market data through the MCP gateway; Investment Board v2; long-term memory (owner-run SQL). Saved quality (Azure/Foundry, same models), measured against the 16 SLOs of that time: 15/16 met, context precision 0.695 (CLOSE), Golden-50 49/50, front-door 56/57, P01–P15 15/15, faithfulness 0.830, relevance 0.953, recall 0.850, judge 0.891, first text p50 0.09 s ([06](06_SLO_Report.md)).

### History: v1.0 release candidate (15 Nov 2026)

On 15 Nov the release candidate was held back by the measured load gate (2 HTTP 429 responses and +260.8 MB memory against a +250 MB limit on the then 512 MB plan). The owner later moved Render to 1 CPU / 2 GB. The candidate's offline capstone evaluation passed 50/50: accuracy, task success and required source attribution were each 1.0, and context precision was reported as 0.695, close to but below the 0.70 target (not rounded to a pass). Saved golden results were 49/50 with no recorded safety failure. The saved results were published to Langfuse as `v1.0-release-20261115` through the v3 dataset-run API, which has since been removed (see [07](07_Evaluation_and_Langfuse.md)). The final 3-users × 2-sessions load run: zero HTTP 429, zero restarts, upload complete in 170 s; two ~10-second `/api/live` read timeouts and a +438 MB sampled peak were recorded as failures, not excluded. No threshold, quota or cloud setting was changed to pass.
