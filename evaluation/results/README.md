# Saved evaluation results (summaries)

Small, secret-free summaries of the final SLO evaluation runs of **15 Nov 2026** (gpt-5-mini and text-embedding-3-small on Azure OpenAI / Microsoft Foundry, commit `585777d`). The full raw run folders (answers, logs) stay outside the repository in `FinDoc-eval-runs/`. The same per-case scores are in Langfuse as experiments `v1.0-azure-*` ([07_Evaluation_and_Langfuse](../../docs/07_Evaluation_and_Langfuse.md)).

| File | Source run | Content |
|---|---|---|
| `slo_values_final-slo.json` | `final-slo/slo_values.json` | aggregate SLO values (faithfulness 0.8298, relevance 0.953, precision 0.6945, recall 0.85, judge 0.8914, first-text p50 0.091 s, …) |
| `slo_run_cost_final-slo.json` | `final-slo/slo_run_cost.json` | tokens, calls and USD for that judge run (0.3786) |
| `slo_judge_dev_50.csv` | `final-slo/judge_cases.dev.json` | per case: route, faithfulness, answer relevance, context precision, context recall, judge score |
| `slo_judge_heldout_10.csv` | `final-slo/judge_cases.heldout.json` | same for the 10 held-out cases |
| `golden50_records.csv` | `golden50-20261115-175349/records.json` | per case: tab, route, pass, latency, failed checks (49 / 50 pass) |
| `golden50_summary.md` | `golden50-20261115-175349/summary.md` | pass rate per tab |

Precision, recall and judge score are computed with the same formulas as `scripts/evaluation/slo_report.py` (`langfuse_dataset_runs.slo_scores`). The means of the CSV columns equal the documented values.
