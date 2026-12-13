# Financial Intelligence 100

Version `financial-intelligence-100/1.0.0` contains exactly 100 explicit questions,
including 20 final holdouts. The fixture is frozen at SHA-256
`658d69d31f484aa0f93d1b4a7123a621f50c965cb0c0096133a55848023aa6be`.
Do not rebuild it to accommodate a failed answer. Subsequent tuning requires a
new evaluation version and new protected holdouts.

Run from the repository root in PowerShell with the existing locked environment:

```powershell
$env:PYTHONPATH='backend'
backend/.venv/Scripts/python.exe scripts/evaluation/quality100/run.py --name offline-check
```

**NO API KEY REQUIRED** for this offline command. It uses existing dependencies,
authorized synthetic report fixtures, independent Decimal/NumPy references,
isolated SQLite/API checks, archived public news and controlled graph model
decisions. It makes no model or Tavily requests. It records protected questions
as BLOCKED unless `--include-holdout` is explicitly supplied. It is not a
100-question live financial analyst campaign. Private results are written to
`.findoc/intelligence-20261027/<name>/` outside active docs and source exports.

The final accepted source comparison is `baseline-final` versus
`improved-release`, both with rubric `financial-quality-rubric/1.1.0`. The
before source is the independently extracted, verified rollback snapshot at
`.findoc/intelligence-20261027/baseline-source`. The runner loads the repository
root environment before importing the requested source tree; no credentials
belong in that extracted source.

Existing Langfuse setup is documented in
[`docs/INTEGRATION_SETUP.md`](../../../docs/15_Integration_Setup.md). No new
provider account or dependency is required. Synchronization/publication uses
the already configured Langfuse project and sends only the authorized dataset:

```powershell
backend/.venv/Scripts/python.exe scripts/evaluation/quality100/sync.py
backend/.venv/Scripts/python.exe scripts/evaluation/quality100/run.py --name baseline-final --source-root .findoc/intelligence-20261027/baseline-source --include-holdout --publish
backend/.venv/Scripts/python.exe scripts/evaluation/quality100/run.py --name improved-release --include-holdout --publish
backend/.venv/Scripts/python.exe scripts/evaluation/quality100/verify_remote.py
backend/.venv/Scripts/python.exe scripts/evaluation/quality100/publish_live.py
```

Use new run names for new campaigns; do not overwrite the evidence above.
`sync.py` must only be run after checking the frozen hash. The runner saves
answers, observations, expected results, hashes, trace links, applicable scores,
coverage reasons and per-item latency. Unassessed dimensions stay null.
Arithmetic, provenance and authorization gates override aggregate/judge scores.

`judge.py --calibrate-only` is an **opt-in paid model call**, using the configured
Azure deployment. It makes two calibration calls; the full script is bounded to
eight calls with SDK retries disabled. The 27 October calibration failed, so
subjective professional-quality acceptance is BLOCKED and no benchmark answers
were judged. Do not silently rerun it or treat the writing style as evidence of
financial correctness. The original failure did not persist token receipts;
subsequent invocations now persist each completed calibration response.

`revalidate_news.py` reuses saved actual Tavily discovery and makes fresh HTTPS
GETs to original publishers. It makes zero new Tavily searches. This mixed-mode
evidence must be distinguished from a fresh search and from archived replay.

The limited live campaign is recorded separately in the quality report. A full
100-item live campaign requires a fresh quota/cost review and explicit approval.
No command above starts that campaign, changes model weights, resets data or
creates new financial skills/agents.
