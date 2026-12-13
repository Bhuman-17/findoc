# FinDoc architecture

## Current implementation snapshot — 20 November 2026

Production uses OpenAI direct with GPT-5.4-mini (since v1.4.2; GPT-5-mini until OpenAI shut it down on 11 Dec 2026, ADR-23) and the same1536-d embedding family. The registry has 12 logical analysis agents and 21 governed skills, and chat adds the Conversation agent (agent 13, `backend/app/chat/conversation_agent.py`, 27 Nov); the retained legacy Board graph has12 persistent nodes. The API/runtime model clients are synchronous in worker threads or scoped asynchronous clients owned/closed by their call loop. First protected React reads wait for layout-phase token-provider installation.

Live A4 evidence verifies three identities, old-history retention, Admin/cross-owner denial, repaired SIP follow-up, existing-file page citation, qualified limited Board memo,20 layout checks and18 mobile checks. Source1947/0 and QA10/10 are separate from paid campaign results. Prior production RLS baseline28 tables; owner setup adds memory as table29. Source configuration has no HNSW/IVFFlat DDL. Read the Mentor Q&A for precise library/index/LCEL distinctions. Earlier dated checkpoints below are historical, not the current scope.


```mermaid
flowchart TD
    UI[React: reports, chat, Fin and Investment Board] --> API[FastAPI + Auth0 authorization]
    API --> SERVICES[RAG, ingestion, evidence and typed Fin actions]
    API --> QUEUE[Owned SQL BoardRun queue]
    QUEUE --> WORKER[LangGraph worker]
    WORKER --> TOOLS[Authorized specialist tools]
    TOOLS --> DATA[app/data: official filings and market providers]
    TOOLS --> FINANCE[app/finance: governed calculations]
    SERVICES --> DB[(Existing PostgreSQL + pgvector)]
    WORKER --> DB
    DATA --> SOURCES[NSE / issuer reports, SEC, Twelve Data, optional SimFin]
    WORKER --> TRACE[Langfuse + redacted execution logs]
```

The API authenticates source access; tools recheck ownership. The SQL queue and checkpoint saver use existing tables and unchanged thread/node identity. The normal launcher starts a separate worker; an in-process development mode remains compatible. A lease and heartbeat fence replaced workers before checkpoint/tool writes. No migration resets existing data.

Annual reports and market history are separate evidence. Supported readable consolidated income, balance and cash-flow rows retain period, INR scale, PDF hash, physical page and source label. Missing or ambiguous sections remain unavailable. Historical return illustrations do not predict future performance. US SEC/SimFin data never substitutes for Indian issuer financials.

See the code map below, [LangGraph guide](16_LangGraph_Guide.md), [demo](13_Demo_Script.md) and actual QA status.

## Current ownership and policy boundaries

Verified November 2: `db/scope.py` binds the verified subject to each SQL transaction; `db/row_security.py` enforces 25 restrictive FORCE RLS policies. `db/identities.py` adds identity mappings without reassigning legacy owners. Admin operational metrics do not grant private-content access. Two fixture owners passed database isolation checks; live two-account Auth0 acceptance remains pending.

`data/capstone.py` hash-verifies the seven educational PDFs and parses the pinned 17-row starter reference. `db/capstone_models.py` adds five owner-keyed tables. `finance/policy.py` governs risk tiers and escalation; `services/capstone_service.py` combines bounded AST-validated SQL, existing BM25/vector retrieval, citations and persisted local reviews. Research and Smart Context Ask FinDoc invoke this facade; no new graph identity or registered skill is implied.

Vectors are scoped by their canonical SQL chunk/document IDs, not LlamaIndex's reserved document metadata. Parallel retrieval copies request identity and preserves RRF weights; cached transports hold no query results or permissions. Existing worker claims use explicit maintenance scope and execution/heartbeats use owner scope. See developer details and measured limits.

## Request-loop isolation — 16 November 2026

`/api/live` is async and checks no database, queue lock or shared worker pool. Authentication keeps the verified subject in the request context and copies it into worker-side identity SQL. Redis admissions run through a dedicated eight-slot limiter; original local/distributed decisions and fail-open behavior are retained. Query admission, scope resolution, conversation/audit persistence, fallback routing and telemetry flush run off the ASGI event loop. Ingestion uses a separate four-worker capacity limiter, retains the existing global heavy-job queue, ownership checks, durable job IDs, extraction stages and recovery behavior, and records content-free stage/queue timings. Waiting in this live worker dispatcher is distinguished from an interrupted process. Four offline regressions cover liveness under blocked ingestion/shared-pool saturation, Redis, tenant scope and bounded ingestion concurrency. Live/load evidence remains a separate gate in QA_STATUS.md.

## Code map

`app/__init__.py` defaults `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS` and `MKL_NUM_THREADS` to one before numerical libraries import. API and Board tasks already provide request concurrency; bounded native pools avoid multiplying their memory reservations. Explicit process environment settings retain precedence. Governed formulas and numerical evidence contracts are unchanged.

The 1 November prompt/API increment adds `services/prompt_contracts.py` for owned
version/hash metadata and local router validation, `api/errors.py` for safe error
envelopes, and Admin-only `api/operations.py` for the prompt catalog. Existing
provider, financial and graph boundaries remain. See the developer reference
for actual execution and capstone delivery for the newly
supplied educational policy/schema package, whose seven PDFs are indexed as 29 pages and connected to owner-scoped portfolio SQL.

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | FastAPI lifespan, middleware and route registration |
| `backend/app/api/` | Authenticated document, chat, research and operations endpoints |
| `backend/app/core/` | Root `.env` settings, security and secret-redacting logging |
| `backend/app/db/` | Existing PostgreSQL/pgvector models and sessions |
| `backend/app/data/` | Twelve Data, SimFin, SEC, NSE annual-report discovery, public history and provider routing |
| `backend/app/finance/` | Governed metric resolver, comparisons, context, concentration optimizer and historical market calculations |
| `backend/app/skills/` | Reviewed metadata, lazy fixed callable loader, role/workspace/tool invocation policy and shared skill result envelope |
| `backend/app/investment/` | Persistent LangGraph, delegation, specialist decisions, Critic, authorized tools, evidence choices and SQL worker |
| `backend/app/services/` | RAG, ingestion, extraction, Auth0, MCP, voice, Langfuse and orchestration |
| `backend/app/fin/` | Typed, owned financial actions and saved artifacts |
| `backend/app/models/`, `schemas/` | Shared structured contracts |
| `frontend/src/app/WorkspaceApp.jsx` | Workspace shell and integration state; remains a large module |
| `frontend/src/app/styles/` | Named CSS layers in their original cascade order |
| `frontend/src/features/` | Chat, investment, research, comparison, portfolio and admin views |
| `frontend/src/fin/`, `mascot/`, `voice/` | Persistent Fin, 3D avatar and voice |
| `scripts/runtime/`, `diagnostics/`, `maintenance/`, `evaluation/`, `delivery/`, `tests/` | Grouped setup, checks and utilities |
| `docs/QA_STATUS.md` | Current verification results; earlier results remain archived |

Legacy `app.domain.financial`, `app.financial_data` and moved `app.investment` modules are tiny aliases to the canonical modules. They preserve module identity, private imports and monkeypatch behavior without duplicate implementations. `frontend/src/App.jsx` is a compatibility export.

Existing 12 graph node names and `BoardState` fields are preserved. Moving providers does not rename serialized nodes or recreate checkpoints. Data acquisition is separate from financial calculations and agent orchestration. Historical documentation and evidence are retained in the dated sibling archive recorded in QA_STATUS.md. Required acceptance fixtures remain in docs/qa/fixtures and evaluation/.

The shell and shared API route file remain large; this restructure does not claim every module has been decomposed.

## Shared financial research - 23 October 2026

`backend/app/services/financial_intelligence.py` is the shared facade for public company research and Board fundamentals. It reuses canonical adapters and governed calculations. Public statement observations can be reused through the existing PostgreSQL ResearchArtifact table for six hours; uploaded evidence bypasses that shared cache. Source dates remain visible. No schema reset, new provider runtime or new graph node is needed.

Ask FinDoc in Smart Context can serve explicit Tata Steel/Suzlon/TCS company research through `/api/query` or `/api/query/stream` without creating a Board evaluation. `/api/research/financial-intelligence` exposes the same public research for authorized clients in other workspaces. Selected Only rejects external research. Existing document analysis remains separate. DCF was subsequently restored as an explicit-assumption governed calculation; CrewAI and market multiples remain absent. This is a scoped routing improvement, not universal arbitrary-company chat coverage.

`backend/app/investment/report.py` validates the shared FinancialReport read model. KPIs retain company, period, scope, unit, definition, formula and source identity. Charts are made from numeric source points, not model prose; different durations and accounting definitions are not merged into a common series. Board reports require approved validated findings; simple public research states explicitly that no multi-agent evaluation ran. Existing saved state/status schemas remain compatible.

`backend/app/finance/research_skills.py` adapts a small reviewed subset of TraderMonty methodology, using local weekly-price calculations and source/date checklists. It does not install the repository or its trading/broker dependencies. The upstream MIT notice is retained in `backend/app/finance/TRADERMONTY_LICENSE.txt`. The optional Tavily adapter in `backend/app/data/web_research.py` requires a configured entitled key; no key is inferred. It accepts approved public publisher hosts with public DNS, TLS, redirects disabled, and byte/time limits. Search snippets are discovery, not verified financial metrics. No private upload content enters search.

Feature flags `FINANCIAL_INTELLIGENCE_ENABLED` and `BOARD_RESEARCH_REPORT_ENABLED` allow the new routing/delivery paths to be disabled. Regression and live acceptance results, rollback references and remaining blockers are recorded in QA_STATUS.md. Neither scoped evidence sufficiency nor successful execution certifies production readiness.

For an explicit news/Tavily request in Indian-stock Board mode, `investment/tools.py::required_tools` adds `market_news` to the existing Market role. The shared Tavily adapter searches only canonical public issuer/ticker terms. Its bounded approved-host fetcher rejects unsafe URLs, redirects and discovery indexes; original publisher narrative retains title, URL, publisher and publication/retrieval dates. These are separate news observations, never audited financial cells. Selected Only and report-only contracts do not silently permit this stock-news tool.

The first call in a new run attempts fresh search, subject to configured credentials and the local quota guard. Verification, reflection and resume reuse that run's owned BoardToolCall news snapshot, avoiding repeat provider calls. Verifier rejects a missing/tampered required observation; material news gaps remain visible while unrelated calculations can finish. `report.py` and `summary.py` preserve news sources in the final read model, and React renders Market News with original links. `board.tool.market_news` spans record sanitized invocation/status/count/timing/source references through existing Langfuse tracing. The final ITC case and exact preservation/regression receipts are in QA_STATUS.md; no node topology or state migration occurred.


## Evidence and safety

The 25 October skill increment wraps the existing weekly technical calculator through `skills.registry.invoke`; it does not add a second engine. `finance.market_analysis.history_observation` supplies the same versioned result to public research and Board history tools. FinancialReport carries additive `skill_results`; raw history and existing persisted Board state/schema remain compatible. Source prices are observed market references, while indicators are derived calculations. Role metadata is selected from the catalog; external skill prose/scripts are never executed or treated as authority.

One mounted `PublicSkillPanel` in the React shell reuses the authenticated public research endpoint in Dashboard, Research, Comparison and Portfolio. Selected Only disables public execution and hides the panel's retained public result. Ask FinDoc persists the same report through existing conversations; structured public context keeps eligible chart/issuer follow-ups away from unrelated selected PDFs or an old Board run. Direct research, Board entry points, typed Fin actions and Ask-the-Table now run the shared security check. See the increment audit and actual verification.

Uploaded contents are untrusted data. Financial questions combine document-scoped SQL metrics with narrative RAG as needed; BM25 and pgvector preserve page/file/chunk identities. SQL must be read-only and AST/table-allowlisted. Financial values, formulas and citations must resolve from authorized evidence. Conflicting or incomplete definitions remain explicit. Guardrails and human review retain the evidence ledger, route, source references and trace identifiers. Langfuse failures must degrade to versioned local prompts without breaking analysis.

### Historical tail-risk capability (25 October 2026)

`backend/app/finance/tail_risk.py::historical_tail_risk` independently adapts reviewed FinanceToolkit historical quantile/expected-shortfall methodology. It uses `finance/market_analysis.py::return_matrix`; `history_observation` invokes both optional skills on the same snapshot. The registry/loader allowlist is unchanged in design. `investment/report.py` adds a backward-compatible `tail_risk` delivery field and chart; graph/node/state/checkpoint identities remain unchanged. `services/financial_intelligence.py` routes public tail-risk requests and carries owned public news into summaries; it never carries private-document turns into public research. `frontend/src/features/research/PublicSkillPanel.jsx` selects the capability and the shared `FinancialResearchReport.jsx` renders its signed historical values. Runtime scope and limits: `COMPLETION_EVIDENCE.md`.

## Current financial capabilities and news routing (26 October 2026)

Six registered v1.0.0 skills wrap weekly technicals, historical tail risk, statement ratios, earnings quality, assumption-based DCF and aligned portfolio tail risk. `services/analytics_service.py` provides their shared workspace facade. The graph retains six roles and twelve nodes; these additions do not change persisted identities or checkpoint schema. Current scope and proof: PLATFORM_STATUS.md.

`services/news_intent.py` classifies approved public topics and informal issuer requests. `data/news_topics.py` owns fixed public search terms; user prose and private context never form provider queries. `services/news_research.py` produces the same FinancialReport used by chat and the single mounted `PublicNewsPanel.jsx` in Dashboard, Research, Compare and Portfolio. Public news requires Smart Context. Original publisher dates take precedence over update labels; malformed dates remain unverified. Failed searches never imply no news, and owned follow-ups preserve the immediately preceding subject and evidence gaps. No additional model call or Investment Board run is required.

## Shared Exa/Tavily discovery (1 November 2026)

`data/web_research.py::search_company` remains the compatibility facade used by public research, Ask FinDoc and Board news tools. `data/research_providers.py` adds bounded Exa REST/Tavily transports, provider-only/automatic/combined routing, sanitized operational accounting and Langfuse usage traces. Both transports use the existing canonical query plan and original-publisher verification; provider snippets never enter the financial metric ledger. `schemas/api.py::PublicResearchRequest` adds a validated public-news provider selection without changing ordinary chat contracts. `PublicNewsPanel.jsx` retains one session result across Dashboard, Research, Compare and Portfolio.

Configuration loads existing root `EXA_API_KEY` through backend settings; there is no frontend credential or model-provider change. The process-local public cache and quota remain deliberately separate from private document evidence. Redis/distributed billing enforcement is not implemented by this increment. Replay/Promptfoo/pytest transports use explicit offline accounting and cannot create live usage totals. Existing SQL tables, six skills, six roles, twelve nodes and checkpoints retain their identities. See [setup](15_Integration_Setup.md) and measured QA.

## Private cloud integration checkpoint - 6 November 2026

`services/object_storage.py` adds private owner-bound R2 originals alongside existing local files. `r2://` is an internal durable reference in the existing document/job records. Authorized API reads proxy checksum-verified files; workers retain owner scope. `services/stored_reports.py` uses the existing RLS-protected Fin artifact table for generated report metadata. No graph/schema/checkpoint identity changes occur. The twelve-role/twenty-one-skill design remains a target; six existing roles and skills are preserved.

`services/cache_service.py` supplies bounded TLS Redis reuse with hashed environment/owner/source/model/assumption/version keys, TTLs, leases, a shared research budget and fail-open behavior. `embedding_cache.py` implements the installed LlamaIndex KV interface. Retrieval reauthorizes current SQL nodes before cache hits and stores IDs/scores only. Public research and the governed six-skill registry reuse the same existing calculations/providers. Aggregate Admin metrics expose no private cache keys or contents. See [setup and operations](15_Integration_Setup.md#private-storage-and-cache-6-november-2026) and actual acceptance.

The same increment separates the pure AST SQL validator from eager SQL-service initialization (compatibility imports preserved), measures Auth0/JWKS/telemetry/persistence independently, documents Swagger 401/403 and adds Auth0 Authorization Code + PKCE. Non-owner database logins can no longer gain maintenance access solely by setting a GUC. Production startup rejects privileged/owner runtime connections; the current local owner login still requires a separate least-privilege deployment cutover.

## Ask FinDoc front door, specialists and production layer - 11 November 2026

- **Front door (`backend/app/chat`)**: one LangGraph flow (`graph.front_door`) with one LangChain tool-calling step (`router.decide`, the configured chat model, GPT-5.4-mini, via `langchain-openai`) chooses general / research / documents / Investment Board and the research tools. Deterministic layers run first or after: greetings skip the model call; fast lanes (FX, gold, macro, `$TICKER`) keep fixed code; application rules add one quote per named company, a dated web search for "this quarter"/news, a factsheet search for fund details, and a calculator call for explicit SIP/EMI maths. The report merely open on screen is a hint, not a document request.
- **Research graph with specialist agents**: `dispatch` (supervisor) -> market / fund / company / news / document / calculator agents in parallel (LangGraph `Send`) -> `collect` (labels [S#] [W#] [M#] [P#] [F#] [C#] in plan order) -> `compose` (streamed draft) -> `critic` -> optional single `revise`. The critic is deterministic: labels must exist, numbers must be grounded in sources/evidence, no internal audit labels; only a failed review costs a second model call (`CHAT_CRITIC_REVISE`).
- **Governed calculators** (`backend/app/finance/calculators.py`): SIP (start-of-month, optional step-up), lump sum, EMI, CAGR, goal SIP, inflation-adjusted value; Python arithmetic with formula and inputs, Indian digit grouping and lakh/crore forms; bad inputs are refused, never guessed.
- **Answer cards** (`backend/app/chat/cards.py`, `frontend/src/features/chat/AnswerCards.jsx`): quote, comparison, fund (returns chart), calculator (growth chart / EMI split) and dated news cards are built only from the answer's own labelled sources; up to three routable follow-up questions. `QueryResponse.cards` / `.followups` are optional fields.
- **Evaluation**: `evaluation/datasets/chat_front_door_gold.v1.json` (28 cases) scored by `app/services/evaluation/chat_eval.py`; `scripts/evaluation/chat_live_eval.py --live` runs it in-process (paid calls only with `--live`; reports outside the repo).
- **Production layer**: per-user request budgets (`app/core/rate_limit.py`; chat 20/min, upload 10/min, Board start 6/min, voice 30/min; Redis-shared when configured; 429 with Retry-After in the standard error shape), `/api/live` (process) and `/api/ready` (database) probes, `backend/Dockerfile` (API and MCP gateway, non-root, uv-locked), `frontend/Dockerfile` + `deploy/nginx.conf` (static SPA), `docker-compose.yml` (pgvector, MCP, API, web) and `.dockerignore` (no `.env`, uploads, logs or local runtimes in images).

### Deployment checklist

1. Choose the host (any Docker host: Azure Container Apps / App Service, Render, Railway). Build both images from the repo root.
2. Secrets only in the host's secret store or an env file outside the repo: Azure OpenAI, Auth0, DB, R2, Upstash, Exa/Tavily, Langfuse. The web image receives only public values (`VITE_API_BASE_URL`, `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID`, `VITE_AUTH0_AUDIENCE`).
3. Database: managed PostgreSQL 16 with pgvector. `APP_ENV=production` refuses to start unless the app role is least-privilege with forced RLS (`scripts/diagnostics/verify_rls.py`); use `APP_ENV=staging` only for the bundled local database.
4. Set `FRONTEND_URL` to the public web origin (CORS) and add the web origin to the Auth0 application's allowed callback, logout and web origins.
5. Point the platform health check at `/api/live` and the readiness/traffic gate at `/api/ready`.
6. Before go-live: the default gates, `chat_live_eval.py --live` on staging, an RLS verification, a restore test (`scripts/diagnostics/verify_postgres_restore.py`) and a review of rate limits for the expected traffic.

## Release 9: customer-facing experience - 12 November 2026

- **Answers for people**: the first sentence is the answer, then at most four bullets or one table; no audit headings and no "Sources" list in the text. The UI turns `[M1]` tags into small chips (hover shows the source), uses a plain status ("Live data · 3 sources", "Exact calculation", "From your documents") for customers and keeps review warnings for admins, and shows "AI-generated, can make mistakes; not investment advice" under every answer and the input box. Follow-ups keep their topic; a follow-up naming a new company no longer inherits the previous one.
- **Navigation**: Ask FinDoc is home; tabs are Markets & news, My reports, Compare reports, Portfolio, Investment Board. DCF / Valuation was removed from the product UI (backend analytics unchanged).
- **Portfolio Review** (`app/services/portfolio_review.py`, `/api/portfolio-review`, `features/portfolio/PortfolioReview.jsx`): Excel/CSV holdings or the four sample portfolios, stored in the caller's owner-scoped tables, checked with the deterministic capstone rules (single-company limits by risk category, risk tiers and mandatory escalation, data gaps, policy wording conflicts). In chat, the `review_portfolio` tool / portfolio rule and the portfolio specialist produce `[R#]` evidence and a portfolio card. Never an approval; building a portfolio stays with the Investment Board.
- **Fin, roles, Board**: draggable Fin with edge snapping, hover hint and mood reactions; role badges with a one-line explanation; plain Investment Board wording and readable errors.
- **Visual QA**: `scripts/e2e/capture_screens.mjs` signs in per role through Auth0 with credentials read by variable name from `.env` (never printed or stored), opens every tab, asks four questions, drags Fin and saves desktop and phone screenshots outside the repo.

## Release 11: answers like the approved mockup, and a finished light theme - 12 November 2026
- **Price comparisons and quotes**: KPI tiles for each listing (price, exchange, readable as-of time) and, for two listings, a Gap tile (ratio, difference, % gap) computed by the deterministic calculator the answer cites as `[C#]`. A line chart shows daily closes (one listing) or % change (two or more) over 1W / 1M / 1Y. A "How we calculated this" panel shows the formula, and the card notes when the two prices come from different days.
- **Price history API**: `GET /api/market/history?symbol=&days=` (signed-in users, chat rate budget) returns validated daily closes from the same cached public payload that reference quotes use, so a chart normally adds no provider call. Missing days are skipped, never filled; a chart that cannot be validated is simply not shown.
- **Clean answer text on the server**: `tidy_layout` removes audit headings ("Direct answer", "Key numbers", "What's missing / limits") and any trailing "Sources:" list before numeric and citation checks, so stored conversations, exports, voice and evaluation records match the UI. The writer gets no "(period n/a)" ledger text, is asked for about 120 words with the key number in the first sentence, and states one limitation in a sentence.
- **Answer UI**: source chips with readable titles, an icon Copy that copies clean text without citation tags, "View evidence", an "Ask next" row with comparison-specific follow-ups, and the disclaimer under a divider. One set of colour tokens per theme (`answer-r11.css`) covers answer text, cards, charts, chips, the composer, the welcome page and the Portfolio tab in light mode.
- **Scope (sports and other off-topic questions)**: `topic_blocked` recognises sports, entertainment and similar requests without a model call (score/match/vs patterns, leagues and tournaments), unless the same text carries a finance signal ("IPL media rights and Viacom18 revenue" stays in scope). A short "yes / go ahead / do it" inherits the scope of the previous question, so accepting an offer about a cricket score is refused instead of turning into a web search. The general assistant no longer offers to fetch non-finance information. Gold set: `scope-sports-1`, `scope-sports-2`; "period n/a" and "What's missing" are forbidden phrases.
- **Charts everywhere a stock is discussed**: `/api/market/history` tries public daily closes first (catalog listings, or any NSE/BSE ticker the source confirms by its own symbol and INR currency, e.g. TMPV → TMPV.NS), then for catalog companies the configured provider chain (Twelve Data, then Alpha Vantage, then public weekly). A `history` card is added when the user asks for a chart/trend or the live quote failed, using the tickers the planner sent to tools. A single stock is drawn green or red by its range change with High/Low/Last; when no source validates, the card says so instead of disappearing. When price tiles are shown, the writer is told not to repeat prices, ratio, difference or percentage.
- **Short replies to FinDoc's own question** ("All", "stocks") keep the earlier topic. "View evidence" shows only when the answer has sources (or for admins).

## Owner memory and follow-up continuity - 16 November 2026

`chat/conversation_context.py` resolves short follow-ups from owner-authorized message history and additive `chat_state` fields (subjects, period, numbers, prior answer type, document scope and rolling summary). General explanations bypass model routing and document search; company, period and document continuations preserve their evidence route. Persisted state survives reloads. Existing graph/node identities and checkpoint versions remain unchanged.

`services/user_memory.py` stores only a bounded schema of stable finance preferences in `findoc_user_memory`. This is the 29th protected table: FORCE RLS, owner-only policies, no maintenance/admin bypass for this table, and runtime role grants. Application reads also require the authenticated owner and reject system scope. Missing tables safely disable persistent memory; existing chat remains available. Profiles enter router/composer/Board as preference data, never document evidence. Own-chat recall joins only the caller's conversations/messages and returns chat links. No document contents, credentials or arbitrary remembered instructions are stored.

`services/provider_health.py` classifies provider authentication/throttling/server/timeout/transport failures. Chat returns `ok: false` and the retry notice instead of a scope/evidence denial. Bounded process counters are Admin-only; logs contain classification/status, not provider response bodies. This status remains an error in evaluation/load collectors.

## v1.0.1 provider and request routes - 19 November 2026

`core/model_provider.py` owns provider-specific SDK, LangChain and LlamaIndex construction. `LLM_PROVIDER=azure|openai` defaults to Azure for compatibility; OpenAI uses gpt-5.4-mini (gpt-5-mini until v1.4.1; ADR-23) and text-embedding-3-small with 1536-dimensional vectors. Chat, Board, ingestion/query embeddings, NL2SQL, vision and optional evaluation clients select the same provider. Azure credentials are optional in OpenAI mode. Answer/ranking and embedding cache identities include provider/model; other Redis data is retained. No existing vectors are re-embedded by deployment.

`chat/small_talk.py` is a route, not an agent. Whole-message greetings run before document scope and model planning, persist conversation state, and return three suggested prompts without citations. Mixed questions continue normally. Listing metadata in `data/listing_status.py` handles unlisted issuers; simple company investment research remains distinct from the existing budgeted Board decision path. Missing optional demo dashboard tables return an empty year, while real database transport failures remain errors.

Model health probing is opt-in, production-only and cached for at least five minutes; /api/live never probes a model. Paid background judging defaults off. Markets retains its production AI explanations with a provider/model-scoped fifteen-minute cache and one batch per window; Redis reservations are atomic and held for the full window, and outages/failures cannot trigger repeated paid attempts. Development/test mode does not generate annotations by default. Tests block real model transports. Polling stops while hidden, avoids overlap and backs off to thirty seconds. Auth0 uses persistent refresh-token storage, an eight-second authorization timeout and a ten-second sign-in recovery boundary; logout clears only Auth0 cache entries, retaining FinDoc history.

GPT-5 request options are normalized at the model boundary: no sampling knobs or legacy token field are sent, normal completions are bounded at 3000 tokens and the opt-in health probe uses 256. LlamaIndex NL2SQL adapts its constructor fields before serialization. Warm-up performs no completion and at most one free root GET per five minutes. Provider HTTP400 is an explicit safe availability failure, not a legacy-routing fallback. The original one-token verification HTTP400 is retained; its response body was not saved, so no exact provider reason is claimed and no paid verification is repeated.
