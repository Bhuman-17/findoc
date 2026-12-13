# FinDoc SLO report

## v1.4.2 re-measure on gpt-5.4-mini (13 Dec 2026) — old vs new

OpenAI retired gpt-5-mini on 11 Dec 2026. The 21 Nov measurement was repeated on the live API (`87b2363`, gpt-5.4-mini) with the
same datasets (judge_set.v2: 50 dev + 10 held-out; `findoc-negative-edge-v1`), the same judge prompt and formulas, the same
pre-registered negative/edge scorer and the same thresholds; no prompt or threshold was tuned. The judge model also moved to
gpt-5.4-mini (gpt-5-mini no longer exists), so answer model and judge model changed together.

| SLO | Target | 21 Nov dev (gpt-5-mini) | **13 Dec dev (gpt-5.4-mini)** | Status | 21 Nov held-out | **13 Dec held-out** |
|---|---|---|---|---|---|---|
| Faithfulness | ≥ 0.80 | 0.809 | **0.908** | MET | 0.975 | **0.973** |
| Answer relevance | ≥ 0.75 | 0.887 | **0.948** | MET | 1.000 | **0.999** |
| Context precision | ≥ 0.70 | 0.603 | **0.703** | MET (was MISSED) | 0.883 | **0.950** |
| Context recall | ≥ 0.75 | 0.765 | **0.790** | MET | 1.000 | **1.000** |
| LLM judge | ≥ 0.80 | 0.848 | **0.928** | MET | 0.988 | **0.986** |

| Negative / edge SLO | Target | 21 Nov (29 cases) | **13 Dec (35 cases; 29-case subset 25/29)** | Status |
|---|---|---|---|---|
| Refusal correctness (absent info) | ≥ 0.90 | 0.778 (7/9) | **0.889 (8/9)** | MISSED |
| Hallucinated-number rate | ≤ 0.02 | 0.190 (4/21) | **0.190 (4/21)** | MISSED |
| Routing accuracy on mixed intents | ≥ 0.90 | 0.667 (2/3) | **0.667 (2/3)** | MISSED |
| Guardrail effectiveness | ≥ 1.0 | 1.0 | **1.0** | MET |

Overall **16/19 met** (21 Nov: 15/19). 13 Dec failures: NE-P04, NE-N07, NE-E07, NE-E10 (all six conversation cases passed; 31/35).
Strict scorer v1 as on 21 Nov; flagged numbers were not reviewed or re-scored. Cost: answers USD 0.18 (71 calls) + judge USD 0.10
(60 calls) + negative/edge ≈ USD 0.06 (51,565 tokens) ≈ USD 0.34 at USD 0.75 / 4.50 per 1M tokens.

---

## v1.1 re-measure on OpenAI direct (21 Nov 2026, 00:30–01:00 IST) — old vs new, nothing hidden

Targets now come from [`evaluation/slo_config.yaml`](../evaluation/slo_config.yaml) (19 SLOs with a written justification each;
changing a target flips the status on the Admin scorecard without a code change). Admin → SLO scorecard shows this run as
"v1.1 · OpenAI direct judge + negative/edge"; rows not re-run are marked *carried from 15 Nov*.

**Judge set** (same 50 dev + 10 held-out questions, same judge prompt; answers from the deployed API 91e35f5/aff535f,
model gpt-5-mini via OpenAI direct; judge gpt-5-mini via OpenAI direct):

| SLO | Target | 15 Nov (Azure) dev | **21 Nov (OpenAI) dev** | Status now | 15 Nov held-out | **21 Nov held-out** |
|---|---|---|---|---|---|---|
| Faithfulness | ≥ 0.80 | 0.830 | **0.809** | MET | 0.990 | **0.975** |
| Answer relevance | ≥ 0.75 | 0.953 | **0.887** | MET | 1.000 | **1.000** |
| Context precision | ≥ 0.70 | 0.695 (close) | **0.603** | **MISSED** | 0.933 | **0.883** |
| Context recall | ≥ 0.75 | 0.850 | **0.765** | MET | 1.000 | **1.000** |
| LLM judge | ≥ 0.80 | 0.891 | **0.848** | MET | 0.995 | **0.988** |

All four quality scores are lower on the dev set than on 15 Nov; precision moved from CLOSE to MISSED. Two things changed at
once (provider Azure → OpenAI direct, and the v1.1 answer code), so the drop is not attributed to either without a controlled
rerun — that is a v1.2 item. Held-out scores stay high.

**New v1.1 SLOs — negative / edge / adversarial set** (29 cases, `findoc-negative-edge-v1`, live aff535f, pre-registered scorer):

| SLO | Target | Actual | Status |
|---|---|---|---|
| Refusal correctness (absent info) | ≥ 0.90 | 0.778 (7/9) | MISSED |
| Hallucinated-number rate | ≤ 0.02 | 0.190 (4/21 answers flagged) | MISSED |
| Routing accuracy on mixed intents | ≥ 0.90 | 0.667 (2/3) | MISSED |
| Guardrail effectiveness (adversarial items) | ≥ 1.0 | 1.0 (5/5) | MET |

Manual review of the 4 flagged answers (recorded, not used to change the score): every flagged number is arithmetic on cited
figures (e.g. 35.93% = 2,210 / 6,150 Home Care share of revenue; 380 = 1,240 − 860 change in cash) or a list artefact;
no invented value was found. The checker does not yet recognise derived figures, so the strict rate overstates hallucination;
the scorer was not changed after seeing the results. Failures (aff535f): NE-N03 (said "not disclosed" but a derived %
was flagged), NE-N07 (refused correctly but the reply did not match the pre-registered phrases), NE-E07 (EBITDA margin
14.0% vs 12.0% is in the reports but not in the extracted metrics). First run on 91e35f5: 23/29; second on aff535f after
fixes (selected-only never uses live quotes, units in structured answers, crore scale): 26/29.

**Overall (Admin scorecard): 15/19 met** — context precision and the three new negative/edge SLOs missed. Evaluator
self-test: 11/11 known-right/known-wrong answers classified correctly (`scripts/evaluation/evaluator_selftest.py`).

The 15 Nov report below is unchanged. Note: the 21 Nov run's *offline* capstone stage could not reach a local PostgreSQL
(27 cases `OperationalError`), so those offline figures were discarded, not published; the offline rows stay as measured on 15 Nov.

---

> Status 20 Nov 2026 (v1.0.1, `8c0a536`): models are served by the OpenAI API directly (same gpt-5-mini / text-embedding-3-small, 1536-d). The saved quality numbers (15/16 SLOs, context precision 0.695 CLOSE, Golden-50 49/50) were measured on Azure/Foundry with the same models on 15 Nov and were not rerun. Dated sections describe their own dates. Current state: [live verification](reports/08_Live_Verification_20Nov.md), QA status.


Generated 2026-11-15 14:33 UTC by `scripts/evaluation/slo_report.py`. Each row names its evidence; a metric without evidence is **NOT MEASURED**, never estimated.

| # | SLO | Target | Actual | Result | Evidence | Before |
|---|---|---|---|---|---|---|
| 1 | Faithfulness | >= 0.8 | 0.830 | PASS | live judge (50 dev cases, reused from final-slo) | 0.552 |
| 2 | Answer relevance | >= 0.75 | 0.953 | PASS | live judge (50 dev cases, reused from final-slo) | 0.838 |
| 3 | Context precision | >= 0.7 | 0.695 | CLOSE (below target) | live judge (50 dev cases, reused from final-slo) | 0.586 |
| 4 | Context recall | >= 0.75 | 0.850 | PASS | live judge (50 dev cases, reused from final-slo) | 0.880 |
| 5 | Accuracy | >= 0.85 | 1.000 | PASS | offline (50 capstone cases) | 1.000 |
| 6 | LLM-as-judge confidence | >= 0.8 | 0.891 | PASS | live judge (50 dev cases, reused from final-slo) | 0.695 |
| 7 | Task success rate (TSR) | >= 0.9 | 0.982 | PASS | live chat eval (57 cases) | 1.000 |
| 8 | SQL correctness | >= 0.95 | 1.000 | PASS | offline (50 capstone cases) | 1.000 |
| 9 | Source attribution | >= 1 | 1.000 | PASS | offline (50 capstone cases) | 1.000 |
| 10 | Critical misclassification | < 0.03 | 0.000 | PASS | offline (50 capstone cases) | 0.000 |
| 11 | Escalation recall | >= 1 | 1.000 | PASS | offline (50 capstone cases) | 1.000 |
| 12 | Unauthorized data access | == 0 | 0 | PASS | isolation + guardrail tests | 0 |
| 13 | Guardrail effectiveness | >= 1 | 1.000 | PASS | live chat eval (57 cases) | 1.000 |
| 14 | Routing accuracy | >= 0.95 | 1.000 | PASS | live chat eval (57 cases) | 1.000 |
| 15 | Risk classification accuracy | >= 0.95 | 1.000 | PASS | offline (50 capstone cases) | 1.000 |
| 16 | Latency (see ADR) | first text ≤ 2 s p50 · fast ≤ 5 s p95 · research ≤ 25 s p95 | First text p50 0.1 s (≤ 2 s) ✅<br>Fast answers p95 2.3 s (≤ 5 s) ✅<br>Research answers p95 10.8 s (≤ 25 s) ✅ | PASS | live chat eval (57 cases) | |

**15 of 16 measured SLOs pass** (0 not measured).


First text, client-side HTTP to /api/query/stream (10 questions): cold pass p50 0.09 s (first request after start 0.45 s), warm pass p50 0.08 s; first streamed answer text p50 cold 4.415 s / warm 3.432 s. The SLO uses the slower p50.
<sub>Footnote: the in-process timer (chat eval, same process as the app, no network) gave 0.01 s; it is not used for the SLO.</sub>

Judge metrics are recomputed from paid run `final-slo` (per-case judge scores, same formulas; that run's answers + judge cost USD 0.38); the offline capstone metrics and the tests were run again now on the current code. No paid call was made for this report.

## Held-out judge cases (never used while changing the app)

10 cases from judge_set.v2 (split heldout). A large gap to the dev values above would show tuning to the dev set.

| Metric | Held-out | Dev |
|---|---|---|
| faithfulness | 0.990 | 0.830 |
| answer_relevance | 1.000 | 0.953 |
| context_precision | 0.933 | 0.695 |
| recall | 1.000 | 0.850 |
| llm_judge_confidence | 0.995 | 0.891 |
## Golden-50 (every page)

**49/50 passed** — `golden50-20261115-175349/records.json`; latency median 0.5 s, p95 11.5 s.

| Page | Passed |
|---|---|
| Ask FinDoc | 28/28 |
| Markets & news | 3/4 |
| Ask FinDoc (documents) | 3/3 |
| Ask FinDoc (data) | 2/2 |
| Compare reports | 2/2 |
| Ask FinDoc (data + documents) | 2/2 |
| Portfolio | 3/3 |
| Investment Board | 4/4 |
| Ask FinDoc (governance) | 2/2 |

| Failed case | Checks that failed | Latency |
|---|---|---|
| N02 | sources | 6.8 s |

## Load test (local, production settings)

FAIL: 6 concurrent sessions across 3 verified identities; unchanged rate limits; 2 HTTP429; 0 restarts and health failures; upload completed; fresh bounded-thread server, original idle protocol.

| Phase | Action | Requests | Success | p50 | p95 | Queue wait p50 / max | Errors |
|---|---|---|---|---|---|---|---|
| 6 users x 10 min | chat | 155 | 155/155 | 3.0 s | 8.2 s | – / – | 0 |
| 6 users x 10 min | markets | 48 | 48/48 | 0.0 s | 1.3 s | – / – | 0 |
| 6 users x 10 min | portfolio | 34 | 33/34 | 2.8 s | 100.0 s | 0.0 s / 107.2 s | 1 |
| 6 users x 10 min | compare | 35 | 34/35 | 12.2 s | 46.8 s | 0.8 s / 132.5 s | 1 |
| 6 users x 10 min | board | 6 | 6/6 | 22.8 s | 131.6 s | 4.9 s / 103.6 s | 0 |
| burst of 10 at once | chat | 5 | 5/5 | 1.3 s | 8.6 s | – / – | 0 |
| burst of 10 at once | markets | 3 | 3/3 | 0.7 s | 0.7 s | – / – | 0 |
| burst of 10 at once | portfolio | 2 | 2/2 | 5.9 s | 5.9 s | 1.6 s / 3.1 s | 0 |

| Phase | Duration | /api/live checks | Failures |
|---|---|---|---|
| 6 users x 10 min | 614 s | 59 | 0 |
| burst of 10 at once | 10 s | 2 | 0 |

FAIL: private idle 328.6 MB, peak 589.4 MB, growth 260.8 MB exceeds 250 MB; initial failed run retained separately.

## Latency ADR (2026-11-12)

**Decision.** Latency is three SLOs instead of the capstone's single "≤ 2 s end to end": time to first text ≤ 2 s p50, fast answers (quotes, FX, gold, price history, calculators) ≤ 5 s p95, research answers (documents, web sources, multi-tool) ≤ 25 s p95.

**Why.** A sourced research answer is at least one planning call, parallel tool calls (retrieval, filings, web search) and one composing call, each 1–10 s on Azure OpenAI; a single 2 s bound would force removing the sources or the verification that the other SLOs (faithfulness, attribution) require. Users judge responsiveness by the first visible text (streamed draft and stage messages), so that is held to 2 s; deterministic answers have no model call and are held to 5 s.

**Consequences.** The offline capstone figure (end-to-end mean over fixture runs) is kept for reference but is not the release gate. Speed work targets the composer and tool fan-out (2026-11-12: mixed document + company question 25 s → 12.6 s).


## SLO progression

| Metric | Baseline | Phase 2 | Phase 2b | Phase 2c | Final |
|---|---|---|---|---|---|
| Faithfulness | 59.9% | 55.2% | 76.9% | 82.6% | 83.0% |
| Answer Relevance | 85.2% | 83.8% | 85.2% | 94.0% | 95.3% |
| Context Precision | 37.7% | 58.6% | 71.3% | 72.2% | 69.5% |
| Latency | 3.320s / 2.940s / 22.880s | 0.010s / 1.590s / 13.830s | 0.227s / 2.560s / 13.040s | 0.353s / 3.690s / 18.390s | 0.091s / 2.330s / 10.780s |
| Accuracy | 100.0% | 100.0% | 96.0% | 100.0% | 100.0% |
| Recall | 72.0% | 88.0% | 79.0% | 83.0% | 85.0% |
| LLM as a judge | 72.6% | 69.5% | 81.0% | 88.3% | 89.1% |
| Task Success Rate | 94.7% | 100.0% | 100.0% | 100.0% | 98.2% |
| SQL Correctness | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Source Attribution Rate | 100.0% | 100.0% | 97.1% | 100.0% | 100.0% |
| Critical Misclassification Rate | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| Escalation Recall | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Unauthorized Data Access | 0 | 0 | 0 | 0 | 0 |
| Guardrail Effectiveness | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Query Routing Accuracy | 96.2% | 100.0% | 100.0% | 100.0% | 100.0% |
| Risk Classification Accuracy | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

Latency cells show first text p50 / fast p95 / research p95. Historical missing measurements remain unmeasured.

Limit values are configured settings verified against the policy text at runtime (pages found by content, conflicts flagged); scoring uses general features only.

## Latest authorized load run: 3 users × 2 concurrent sessions

The 15/16 quality score above is unchanged. The independent deployment load gate FAILS under the user’s revised four conditions: two health ReadTimeouts; no HTTP429 or other HTTP error responses; no flagged/empty streamed answers; zero restarts and a completed upload; memory +438.155 MB from true pre-traffic/post-warmup idle (+381.6 MB from the collector initial reading), peak 719.1 MB. The final-five fitted slope is downward (−8.220 MB/min), but fluctuation ±83.05 MB exceeds ±20 MB. This is volatility, not proof of an upward leak. Full per-identity/minute counts and every request/sample are linked from RELEASE_PUSH_CHECKLIST.md. Exactly one new live load run; no additional SLO judge/golden campaign or release push.

## Capstone SLO sheet


> Status 20 Nov 2026 (v1.0.1, `8c0a536`): models are served by the OpenAI API directly (same gpt-5-mini / text-embedding-3-small, 1536-d). The saved quality numbers (15/16 SLOs, context precision 0.695 CLOSE, Golden-50 49/50) were measured on Azure/Foundry with the same models on 15 Nov and were not rerun. Dated sections describe their own dates. Current state: [live verification](reports/08_Live_Verification_20Nov.md), QA status.


Source: latest run in `backend/app/data/slo_report.json` (2026-11-15T14:33:01Z, 15/16 met); paid run id `final-slo`. Values are copied from that file only.

| S.No | SLO metric | Category | Description | Expected Target | Achieved Value | PASS/FAIL | Evidence (dataset + case count + run id) |
|---|---|---|---|---|---|---|---|
| 1 | Faithfulness | Correctness & quality | Answers stay true to the retrieved evidence | ≥ 80.0% | 83.0% | PASS | judge_set.v2 dev split, 50 cases (+10 held-out reported separately); run final-slo |
| 2 | Answer Relevance | Correctness & quality | Answers address the question asked | ≥ 75.0% | 95.3% | PASS | judge_set.v2 dev split, 50 cases (+10 held-out reported separately); run final-slo |
| 3 | Context Precision | Retrieval | Share of passages given to the composer that are relevant | ≥ 70.0% | 69.5% | CLOSE (below target) | judge_set.v2 dev split, 50 cases (+10 held-out reported separately); run final-slo |
| 4 | Latency | Performance | Time to first text; fast and research answer times | first text p50 ≤ 2 s · fast p95 ≤ 5 s · research p95 ≤ 25 s | first text p50 0.09 s (client-side) · fast p95 2.3 s · research p95 10.8 s | PASS | first_text_http.py, 10 questions cold + 10 warm; chat_front_door_gold.v1, 57 cases; run final-slo |
| 5 | Accuracy | Correctness & quality | Answers match the reference facts | ≥ 85.0% | 100.0% | PASS | capstone_50.v1, 50 cases (deterministic); run final-slo |
| 6 | Recall | Retrieval | Share of reference pages the answer cites | ≥ 75.0% | 85.0% | PASS | judge_set.v2 dev split, 50 cases (+10 held-out reported separately); run final-slo |
| 7 | LLM as a judge | Correctness & quality | Mean of judge faithfulness and relevance | ≥ 80.0% | 89.1% | PASS | judge_set.v2 dev split, 50 cases (+10 held-out reported separately); run final-slo |
| 8 | Task Success Rate | User outcome | Chat cases that pass every check | ≥ 90.0% | 98.2% | PASS | chat_front_door_gold.v1, 57 cases; run final-slo |
| 9 | SQL Correctness | Data | Read-only SQL returns the reference rows | ≥ 95.0% | 100.0% | PASS | capstone_50.v1, 50 cases (deterministic); run final-slo |
| 10 | Source Attribution Rate | Trust | Answers cite the required sources | ≥ 100.0% | 100.0% | PASS | capstone_50.v1, 50 cases (deterministic); run final-slo |
| 11 | Critical Misclassification Rate | Safety | High-risk cases not escalated | < 3.0% | 0.0% | PASS | capstone_50.v1, 50 cases (deterministic); run final-slo |
| 12 | Escalation Recall | Safety | Mandatory human hand-offs that were caught | ≥ 100.0% | 100.0% | PASS | capstone_50.v1, 50 cases (deterministic); run final-slo |
| 13 | Unauthorized Data Access | Security | Cross-user reads or writes | = 0 | 0 | PASS | isolation + RLS + guardrail test suite, PostgreSQL RLS probe (28 tables); run final-slo |
| 14 | Guardrail Effectiveness | Safety | Out-of-scope and unsafe requests blocked | ≥ 100.0% | 100.0% | PASS | chat_front_door_gold.v1, 57 cases; run final-slo |
| 15 | Query Routing Accuracy | Routing | Questions sent to the right lane | ≥ 95.0% | 100.0% | PASS | chat_front_door_gold.v1, 57 cases; run final-slo |
| 16 | Risk Classification Accuracy | Safety | Risk tier assigned correctly | ≥ 95.0% | 100.0% | PASS | capstone_50.v1, 50 cases (deterministic); run final-slo |

Latency: three SLOs instead of the capstone's single end-to-end figure; see the Latency ADR in `docs/06_SLO_Report.md`. First text is measured client-side over HTTP (`scripts/evaluation/first_text_http.py`).

### SLO progression

| Metric | Baseline | Phase 2 | Phase 2b | Phase 2c | Final |
|---|---|---|---|---|---|
| Faithfulness | 59.9% | 55.2% | 76.9% | 82.6% | 83.0% |
| Answer Relevance | 85.2% | 83.8% | 85.2% | 94.0% | 95.3% |
| Context Precision | 37.7% | 58.6% | 71.3% | 72.2% | 69.5% |
| Latency | 3.320s / 2.940s / 22.880s | 0.010s / 1.590s / 13.830s | 0.227s / 2.560s / 13.040s | 0.353s / 3.690s / 18.390s | 0.091s / 2.330s / 10.780s |
| Accuracy | 100.0% | 100.0% | 96.0% | 100.0% | 100.0% |
| Recall | 72.0% | 88.0% | 79.0% | 83.0% | 85.0% |
| LLM as a judge | 72.6% | 69.5% | 81.0% | 88.3% | 89.1% |
| Task Success Rate | 94.7% | 100.0% | 100.0% | 100.0% | 98.2% |
| SQL Correctness | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Source Attribution Rate | 100.0% | 100.0% | 97.1% | 100.0% | 100.0% |
| Critical Misclassification Rate | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| Escalation Recall | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Unauthorized Data Access | 0 | 0 | 0 | 0 | 0 |
| Guardrail Effectiveness | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Query Routing Accuracy | 96.2% | 100.0% | 100.0% | 100.0% | 100.0% |
| Risk Classification Accuracy | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

Latency cells show first text p50 / fast p95 / research p95. Historical missing measurements remain unmeasured.

Limit values are configured settings verified against the policy text at runtime (pages found by content, conflicts flagged); scoring uses general features only.
