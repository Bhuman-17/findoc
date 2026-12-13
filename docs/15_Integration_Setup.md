# Integration setup — unified skills

NO API KEY REQUIRED for the six local financial calculations (weekly technicals, historical tail risk, statement ratios, earnings quality, explicit-assumption DCF and portfolio risk). No new package, account or service is required. Existing authorized history providers retain their coverage/quota limits; unavailable history produces an explicit limitation. The existing Azure model and other configured services retain their normal costs.

`backend/app/core/settings.py` loads the repository-root `.env`. Do not edit a second backend/frontend env file for these settings. Never put provider keys in `VITE_*` variables or paste them into chat.

## Local skills

Keep the default `FINANCIAL_SKILLS_ENABLED=true`. Set `FINANCIAL_SKILLS_ENABLED=false` in root `.env` to disable optional registered skill execution. Restart backend and Board worker after changes. Existing raw history and risk calculations continue; reports disclose disabled technical analysis. The authenticated `GET /api/research/skills` catalog reports availability without executing tools. No credentials are returned.

Availability in the catalog means the adapter is enabled, not that every issuer has sufficient history. Disabling execution does not delete or rewrite prior saved reports or owned Board snapshots.

## Exa + Tavily financial research (1 November 2026)

Exa is integrated through the existing shared financial-research service. Tavily remains available; the configured chat model (OpenAI GPT-5.4-mini from v1.4.2) remains the primary reasoning model. Exa supplies discovery, not replacement LLM answers. No dependency installation was needed: FinDoc uses its existing HTTPX client and original-publisher parser.

- Official service: [Exa](https://exa.ai/). Existing-account/key management: [Exa dashboard](https://dashboard.exa.ai/). [Search API](https://exa.ai/docs/reference/search) documents initial free credits for new accounts; confirm your own allowance in the dashboard. [Pricing](https://exa.ai/pricing/) is provider-controlled.
- Exact backend variable/root entry: `EXA_API_KEY=YOUR_EXISTING_EXA_KEY`. The current root `.env` already contains it and was not rewritten. This is a format example, not an instruction to replace a working value. Never use a `VITE_` key.
- Optional `WEB_RESEARCH_PROVIDER=tavily` preserves Tavily-first automatic routing with Exa fallback when no verified pages are returned. Alternatives `exa` and `hybrid` select Exa-first automatic routing and combined discovery. No optional setting needs adding for the existing key to work.
- The shared news panel offers Automatic, Tavily-only, Exa-only and combined choices. Explicit provider-only modes do not silently spend another provider's credits. Automatic and combined requests are bounded to one discovery call per provider, without automatic retries.
- The authenticated `POST /api/research/financial-intelligence` accepts `research_provider: auto|tavily|exa|hybrid` for public-news requests. Auth0, ownership, input guardrails and Smart Context restrictions still apply. Ask FinDoc and the Board's existing news tool use the same automatic facade; no roles or graph nodes were added.
- All requests use fixed public issuer/topic terms. Search snippets, Exa-generated answers and private uploaded text are not used as external financial evidence. Approved HTTPS hosts, public-address checks, no redirects, bounded bodies, issuer/topic checks, original dates and canonical deduplication apply to both providers.
- Cache: fifteen minutes for accepted pages, one minute for unavailable observations. Keys include provider mode and credential-presence/configuration flags. Cache hits return no new usage entries; historical request cost stays under `cached_usage` rather than being charged again. Changing actual credentials requires a restart.
- Local limits are five logical searches/minute/process plus five discovery attempts/provider/minute/process. Authorization, billing and rate-limit denials trigger a sixty-second provider cooldown. These are not distributed quotas or monthly spending limits. Redis and production billing controls remain future work.
- Append-only operational accounting is `.findoc/research/provider-usage.jsonl`; later revisions supersede the same event ID. `app.data.research_providers.usage_summary()` distinguishes reported estimates, unpriced attempts and Tavily basic-credit counts. Exa's `costDollars.total` is a provider estimate, not a verified invoice; absent costs remain unknown. Cache hits and offline fixtures do not create live usage records.
- Sanitized `research.provider_usage` Langfuse traces contain provider/status/timing/cost metadata, never keys, headers, private documents or raw provider error bodies. Logging/tracing failure does not stop research.

**Restart after a backend configuration change:** When no request, Board run or ingestion job is active, use `.\findoc.ps1 Stop` then `.\findoc.ps1 Run`. Keep PostgreSQL and the existing data. The current Exa checkpoint already reloaded the idle API and worker safely.

**Verify without a paid request:** `backend/.venv/Scripts/python.exe scripts/evaluation/research_provider_smoke.py` prints key-presence booleans and the model name only.

**Explicit live benchmark:** `backend/.venv/Scripts/python.exe scripts/evaluation/research_provider_smoke.py --live --output .findoc/exa-manual-check` runs the same financial topic in Exa-only, Tavily-only and combined modes (at most two requests per provider), then checks an Exa cache repeat. It preserves existing campaign files and makes no LLM call. Use a fresh output directory only when another paid campaign is intended. UI: Research -> Financial and market news -> Global economy -> Exa only -> Find financial news; inspect dates and original links.

Current measured results and remaining limits are recorded at the top of QA_STATUS.md. Successful retrieval is not financial-audit certification, broad provider superiority or production readiness.

## Tavily — existing optional integration

Purpose: original public financial news for Ask FinDoc and the Board Market role through `app/data/web_research.py`. No new integration or duplicate key is introduced.

1. Visit [Tavily dashboard](https://app.tavily.com), sign in or create a free account, then open its API key section. Reuse your existing key. Create one only if missing/revoked.
2. [Official credits documentation](https://docs.tavily.com/documentation/api-credits) currently lists 1,000 free monthly credits without a credit card; request types consume different credits. Review the dashboard's usage/billing settings and avoid enabling paid overages. Allowance/entitlement is provider-controlled.
3. In root `.env`, configure `TAVILY_API_KEY=YOUR_TAVILY_KEY_HERE`. The only expected key name is `TAVILY_API_KEY`; it already exists in settings and `.env.example`.
4. Restart backend and Board worker if changed. Frontend rebuild is unnecessary for this server-side key.
5. Run `backend/.venv/Scripts/python.exe scripts/diagnostics/check_skill_connections.py --live-news ITC` from repository root with `PYTHONPATH=backend`. It prints credential presence and invocation/status/counts only. A successful search HTTP response and successful original publisher retrieval are separate results. Do not print settings or raw provider responses.
6. In Smart Context, ask "What is the latest news about ITC?" Inspect dates and original links. Selected Only intentionally excludes external search.

Missing key/quota/network/publisher failure returns a qualified unavailable result. Existing filing discovery and upload research remain available. Search caches successful results for fifteen minutes, failures for one minute; local quota is five requests/minute/process. This is not a distributed monthly spending cap.

## Existing services

## Historical tail-risk skill (local methodology adaptation)

**NO API KEY REQUIRED.** No new package is installed. The prepared backend already supplies NumPy and the governed weekly return matrix. A fresh environment uses the existing `backend/pyproject.toml` / lockfile setup; do not install the full FinanceToolkit repository for this skill. The FinanceToolkit SDK remains absent.

FinDoc's independent implementation is `backend/app/finance/tail_risk.py::historical_tail_risk`, registered as `historical-tail-risk` v1.0.0. MIT methodology was reviewed at FinanceToolkit commit `fd2e313e8c287ac907900ff20af586330ccd9564`; its license is retained in `backend/app/finance/FINANCETOOLKIT_LICENSE.txt`. The adapter calls existing `return_matrix`; it adds no download or external execution mechanism.

There is no new root `.env` entry. Existing `FINANCIAL_SKILLS_ENABLED=false` disables both optional skills. Existing public-history provider configuration is reused. Restart with `.\findoc.ps1 Stop` followed by `.\findoc.ps1 Run` after source/settings changes, with no running Board evaluations. Open Research in Smart Context, expand the shared panel, choose Historical tail risk and Run analysis. Or ask FinDoc "Show historical tail risk for Suzlon Energy". At least 105 valid prices / 104 weekly returns are required; gaps are excluded, never filled.

Negative percentages mean losses. Historical 95% VaR is the sample's linear fifth percentile; expected shortfall averages returns at/below that threshold, including ties. This is single-company weekly historical tail risk, not portfolio VaR, daily risk, forward valuation or a guaranteed loss limit. Local tests: `PYTHONPATH=backend backend/.venv/Scripts/python.exe -m pytest backend/tests/unit/test_tail_risk.py` (set the environment variable using the syntax for your shell).

Azure OpenAI, Auth0, PostgreSQL/pgvector, MCP and Langfuse remain configured through existing settings/setup. This increment creates no accounts, rotates no keys and changes no database credentials. Local tests require no paid model/provider calls. An existing trace ID does not prove remote Langfuse export; remote readback must be reported separately.

## Start and demonstrate

Use `.\findoc.ps1 Run` for the existing prepared installation, or `SETUP_AND_RUN.bat` for normal setup. Preserve existing secrets and data. Open the public weekly analysis panel in Research or Portfolio, choose an issuer, and run it in Smart Context. The same report remains visible when moving between applicable workspaces during the session. Ask FinDoc "Analyze weekly technical indicators for Suzlon Energy" uses the same calculation adapter without starting a Board run. Board history observations carry the same skill/version/input fingerprint. Conversation reports retain existing save/refresh behavior; the public panel itself is session state, not a new saved-artifact system.

## Global and industry news

The existing Tavily key also powers global/India/US/economy/banking/energy/technology/healthcare news and the reviewed Motilal Oswal news identity. No additional account, dependency or environment variable is required. In the root `.env`, the exact optional entry remains `TAVILY_API_KEY=YOUR_TAVILY_KEY_HERE`; never replace an existing working value with this placeholder. Official registration: https://app.tavily.com ; provider-controlled free-credit terms: https://docs.tavily.com/documentation/api-credits .

Restart a prepared installation with `.\findoc.ps1 Stop` followed by `.\findoc.ps1 Run`; first confirm no evaluation is active. PostgreSQL is left running by Stop. In Ask FinDoc choose Smart Context and ask `enable websearch and tell global financial news`, then inspect original source links and dates. The shared news panel calls the same authenticated endpoint in Research/Dashboard/Compare/Portfolio. Cached results last fifteen minutes; local quotas, publisher denial and unavailable dates remain explicit. No deployment or recovery certification follows from a search pass.

Optional offline evaluator: `.\scripts\evaluation\promptfoo\Run.ps1 -Install` once, then `.\scripts\evaluation\promptfoo\Run.ps1` (official CLI 0.125.1, installed outside source under `.findoc/tools`). NO API KEY REQUIRED. It tests deterministic boundaries using local stubs, not live model red-team resistance.


## Policy and portfolio setup

**NO API KEY REQUIRED** for local PDF parsing, owner-bound SQL and deterministic rules. Use the existing locked backend environment; the supplied policy/reference assets stay local under `data/capstone`. Embeddings reuse the existing Azure configuration and normal provider charges; no new key or dependency is introduced.

From the project root, preview with `backend/.venv/Scripts/python.exe scripts/maintenance/capstone_setup.py`. `--apply --index-vectors` ingests/indexes the hash-verified policies; `--apply --enable-rls` applies the owner policies using a non-bypass database role. These are explicit maintenance operations; preserve root `.env`, existing records and checkpoints. Do not run the supplied unseeded generator. The existing verified installation already has the seven policy indexes.

In Research, use Smart Context, check policy indexing, and load your educational starter data once. Query policy-only, SQL-only or hybrid evidence. Exact authenticated endpoints and supported query modes appear in the developer reference.

## Swagger Auth0 sign-in (6 November 2026)

Swagger now offers **Auth0PKCE** under **Authorize**, using Authorization Code with PKCE and the same verified Auth0 API access tokens as FinDoc. Manual HTTPBearer remains compatible. No client secret, password grant, token URL parameter, persistent token storage or authentication bypass is added.

**NO NEW API KEY REQUIRED.** Reuse your existing Auth0 Single Page Application and its current plan. No new account, subscription or package installation is required. Official service/dashboard: [Auth0](https://auth0.com/) / [existing application settings](https://manage.auth0.com/). [Exact callback matching](https://support.auth0.com/center/s/article/Callback-URL-Mismatch-Error-Is-Not-in-the-List-of-Allowed-Callback-URLs) and [Swagger PKCE configuration](https://swagger.io/docs/open-source-tools/swagger-ui/usage/oauth2/).

Before a live sign-in, add these values **alongside existing entries**, under Applications > Applications > your existing FinDoc SPA > Settings:

| Auth0 setting | Local development values |
|---|---|
| Allowed Callback URLs | `http://127.0.0.1:8000/docs/oauth2-redirect`, `http://localhost:8000/docs/oauth2-redirect` |
| Allowed Origins (CORS) | `http://127.0.0.1:8000`, `http://localhost:8000` |
| Allowed Web Origins | The same two API origins, preserving the existing frontend origins |
| Token Endpoint Authentication Method | None (public SPA); Authorization Code enabled; no client secret |

The backend reuses only `VITE_AUTH0_CLIENT_ID` from existing `frontend/.env` when its tenant and audience match the backend. Existing `.env` files are not rewritten. For a separately deployed backend, the exact optional **root `.env`** entry is `AUTH0_CLIENT_ID=<existing-public-SPA-client-id>`, alongside the existing `AUTH0_DOMAIN` and `API_AUDIENCE`. This client ID is public; never add an Auth0 client secret to Swagger or Vite. Register exact HTTPS production callbacks after hosting approval; do not use wildcard callback URLs.

Restart only the API with `.\findoc.ps1 Backend` after stopping its identified idle API process; or use the existing `.\findoc.ps1 Run` launcher when the API is stopped. A whole-system restart or database reset is unnecessary. Open Swagger, click **Authorize > Auth0PKCE > Authorize**, complete Auth0 sign-in, then call **GET `/api/me`**. A 200 response verifies the API token. Then call `/api/capstone/status` and the SQL example in the developer reference. Swagger clears authorization on refresh. Callback mismatch/CORS failures require the settings above; an ID token is not an API access token.

Tenant settings and live sign-in must be verified separately; local schema and PKCE configuration tests do not prove Auth0 account acceptance.

## Private storage and cache (6 November 2026)

The root `.env` already supplies these connections. It was not rewritten. **No new API key is required.** These cloud services do require the existing credentials; local/offline tests require **NO API KEY REQUIRED**.

| Service | Official setup | Existing exact root `.env` entries |
|---|---|---|
| Private Cloudflare R2 | [Dashboard / R2](https://dash.cloudflare.com/), [official boto3 guide](https://developers.cloudflare.com/r2/examples/aws/boto3/) | `R2_BUCKET_NAME=<existing-private-bucket>`, `R2_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com`, `R2_ACCESS_KEY_ID=<existing-id>`, `R2_SECRET_ACCESS_KEY=<existing-secret>` |
| TLS Upstash Redis | [Existing database console](https://console.upstash.com/), [supported Redis compatibility](https://upstash.com/docs/redis/overall/compatibility) | `REDIS_ENABLED=true`, `REDIS_URL=rediss://default:<existing-password>@<existing-host>:6379`, `REDIS_KEY_PREFIX=<existing-prefix>` |

Preserve existing values. The copied `redis-cli --tls -u redis://?` example is also accepted strictly as configuration data, converted to TLS internally, and **never executed**. Extra command flags/tokens are rejected. R2 remains private; Redis uses certificate-verified TLS and a reused eight-connection pool. Existing accounts/plans are reused; no service or paid subscription is provisioned. Check account usage in each console; this checkpoint does not establish monetary billing rates.

Install on a new machine with `uv sync --project backend --locked --extra dev --extra simfin`. The added SDKs are boto3 **1.43.125** and redis **7.4.1**; all previously locked package versions remain preserved. Optional `STORAGE_BACKEND=auto` is the default (R2 when all four settings exist); `STORAGE_BACKEND=local` is a controlled local-mode option for future new uploads. Existing `r2://` references still need R2. Do not change these settings merely to hide a provider outage.

Restart the identified idle API and any ingestion worker after installing; `.\findoc.ps1 Backend` runs the foreground API. Do not stop PostgreSQL or reset data. Main web UI: http://localhost:5173 ; Swagger: http://127.0.0.1:8000/docs .

Explicit live connectivity command (synthetic PDF and temporary Redis value only):

```powershell
backend/.venv/Scripts/python.exe scripts/diagnostics/cloud_connections.py --live --output .findoc/cloud-connection.json
```

This verifies upload/HEAD/GET/checksum/PDF text/owner denial and TLS PING/SET/GET, then removes only its own test artifacts. It is **not** authenticated upload/UI acceptance. Real Auth0 upload, polling, page-citation preview and a second real account must still be demonstrated. A signed synthetic API fixture already verifies real local PDF extraction, background persistence, BM25 page citations and preview using fake R2 transport; these are distinct from the real transport probe. Default pytest, QA and capstone fixtures disable cloud I/O and never use these real credentials.

New uploads retain a local original, then save an owner-bound R2 reference before queuing ingestion. Workers download to a bounded checksum-verified temporary file; persisted document/citation IDs use the original filename and bytes. Preview streams through the authorized API; no permanent credential or presigned URL is sent to the frontend. Storage outage returns a sanitized 503 and does not silently claim an upload succeeded. Generated conversation and Research PDF/Office reports also persist in R2 with metadata in the existing owned artifact table. Equal company names now use distinct temporary export paths. The existing seven policy PDFs are retained locally in their shared authorized scope.

Migration is **dry-run by default**:

```powershell
backend/.venv/Scripts/python.exe scripts/maintenance/migrate_originals_to_r2.py
# Explicit copy after review; private resumable manifest stays outside source/docs:
backend/.venv/Scripts/python.exe scripts/maintenance/migrate_originals_to_r2.py --apply
# Restore matching original local references; keep all local and R2 files:
backend/.venv/Scripts/python.exe scripts/maintenance/migrate_originals_to_r2.py --apply --rollback
```

Shared-policy migration additionally requires `--include-shared`. Copies are read back and SHA-256 verified before owner-bound reference updates. Active ingestion and concurrently changed references are refused. IDs, chunks, vectors, conversation history and checkpoints are retained. User documents have **not** been bulk-migrated. The 7 November reconciliation found the three owned originals absent from the approved local roots. Two have matching byte-derived identities in `FinDoc_Source_20261106.zip`; the third remains unavailable. A separate ownerless legacy record has a local matching candidate, which does not establish ownership. These are reconciliation findings, not completed restores. No record was remapped, reassigned or deleted.

### Storage recovery and retention review (7 November 2026)

New R2 uploads, reports and migration copies commit a private owner-bound recovery intent in the existing RLS-protected artifact table **before** the first object write. Failed database handoffs leave that intent for reconciliation; a failed ledger write stops the upload. These internal records are excluded from chart lists, artifact mutations and idempotency replay. Deleted/replaced remote originals receive a retention hold in the metadata transaction; access is still governed by current document/report permissions. No cloud object is automatically purged.

Read-only operational commands; **NO API KEY REQUIRED** for local reconciliation. Live inventory reuses the existing R2 credentials above:

```powershell
backend/.venv/Scripts/python.exe scripts/maintenance/reconcile_originals.py --output .findoc/originals-review.json
backend/.venv/Scripts/python.exe scripts/maintenance/storage_inventory.py --owner '<existing Auth0 subject>' --output .findoc/storage-review.json
```

Choose a new output path for each run. Reports contain private operational metadata and must stay under `.findoc`. The inventory follows owner-bound pagination and marks incomplete listings. Referenced objects, explicit retention holds, unknown legacy objects and missing timestamps are protected. Unattached, journalled objects at least 30 days old become **review candidates**, never automatic deletion candidates. This age is an operational review threshold, not an approved legal retention/deletion policy. Physical purge, legal-hold release, account deletion and bucket lifecycle acceptance remain pending. GET document downloads no longer recover missing originals from a filename match or modify stored paths.

Redis reuses the existing process cache as L1 and adds L2 for public research (15 minutes; unavailable observations 60 seconds), permission-scoped retrieval ranking IDs (5 minutes), owner-scoped embeddings (1 day), and governed calculation outputs (1 hour). Query, source set/content, dimensions, assumptions, model/deployment and implementation versions participate in hashed keys. Current SQL ownership is checked before ranking reuse; rankings contain no private passages. No authentication decisions/tokens are cached. Changed documents, permissions, assumptions or code produce new keys; old entries expire. News fresh mode bypasses result caches. Distributed research leases/budgets and bounded calculation waits reduce stampedes. Payloads are JSON, capped at 128 KiB. Redis failures open a short circuit and continue through existing authorized services.

`GET /api/admin/cache` and the existing Admin Evaluation Lab expose process-local aggregate cache attempts/hits/misses/failures, latency and calls avoided. Redis command attempts are not account-wide billing; memory/free-tier quota require the Upstash console. Saved-token and currency-cost values remain unknown unless measured. Public historical-price/reference-data caches and complete answer-cache coverage are still pending; this is not a claim that all seven requested cache classes are complete.

Research L1 and Redis L2 now share the publisher-verification implementation revision. Changes invalidate both layers. Reused-result counts are separate from recorded discovery requests avoided: a negative result can avoid zero requests, while a hybrid result can avoid two. Neither counter establishes monetary or token savings.

Private-derived evaluation publishing/model judging is disabled by default. The Quality100 publish and judge commands additionally require `--authorize-private-derived-export`; use it only after explicit user authorization of that export. Local capstone evaluation disables cloud I/O and Langfuse telemetry. The 25-answer local review packet is not evidence of independent human approval or successful model calibration.
