# Known limitations and v1.1 roadmap

State at v1.0.1 (`8c0a536`, 20 Nov 2026). Each item says what happens today and what v1.1 will do. Nothing here is hidden from the demo.

## v1.2 update (22 Nov 2026, branch feat/v1-layouts-slo; live after the owner merges)

Fixed in v1.2 source (see [BUG_LOG.md](reports/BUG_LOG.md) "v1.2 controlled fixes"): B-10 / A-16 cross-period growth now answers
with a period-mismatch caveat; unit labels read "₹ crore" / "₹ lakh"; EBITDA margin in chat and Compare; absent
information is stated first; hallucinated-number scorer v2. Known limitations carried into v1.2:

- **B-02** policy answers can still quote long policy passages (needs a table-aware summariser).
- **B-21** no one-click "Compare these two" button; switch the scope to Compare manually.
- **B-06** "site not working on another laptop": needs the URL used, browser and error from the owner.
- **Context precision:** one controlled try (3 passages for simple single-fact questions); kept only if the judge-50
  run holds recall ≥ 0.75 and faithfulness ≥ 0.80. The result is recorded in [EVALUATION_AND_LANGFUSE.md](07_Evaluation_and_Langfuse.md).

## v1.1 update (21 Nov 2026)

Fixed in v1.1: see [BUG_LOG.md](reports/BUG_LOG.md) (B-01, B-03, B-04, B-05, B-07, B-11–B-19, B-22) and the mentor items in
[Mentor_QA.md §19a](14_Mentor_QA.md). Still open after v1.1, stated honestly:

- **Memory checkpoint table** needs the owner SQL (OWNER_ACTIONS.md step 1). Until then memory is
  rebuilt from the stored messages (same behaviour, not the named Postgres checkpointer).
- **B-02** policy answers can still quote long policy passages; **B-20** evidence card shows raw markdown tables;
  **B-21** no one-click "Compare these two" button; **B-23** no in-app help text for upload stages / live-data source.
- **B-10 / A-16** cross-report growth across different periods (RIL Q2 FY25 vs Tata Q1 FY27) still says "not comparable".
- **B-06** "site not working on another laptop": needs the URL used and the error from the owner.
- **B-22 limits:** "Add to dashboard" only for comparisons of uploaded reports (portfolio charts have Download PNG
  only); what-if assumes the sale proceeds are not reinvested.
- **Langfuse dashboard** must be created by clicks (no SDK API for dashboards).
- **Unit labels from extraction:** structured answers now show the stored unit; for RIL some metrics are stored as "INR" although the figures are ₹ crore (e.g. "258,027 (INR)"). Extraction relabelling is a v1.2 item.
- **Context precision** 0.603 on OpenAI direct (missed); the cause (provider vs v1.1 code) needs a controlled rerun.
- **Re-measured SLOs** on OpenAI direct: see 06/07 for the dated comparison with the 15 Nov Azure run.

## Answer quality

| # | Limitation today | Evidence | v1.1 plan |
|---|---|---|---|
| L1 | **Cross-company growth compare** fails when one report has no stored growth metric (RIL Q2 FY25 vs Tata Q1 FY27 → "incompatible scopes") | A-16, [08](reports/08_Live_Verification_20Nov.md) | extract the "% chg" column of results tables as growth metrics; when a growth figure is missing, compute it from both periods and label it "calculated" |
| L2 | **Routing priority:** an investment-decision question that mentions "policy" can go to the compliance path instead of the Investment Board | reported by the owner during review | rank decision intent ("should I invest / allocate") above the policy keyword; add router regression cases |
| L3 | Policy questions sometimes return **raw policy-page text** instead of a short summary | reported by the owner during review | composer rule: summarise the governing rule, then quote it with its page |
| L4 | Calculated ratios can come back as the report's **printed** ratio (RIL net margin 7.4% reported vs ≈7.5% calculated) | [08](reports/08_Live_Verification_20Nov.md) | show both, labelled "reported" and "calculated from p.X" |
| L5 | Absence wording: correct refusal, but not always the exact sentence "This report doesn't mention that." | A-06 | enforce the sentence in the single-report composer |
| L6 | Past-chat recall may list a loosely related chat; "and over 15 years?" after a SIP step-up drops the step-up | A-09, A-10 (P3) | stricter recall matching; carry all SIP parameters in conversation state |
| L7 | Messy phrasing (typos, mixed Hindi-English, very short follow-ups) is not covered by a test bank | — | build a messy-phrasing regression set from real (anonymised) questions |

## Documents

| # | Limitation | v1.1 plan |
|---|---|---|
| D1 | **Scanned / image-only PDFs** are OCR-dependent and not validated live | live test set with a scanned results release |
| D2 | **Spreadsheets and images**: unit-tested, not validated live | live upload + question set |
| D3 | **Full annual reports** exceed 150 pages / 25 MB; upload the financial-statements section | chunked large-file ingestion behind the job queue |
| D4 | Non-INR filings and multi-company documents not tested | per-document-type test set |

## Retrieval and evaluation

| # | Limitation | v1.1 plan |
|---|---|---|
| R1 | Context precision **0.695 vs 0.70** target (CLOSE, not rounded) | re-measure after A-12; tune composer passage selection on the dev split only, confirm on held-out |
| R2 | The A-12 change (no relative cutoff for a single selected report) has **not been re-measured** | rerun the judge set once (budgeted) |
| R3 | Vector search is an **exact cosine scan**; no HNSW/IVFFlat index | add HNSW (`vector_cosine_ops`) after measuring filtered recall and latency at real volume |
| R4 | Quality campaigns were measured on Azure/Foundry; not rerun on the OpenAI API (same models) | one budgeted rerun of golden-50 + judge set |
| R5 | GPT-5.4 mini not evaluated | A/B on the judge set before any model change |
| R6 | Langfuse `findoc-golden-50-v2` holds each case twice | archive duplicates, reuse ids ([07 §4](07_Evaluation_and_Langfuse.md)) |

## Operations and security

| # | Limitation | v1.1 plan |
|---|---|---|
| O1 | Production guard uses substring checks on policy expressions | parse the policy expression; test each fence shape ([10](reports/10_Incident_Render_Startup_20Nov.md)) |
| O2 | No GitHub Actions CI; gates run locally (`findoc.ps1 QA`) | CI running the offline QA stages on every push |
| O3 | No load test on the OpenAI provider | rerun the 6-user × 10-minute load profile |
| O4 | Vercel bot protection can block automated browser checks | test-only bypass token agreed with the owner, or API-level checks |
| O5 | GitHub Pages is **not used** | — (docs live in the repository) |
