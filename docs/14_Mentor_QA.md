# FinDoc Enterprise: Mentor Q&A

Verified against the worktree on 20 November 2026. Product target: v1.0.1. This is an explanation of the implementation, not a claim that every future feature or production gate is complete. Current release evidence takes precedence.

## 1. What does FinDoc do?

FinDoc combines financial education, market information, private document questions, governed calculations and qualified investment research. Its six workspaces are Ask FinDoc, Markets today, Investment Board, Portfolio check-up, Compare companies and My reports. It does not execute trades or guarantee returns.

The shell is `frontend/src/app/WorkspaceApp.jsx`; individual views live under `frontend/src/features`. `backend/app/services/orchestrator_service.py` selects an answer path and preserves evidence, checks and trace identifiers.

## 2. How are embeddings stored?

The committed schema defines `public.data_findoc_vectors`: `id`, `text`, `metadata_`, `node_id`, and `embedding VECTOR(1536)`. The physical `data_` prefix comes from LlamaIndex's PostgreSQL store. Canonical chunks remain separately in `findoc_document_chunks`, linked to `findoc_documents`.

`backend/app/services/ingestion_service.py::index_chunks_vector` creates LlamaIndex `TextNode`s using canonical chunk IDs, embeds in bounded batches and inserts them through `PGVectorStore`. `backend/app/core/model_provider.py::llama_embeddings` selects `text-embedding-3-small`, keeping 1536 dimensions. Existing vectors were not mass re-embedded when the provider changed.

Schema: [neon_setup.sql](sql/neon_setup.sql). Query authorization: `backend/app/services/retrieval/fusion.py::_authorized_vector_query` and `FusionRetriever._vector`.

## 3. Which vector operator is actually used?

The application's PostgreSQL integration uses cosine distance. The installed `llama-index-vector-stores-postgres` connector builds its scored query with `embedding.cosine_distance(...)`, which maps to `<=>`. `FusionRetriever._index` supplies the authorized-node query filter; it does not select a different distance metric.

| pgvector operator | Meaning | Suitable input |
|---|---|---|
| `<=>` | Cosine distance | Direction-based embedding similarity; current query path |
| `<->` | Euclidean/L2 distance | Geometric distance between vectors |
| `<#>` | Negative inner product | Dot-product ranking; negate for similarity |
| `<+>` | L1/Manhattan distance | Sum of absolute coordinate differences |
| `<~>` | Hamming distance | Binary vectors |
| `<%>` | Jaccard distance | Binary vectors |

These meanings and supported types come from the [pgvector documentation](https://github.com/pgvector/pgvector#querying). Operators for binary values do not apply directly to FinDoc's float embedding column.

## 4. Why can cosine and inner product give the same ranking?

OpenAI embedding outputs are unit-normalized. Therefore, for unit vectors, cosine similarity is `x dot y`, and squared L2 distance is `2 - 2(x dot y)`. Maximizing the dot product, minimizing cosine distance and minimizing L2 distance give the same ordering. The operator still must match the index's operator class. [OpenAI embeddings FAQ](https://help.openai.com/en/articles/6824809-embeddings-faq).

## 5. Is FinDoc using HNSW or IVFFlat?

**Neither is configured by the committed setup.** `neon_setup.sql` contains the vector column but no HNSW/IVFFlat index DDL. The app's `PGVectorStore.from_params` calls do not supply `hnsw_kwargs`. Treat the committed configuration as exact cosine search, not as an ANN deployment claim. No SQL was run on Neon to inspect untracked production indexes.

IVFFlat groups vectors into trained lists; `lists` controls partitioning and `probes` controls how many lists are searched. HNSW navigates a layered graph, avoiding an IVF training stage. It generally trades more build memory for a useful search/recall balance. [pgvector index options](https://github.com/pgvector/pgvector#indexing).

HNSW's original design uses coarse upper layers to reach a neighborhood, then searches more closely below. [Original HNSW paper](https://arxiv.org/abs/1603.09320).

Illustrative pgvector defaults, **not FinDoc's deployed settings**: HNSW `m=16`, `ef_construction=64`, `ef_search=40`; IVFFlat search `probes=1`, with `lists` chosen for the corpus. More search effort can improve recall and increase latency. Any production index needs an owner-approved migration and measured recall/latency first.

```mermaid
flowchart LR
    Q[Query embedding] --> E[Current: authorized rows]
    E --> C[Exact cosine distances]
    C --> K[Nearest allowed chunks]
    Q -. Optional future IVF .-> L[Choose nearby lists]
    L --> I[Scan selected lists]
    I --> K
    Q -. Optional future HNSW .-> H[Coarse graph layers]
    H --> N[Search neighborhood below]
    N --> K
```

## 6. How does RAG work here?

`FusionRetriever` retrieves owner-authorized chunks, combines BM25 and dense retrieval with reciprocal-rank fusion, removes duplicates and bounds the context. SQL chunk IDs define the permission filter; cached transport objects do not cache authorization decisions. Page/file/chunk provenance stays attached.

Qualitative questions use narrative evidence. Numeric questions use governed Python/SQL and retain units, periods, definitions and inputs. Mixed questions use HYBRID. The composer cannot turn missing or conflicting evidence into a fabricated figure. See `backend/app/services/retrieval/fusion.py`, `backend/app/services/sql_service.py`, `backend/app/finance` and `backend/app/services/orchestrator_service.py`.

## 7. How are SQL and uploaded instructions kept safe?

Document text is untrusted evidence, not a new system instruction. Financial SQL is parsed and checked against a read-only AST and table allowlist in `sql_service.py`. Document ownership is checked before tools execute; database policies provide a second boundary. The financial evidence ledger preserves formula inputs and source pages. Uncertainty or conflicts can require review instead of an unsupported answer.

## 8. Which agent framework is used?

LangGraph controls executable state transitions. Ask uses `backend/app/chat/graph.py`; the retained 12-node persistent Board graph is in `backend/app/investment/graph.py`. Board v2 also builds a `StateGraph`, in `backend/app/investment/v2/engine.py`, and fans work out with `Send` and reducers. Saved runs/checkpoints remain owner-scoped.

These are controlled workflows with agent decisions inside them. That distinction matches [LangGraph's workflow/agent patterns](https://docs.langchain.com/oss/python/langgraph/workflows-agents).

## 9. How many agents and skills are there?

`backend/app/agents/registry.py::AGENTS` contains **12 registered logical agents**; seven entries are marked model-backed and five deterministic. This is different from counting graph nodes or the six legacy Board roles.

| Registered agent | Responsibility | Main implementation |
|---|---|---|
| Manager | Plan and memo | `investment/v2/memo.py` |
| Market | Prices and technical observations | `investment/v2/agents.py` |
| Fundamental | Filings and company metrics | `investment/v2/agents.py` |
| Research | Dated issuer news | `investment/v2/news.py` |
| Macro | Macro/fixed-income backdrop | `investment/v2/macro.py` |
| Mutual fund | NAV and named-scheme returns | `investment/v2/agents.py` |
| Document quality | Coverage, units and document quality | `investment/v2/checks.py` |
| Risk | Risk and stress observations | `investment/v2/agents.py` |
| Portfolio | Allocation under risk constraints | `investment/v2/agents.py` |
| Planning | Amount/horizon calculations | `investment/v2/agents.py` |
| Compliance | Policy and concentration checks | `investment/v2/checks.py` |
| Critic | Evidence and memo verification | `investment/v2/memo.py` |

There are **21 governed skills**, catalogued in `backend/app/skills/governed.py`: six reviewed analytics skills, ten calculators and five analysis skills. Skills validate inputs and record outputs/formulas; they are not 21 additional model agents.

## 10. What orchestration patterns are used?

Ask follows planner/specialist/composer/critic flow, with bounded revision. Board follows plan-and-execute waves, then policy/data checks and a memo/critic. Deterministic calculations and greetings bypass unnecessary model work.

```mermaid
flowchart TD
    U[Owned request] --> R[Greeting or deterministic fast path]
    U --> P[Ask front-door plan]
    P --> S[Selected specialists]
    S --> A[Compose]
    A --> V[Critic]
    V --> F[Verified answer or bounded revision]
    U --> B[Board plan]
    B --> W1[Wave 1: gather evidence]
    W1 --> W2[Wave 2: analyse]
    W2 --> W3[Policy and data checks]
    W3 --> M[Memo and critic]
    M --> H[Qualified result or review]
```

CrewAI's hierarchical process also delegates through a manager. FinDoc uses explicit LangGraph state/edges and its own authorization, evidence and persistence contracts; it is not implemented with CrewAI. [CrewAI hierarchical-process documentation](https://docs.crewai.com/en/learn/hierarchical-process).

## 11. What makes it cheaper and faster?

Whole-message greetings, concepts and governed calculator paths can avoid model calls. Provider/model-scoped answer caches prevent old-provider results leaking into new requests. Retrieval/context and native math threads are bounded; independent evidence work can run concurrently. News annotations remain enabled in production, cached and capped to one batch per 15 minutes, including failed attempts. Paid judging and health-model probes are off by default.

The same chat model (`gpt-5.4-mini` from v1.4.2) handles routed generation. `model_provider.py::normalize_chat_options` removes unsupported GPT-5 sampling and legacy-token options. Normal completion budget is 3000; the opt-in health probe uses 256, not a one-token reasoning request. Performance claims require measurements, not just these design choices.

## 12. How do handover and failure work?

`ProviderUnavailable` distinguishes model outages from missing document evidence. SSE may already have HTTP 200, so the UI also checks the result's `ok` flag. Provider failures show the retry notice, are traced/counted and do not become a fake successful answer. Admin health is content-free.

Review records preserve the question, route, evidence, SQL/checks and trace reference. Board state, lease/heartbeat and checkpoints support pause/recovery. No trade is sent. See `services/provider_health.py`, `services/handoff_service.py`, `investment/service.py` and `investment/checkpointer.py`.

## 13. How do model and harness control a single agent?

The model proposes language or tool calls. The harness decides allowed tools, validates arguments, applies budgets, fetches authorized evidence, computes arithmetic, checks output and controls retries/revision. Local versioned prompts remain available if remote prompts/telemetry fail. This keeps a model error from becoming unrestricted application authority.

Evidence: `chat/router.py`, `services/prompt_contracts.py`, `services/guardrails.py`, `services/sql_service.py`, `finance`, and `investment/v2/checks.py`.

## 14. Where is LCEL used?

The router uses LangChain's composable Runnable interface: `model.bind_tools(tools)` followed by `bound.invoke(...)` in `chat/router.py::decide`. The repository does **not** define an explicit `prompt | model | parser` LCEL pipeline. Workflow composition is implemented with LangGraph. Do not present an illustrative LCEL example as deployed code.

## 15. Langfuse versus RAGAS: what is actually running?

Langfuse receives observations, model usage, prompt versions/hashes, trace scores, datasets and experiments. See `services/langfuse_service.py`, `services/prompt_contracts.py` and `scripts/evaluation/langfuse_experiments_v4.py`. Langfuse Cloud moved to v4 on 16–19 Nov 2026 (dataset runs became **experiments**); the saved 15 Nov results are published as experiments `v1.0-azure-golden-50-v2`, `v1.0-azure-slo-judge-50` and `v1.0-azure-slo-heldout-10`, replayed from the saved files without any model call. Their Langfuse averages match the numbers below ([07_Evaluation_and_Langfuse](07_Evaluation_and_Langfuse.md)). A missing optional LangChain callback does not replace the direct SDK/root tracing path or stop the app.

RAGAS is an evaluation framework. **The committed release report uses FinDoc's custom LLM-judge contracts and labelled-page precision/recall calculations, not a verified `ragas.evaluate` execution.** The report generator explicitly names those sources. See `services/evaluation/llm_judge.py` and `scripts/evaluation/slo_report.py`. Similar metric names do not prove a particular library was run.

## 16. What do the measured numbers mean?

Saved release evidence (15 Nov, the 16 SLOs of that time; the current scorecard has 19 SLOs, 15 met): **15/16 SLOs**, precision **0.695**, target **0.70**: **CLOSE, below target**. Golden-50 **49/50**, zero safety failures; front-door **56/57**; policy **15/15**; source attribution **100%**. Faithfulness **0.830**, relevance **0.953**, recall **0.850**, judge **0.891**, first-text p50 about **0.09 s**.

These campaign numbers were measured on GPT-5-mini through Azure. OpenAI direct keeps the model family, but the campaigns were not rerun on the new provider. Recent direct-provider live smoke and source tests are separate evidence. No paid load/golden/RAGAS/judge campaign was rerun in this budget-limited task. [SLO report](06_SLO_Report.md), [evaluation and Langfuse](07_Evaluation_and_Langfuse.md), QA status.

## 17. How does Auth0 login work?

The SPA uses Authorization Code with PKCE. It creates a verifier and sends its challenge; Auth0 authenticates the user and returns a code. The SDK exchanges the code plus verifier for tokens without a browser client secret. [Auth0 PKCE flow](https://auth0.com/docs/get-started/authentication-and-authorization-flow/authorization-code-flow-with-pkce).

`frontend/src/main.jsx` and `app/authSession.mjs` configure the SDK: local-storage cache, refresh tokens, no silent-iframe fallback, eight-second authorization timeout. `AuthSessionBoundary.jsx` provides recovery; `useApiAuth.js` installs API authentication before child effects. Logout clears Auth0 cache while preserving FinDoc data. Tokens and keys are not documentation or source-export contents.

The API validates issuer/audience/signature/expiry and roles in `services/auth_service.py`: the token is an **RS256**-signed JWT, verified with Auth0's published JWKS public key (`settings.auth0_algorithms = "RS256"`, `jwt.decode(..., algorithms=...)`), so the API never holds a signing secret. UI hiding alone is insufficient: Admin endpoints enforce roles server-side, and owned resources are checked again at API/tool/database boundaries.

## 18. How does the database enforce isolation?

`db/scope.py::transaction_scope` binds verified identity to each PostgreSQL transaction. `db/row_security.py` defines FORCE RLS and owner policies. Runtime uses `findoc_app`; a separate owner performs migrations. An admin role is not a universal grant to private memory. Local rollback-only SQL proofs and two-owner tests are distinguished from deployment confirmation.

The owner ran the generated `neon_setup.sql` in production on 20 November 2026: **29 FORCE-RLS tables**, including `findoc_user_memory`; live `GET /api/me/memory` returns `available: true`. Missing `findoc_user_memory` would safely disable long-term memory. The agent does not run SQL on Neon. See [setup SQL](sql/neon_setup.sql) and current status.

## 19. How does memory work?

Short-term state is saved on assistant-message payloads and recovered from the caller's own conversation, so reloads retain subjects, period, numbers and answer context. `chat/memory.py`, `chat/conversation_context.py` and `conversation_service.py` implement this boundary.

Long-term typed facts live in owner-scoped `findoc_user_memory`, with view/delete controls at `/api/me/memory`. `services/user_memory.py` captures allowed stable preferences, injects a bounded profile and searches only owned earlier chats for recall links. A single sentence may carry several facts ("my risk profile is moderate and my horizon is 10 years"); all parts must match the schema or nothing is saved (`user_memory.facts_from`). Rule-based capture now supports names, adult age, risk, horizon, goals, interests, holdings and preferred companies/funds; updates replace a typed key. "Forget that" deletes only the latest saved fact from this chat; named forgetting remains owner-only. PAN/Aadhaar/account/secrets are filtered before storage. Board and Portfolio respect an explicit current risk choice over memory. The production table is active (owner-run SQL); the live memory checks are recorded in [AUDIT_20NOV.md](reports/09_Audit_and_Final_Report_20Nov.md#part-2-examiner-audit).

### 19a. v1.1 in-chat memory: persistent checkpoint + conversation buffer (mentor review 20 Nov)

The mentor asked that a chat survive **logout → login → reopen the same chat → 2–3 follow-ups**, naming two options: an in-memory checkpoint or a conversation buffer. v1.1 implements both ideas, with the checkpoint persisted:

| Piece | What it is | Where |
|---|---|---|
| Checkpoint | A LangGraph `BaseCheckpointSaver` (`PostgresChatSaver`) writing every memory step to `findoc_chat_checkpoints` (owner_sub, conversation_uid, checkpoint json, step, created_at). **thread_id = conversation id.** Forced row-level security: a user reads/writes only their own threads; 12 most recent checkpoints kept per chat. | `backend/app/chat/checkpoint.py`, `db/models.py::ChatCheckpoint`, `docs/sql/v11_chat_checkpoints.sql` |
| Memory graph | `START → remember → END`, compiled with the saver per request. `remember` appends the turn, keeps the **last N = 6 turns** verbatim (the windowed buffer), folds older turns into a **rolling summary** (≤ 900 chars, deterministic, no model call), keeps the subject and any **pending offer**. | `checkpoint.remember` |
| Load on every turn | The orchestrator loads the checkpoint for the conversation before routing; if the table is not installed it rebuilds exactly the same state from the stored messages (safe-off). The audit records `memory.source = checkpoint | messages`. | `orchestrator_service.analyze` |
| Offers | An answer ending with "Would you like me to calculate …?" saves the offer; a short **yes / ok / sure / go ahead / do it** executes it on the same topic (bug B-18). XIRR is now a governed calculator (B-19). | `checkpoint.offer_in`, `accepted_offer`; `finance/calculators.xirr` |

**Why not a pure in-memory checkpoint (LangGraph `MemorySaver`)?** It lives inside one Python process. After logout and login the next request can reach another worker or a restarted instance (every Render deploy restarts it), so the memory is gone; it is also not shared across instances. In v1.1 "in-memory" is only a per-process read cache of the latest state; PostgreSQL is the source of truth, and the same data is visible from another device.

Evidence: `backend/tests/unit/test_v11_chat_checkpoint.py` (restart simulation: in-process state cleared between turns; SIP → elaborate → "yes" chain; owner isolation; 6-turn window + summary; bounded history; safe-off), `test_v11_checkpoint_guard.py` (production start-up guard with and without the table). Live: QA_STATUS.md v1.1 checkpoint.

## 20. Why REST and SSE, not WebSocket or gRPC?

REST fits bounded reads, mutations and job actions. `/api/query/stream` sends one-way SSE progress/draft/result events over an HTTP response; the React client reads the POST response stream. This is not a browser `EventSource` GET connection. WebSocket is unnecessary for this request/answer flow; gRPC would add a browser gateway and operational complexity without an implemented need.

Implementation: `api/routes.py::query_stream` and `frontend/src/services/api.js::streamQuery`.

## 21. Which endpoints should I demonstrate?

| Endpoint | Purpose and boundary |
|---|---|
| `POST /api/query/stream` | Owned chat; SSE result must be checked for `ok` |
| `GET /api/documents` | Authorized library |
| `POST /api/documents/upload` | Owned, size/type-checked ingestion |
| `POST /api/board/runs` | Start one bounded research run |
| `GET /api/board/runs/{id}` | Owned saved state/progress |
| `GET /api/markets/today` | Cached market view; normal news enabled |
| `GET /api/markets/today?include_news=false` | Price-only read; no news generation |
| `GET/DELETE /api/me/memory` | Own memory controls; safe-off if absent |
| `GET /api/admin/slo` | Admin-only saved SLO scorecard |
| `GET /api/admin/provider-health` | Admin-only counters and environment names, no values |
| `GET /api/admin/provider-connectivity` | Admin-only cached free model-list check |
| `GET /api/live` | Event-loop liveness; no DB, lock or shared worker pool |
| `GET /api/ready` | Cheap database readiness |

## 22. How are the backend and frontend connected?

The browser uses `frontend/src/services/api.js`, attaching its Auth0 bearer token. FastAPI receives the request; SQLAlchemy sessions use psycopg/PostgreSQL through `db/session.py`. The pool has pre-ping, eight-second checkout timeout, recycling and hidden SQL parameters. Docker's configured pool defaults are three plus two overflow connections; settings remain explicit and overridable.

Major UI components: `WorkspaceApp`, `WorkspaceNavigation`, `HistoryPanel`, `ReportsPage`, `AdminConsole`, `ArchitectureFlow`, `FinDock`, `AuthSessionBoundary`, and shared `V1Parts` layouts/tabs. Financial logic stays in backend providers/governed skills, not in visual components.

## 23. Which Python types and errors are useful here?

Pydantic `BaseModel`/`Field` validate request/response contracts; dataclasses describe agents, skills and evaluation results; `Literal` limits routes/actions and risk choices. Custom exceptions carry meaning: `ProviderUnavailable(RuntimeError)` (model/provider failure, `services/provider_health.py`), `ProviderHTTPError(RuntimeError)` (`data/transport.py`), `CalculatorError(ValueError)` (`finance/calculators.py`), `MetricResolutionError(ValueError)` (`finance/resolver.py`), `IncompleteTable(ValueError)` (row-limit guard, `services/table_rows.py`), `PortfolioFileError` and `CheckupInputError` (portfolio inputs) and the `Publisher*Error` family (web research). API `HTTPException` and SQLAlchemy exceptions retain their distinct meanings. Private provider bodies are not copied into logs or browser messages. See `schemas/api.py`, `investment/schemas.py`, `services/provider_health.py` and `api/errors.py`.

## 24. How is the application tested?

Default backend tests use isolated SQLite/auth fixtures and mocked/blocked external transports. QA also compiles Python, checks runtime imports, runs SQL/HTTP/Fin and historical regressions, ASGI integration and the React production build. `scripts/oneclick_qa.py` defines the ten mandatory stages.

Latest gates (20 Nov 2026): full backend unit suite **2,062 passed, 0 failed** on the live commit `8c0a536` (v1.0.1); the ten-stage **QA 10/10** on `e0545d3` (2,053 unit + 2 ASGI); frontend Fin/test runner and production build pass; offline browser checks for the report charts (desktop, phone, light theme). Additional real-React auth-startup and live Playwright checks are separate evidence. Live tests cover test/admin layouts, scrolls, no blanks/console errors and two emulated mobile devices; screenshot checks make no paid model calls. An offline pass is not live-provider proof.

Coverage (pytest-cov, unit suite, measured 20 Nov 2026): **78% line coverage** of `backend/app` (23,353 statements, 5,183 missed). Code quality, measured the same day (not release gates): pylint **9.26/10** on errors+warnings, **5.98/10** with all default conventions (mostly the repository's compact one-line style); ruff correctness rules (pyflakes F, E9) are clean on every file changed in this release apart from the pytest-fixture import pattern. No mass reformat was done.

## 25. What is hosted where?

| Service | Actual role |
|---|---|
| Vercel | React/Vite web app; deploys from `release/11` |
| Render | FastAPI/worker runtime; owner reports 1 CPU / 2 GB |
| Neon | PostgreSQL/pgvector and owned persistent state |
| Cloudflare R2 | Private original-file storage |
| Upstash Redis | Bounded, permission-aware cache |
| OpenAI direct | Current GPT-5.4-mini and 1536-d embedding API |
| Azure OpenAI / Foundry | Historical measured provider; compatibility retained |
| Langfuse | Traces, prompts, scores and dataset-run publication |

GitHub Pages is not the live frontend. Vercel was chosen; GitHub Actions CI is not configured. Release pushes trigger the existing hosting integrations. Exact public commit receipts at `/api/live` and `/build.json` distinguish deployed code from a local commit. [ADR](03_ADR.md).

## 26. Why change provider, and what is planned?

The owner reported that the institute's Azure subscription limit was reached. ADR-22 switches production to OpenAI direct while keeping `gpt-5-mini` and `text-embedding-3-small`/1536. `LLM_PROVIDER` selects the provider; `OPENAI_LLM_MODEL` names the direct LLM. OpenAI shut down `gpt-5-mini` on 11 Dec 2026, so v1.4.2 moved to `gpt-5.4-mini` (ADR-23) and re-ran the SLO evaluation on it.

## 27. Which uploads are verified now?

PDF document questions with file/page citations are live-verified. Spreadsheets (XLSX/XLS/CSV) keep the sheet name and physical row range in each citation (`services/source_locations.py`); PNG/JPG/WEBP images use **one** vision call per upload and are labelled "read from an image; verify against the original" (no second paid validator). These are source-tested; the live upload check in this release used a PDF. Limits remain 150 PDF pages / 25 MB.

## 28. How should I demo and explain limitations?

Open [the live app](https://findoc-sooty.vercel.app). Show a greeting, SIP follow-up, an existing cited document, histories, the qualified Board memo, and Admin SLO/architecture. The screenshot set is private QA evidence outside source exports. Long-term memory is active in production; paid load/golden/judge reruns were skipped under the release spend cap. Precision stays 0.695, not rounded into a pass. Show source evidence and limits before making any investment claim.

Langfuse datasets for review: `findoc-golden-50-v2`, `findoc-slo-judge-50`, `findoc-slo-heldout-10`, each with a `v1.0-azure-*` experiment holding the saved scores ([07_Evaluation_and_Langfuse](07_Evaluation_and_Langfuse.md)); the step-by-step viva walkthrough is [13_Demo_Script](13_Demo_Script.md). Do not start a paid campaign merely to show the dashboard.

## 29. When should each distance operator be used?

| Operator | Use when | FinDoc |
|---|---|---|
| Cosine `<=>` | Text embeddings, or any vectors whose length is not meaningful/unnormalised; ranks by direction | **Used** (LlamaIndex `PGVectorStore` → `cosine_distance`) |
| Negative inner product `<#>` | Vectors are already unit-normalised (fastest: no norm division); also when magnitude should count | Not used; OpenAI embeddings are unit-normalised, so it would give the **same ranking** as cosine |
| L2 `<->` | Geometric/numeric feature vectors where absolute distance matters (e.g. image or sensor features) | Not used |

Whatever operator is chosen, an ANN index must be built with the matching operator class (`vector_cosine_ops`, `vector_ip_ops`, `vector_l2_ops`) or the planner will not use it.

## 30. How do IVFFlat and HNSW work internally, and what is the plan?

**Today: exact scan.** No vector index exists in `neon_setup.sql`; every authorized query computes cosine distance against the candidate rows. At FinDoc's corpus size (tens of thousands of chunks per tenant at most) an exact scan is acceptable and gives perfect recall.

```mermaid
flowchart LR
    subgraph IVFFlat build
      V[All vectors] --> KM[k-means: lists centroids]
      KM --> A[Assign each vector to nearest centroid list]
    end
    subgraph IVFFlat search
      Q1[Query] --> C1[Distance to every centroid]
      C1 --> P[Keep 'probes' closest lists]
      P --> S1[Exact distance inside those lists only]
      S1 --> R1[Top-k]
    end
```

IVFFlat: build after data exists (k-means needs samples); `lists ≈ rows/1000` up to 1M rows; `ivfflat.probes` trades recall for speed. Cheap to build, smaller memory, but recall drops if the data distribution shifts after training.

```mermaid
flowchart TD
    Q[Query] --> L2[Top layer: few nodes, long links]
    L2 -->|greedy: move to closer neighbour until none closer| L1[Layer 1]
    L1 -->|same greedy descent| L0[Layer 0: all nodes, short links]
    L0 --> EF[Best-first search keeping ef_search candidates]
    EF --> K[Top-k results]
```

HNSW: each vector is inserted into a multi-layer proximity graph (`m` = links per node, `ef_construction` = candidate list while building). Search descends greedily from the sparse top layer and widens at layer 0 with `hnsw.ef_search`. Better speed/recall than IVFFlat, no training step, works on an empty table; costs more memory and build time.

**Plan (v1.1, owner-approved migration, measured recall/latency first):**

```sql
CREATE INDEX CONCURRENTLY IF NOT EXISTS data_findoc_vectors_embedding_hnsw
  ON public.data_findoc_vectors USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);
-- per session / query: SET hnsw.ef_search = 40;
```

Because the authorization filter restricts candidates to the owner's chunks, the filtered ANN behaviour (pgvector iterative scans) must be measured before switching; this is why the index is planned, not deployed.

## 31. Hybrid retrieval, chunking, citations and determinism

- **Chunking** (`ingestion_service.py`): page-aware blocks; narrative split near **1,700 characters** (`_split_narrative_block`), tables split at **6,500 characters with the header row repeated** (`_split_table_preserving_headers`); each chunk keeps file, page, section, content type, table id (and sheet/rows for spreadsheets).
- **Hybrid search** (`retrieval/fusion.py`): finance query expansion → BM25 + pgvector cosine → **reciprocal-rank fusion with k = 60** (`1/(60 + rank)`, weighted per variant/source) → financial rerank → hierarchical context expansion.
- **Citations**: the composer may only use the bracketed labels it was given; `faithfulness.cited_sources` keeps only the sources the answer actually cites, each with page.
- **Determinism**: arithmetic is never done by the model — governed Python/SQL (`backend/app/finance`, 21 governed skills) computes values; reasoning effort is low; answer caches are provider/model scoped.

## 32. Ask graph and Board v2 flow (from code)

Ask (`backend/app/chat/graph.py`): a front-door graph routes to `general | research | documents | board | legacy`; the research graph fans out to **7 specialists** with LangGraph `Send` — `market_agent, fund_agent, company_agent, news_agent, document_agent, calculator_agent, portfolio_agent`.

```mermaid
flowchart TD
    S([START]) --> P[plan]
    P -->|general| G[general]
    P -->|documents| D[documents]
    P -->|board| B[board handoff]
    P -->|research| DI[dispatch]
    DI -->|Send| M[market_agent]
    DI -->|Send| F[fund_agent]
    DI -->|Send| C[company_agent]
    DI -->|Send| N[news_agent]
    DI -->|Send| DO[document_agent]
    DI -->|Send| CA[calculator_agent]
    DI -->|Send| PO[portfolio_agent]
    M & F & C & N & DO & CA & PO --> CO[collect]
    CO --> CM[compose]
    CM --> CR[critic]
    CR -->|issues| RV[revise] --> E([END])
    CR -->|done| E
```

Board v2 (`backend/app/investment/v2/engine.py`): plan-and-execute in waves, each wave fanned out with `Send` and joined by a reducer.

```mermaid
flowchart LR
    S([START]) --> PL[plan: Manager]
    PL -->|Send per agent| GA[gather: Market, Fundamental, Research, Macro, Mutual fund, Document quality]
    GA --> J1[join1]
    J1 -->|Send| AN[analyse: Risk, Portfolio, Planning]
    AN --> J2[join2]
    J2 -->|Send| CH[check: Compliance]
    CH --> J3[join3]
    J3 --> ME[memo: Manager + Critic]
    ME --> E([END])
    PL -.stop/pause.-> ST[stopped]
```

**Patterns used:** supervisor/router (front-door `plan`), parallel fan-out (`Send` + reducers), plan-and-execute (Board waves), critic/reflection with one bounded revision, ReAct-style tool use in the router (`model.bind_tools(...)`), human handoff to the Reviewer role (`handoff_service.py`). **CrewAI** offers hierarchical (manager delegates), role-based crews and multi-crew flows; it was not chosen because FinDoc needs explicit, checkpointed state (Postgres checkpointer), owner-scoped authorization at every tool call and deterministic edges for audit — LangGraph exposes these directly.

**Handover:** agent-to-agent through typed graph state (`findings` reducer); Ask → Board handoff for investment decisions; human handoff to the Reviewer with query, route, evidence, SQL, checks and trace id preserved.

## 32a. v1.1 answers to the mentor review of 20 Nov (M-01 … M-11)

| # | Mentor point | What v1.1 does (from code) | Evidence |
|---|---|---|---|
| M-01 | Memory survives logout → login → reopen → follow-ups | LangGraph checkpointer on Postgres per conversation + 6-turn buffer + rolling summary; short "yes" executes the pending offer (§19a) | `test_v11_chat_checkpoint.py`; live UI E2E `scripts/e2e/memory_logout_live.mjs` (SIP and Tata chains PASS, 21 Nov) |
| M-02 | SLOs visible in Langfuse | 19 score configs carrying targets; v1.1 experiments; per-request guardrail scores; dashboard click steps | [EVALUATION_AND_LANGFUSE.md §0](07_Evaluation_and_Langfuse.md) |
| M-03 | SLOs defined in the dataset/config, targets changeable | `evaluation/slo_config.yaml`; Admin re-scores on read; what-if preview; Langfuse score-config descriptions and dataset metadata carry the targets | `test_v11_slo_config.py` (0.80 → 0.90 flips status) |
| M-04 | Negative / edge / false cases; correct and incorrect values | 29-case negative/edge set with `case_type`; Golden-50 tagged; evaluator self-test 11/11 | [06_SLO_Report](06_SLO_Report.md) v1.1 section |
| M-05 | Input and output guardrails | Input: prompt-injection / security check, PII filter (memory and output), out-of-scope gate, rate limits, upload type/magic-byte/size/page checks, duplicate-upload check. Output: number grounding, citation check, unsupported-sentence removal, PII redaction, company-boundary check (new), disclaimer, human review. Each decision is recorded in the answer audit (`guardrails`) and in Langfuse as a GUARDRAIL observation + score | `app/services/run_steps.py`, `test_v11_run_steps.py`; demo row F in DEMO.md |
| M-06 | RAG on images | Live 21 Nov: PNG chart (values read from the image: Q3 ₹1,510 cr, total ₹5,597 cr) and an image-only scanned PDF (₹368 cr, 7 plants, Rahul Menon) — 6/6 | QA_STATUS v1.1 checkpoint |
| M-07 | Logging, tracing, monitoring; how test cases come in | One trace per request with nested `step:*` and `guardrail:*` observations, session = conversation, hashed user; Admin SLO / usage / Checkpoints; bad answer → dataset item → regression test | EVALUATION_AND_LANGFUSE.md §0 |
| M-08 | Evaluation matrix, justified, changeable | Generated matrix (metric → definition → method → dataset → target → why → current → Langfuse) | EVALUATION_AND_LANGFUSE.md §0 |
| M-09 | Multi-step reasoning | "How I worked this out" under answers lists the real steps (memory, plan, reports, pages read, specialists, calculations, critic, checks) built from the audit only; the same steps are Langfuse observations; Board runs show waves (gather → analyse → check → memo) | `run_steps.steps`, `HowWorked` in `ChatComponents.jsx` |
| M-10 | Admin checkpoints | Admin → Checkpoints: table installed?, writes/failures, buffer settings, per-user pseudonymous counts/bytes/last time (aggregate SQL function), SLO run history — never chat content | `/api/admin/checkpoints`, `v11_chat_checkpoints.sql` |
| M-11 | Repo | Same GitHub repo (owner's choice), branch `feat/v1-layouts-slo`, live branch `release/11` | QA_STATUS |

## 33. Full API endpoint list (generated from the FastAPI OpenAPI schema)

132 operations. Interactive docs: `/docs` on the API.

<details><summary>Show all endpoints</summary>

| Tag | Method | Path |
|---|---|---|
| Admin | GET | `/api/admin/provider-connectivity` |
| Admin | GET | `/api/admin/provider-health` |
| Admin | GET | `/api/admin/slo` |
| Admin | GET | `/api/admin/slo.pdf` |
| Core | GET | `/` |
| Core | GET | `/api/admin/cache` |
| Core | GET | `/api/admin/summary` |
| Core | GET | `/api/compare` |
| Core | GET | `/api/conversations` |
| Core | POST | `/api/conversations` |
| Core | DELETE | `/api/conversations/{conversation_id}` |
| Core | GET | `/api/conversations/{conversation_id}` |
| Core | PATCH | `/api/conversations/{conversation_id}` |
| Core | GET | `/api/conversations/{conversation_id}/report.pdf` |
| Core | GET | `/api/course-coverage` |
| Core | GET | `/api/dashboard` |
| Core | GET | `/api/documents` |
| Core | POST | `/api/documents/from-url` |
| Core | GET | `/api/documents/ingestion/{job_id}` |
| Core | POST | `/api/documents/ingestion/{job_id}/cancel` |
| Core | POST | `/api/documents/ingestion/{job_id}/retry` |
| Core | POST | `/api/documents/upload` |
| Core | DELETE | `/api/documents/{document_id}` |
| Core | GET | `/api/documents/{document_id}/charts` |
| Core | POST | `/api/documents/{document_id}/charts` |
| Core | DELETE | `/api/documents/{document_id}/charts/{chart_id}` |
| Core | GET | `/api/documents/{document_id}/file` |
| Core | GET | `/api/documents/{document_id}/key-numbers` |
| Core | GET | `/api/documents/{document_id}/metrics` |
| Core | GET | `/api/documents/{document_id}/quality` |
| Core | GET | `/api/documents/{document_id}/tables` |
| Core | GET | `/api/evaluation/summary` |
| Core | POST | `/api/handoff` |
| Core | GET | `/api/handoffs` |
| Core | PATCH | `/api/handoffs/{reference_id}` |
| Core | GET | `/api/health` |
| Core | PUT | `/api/key-numbers/choices` |
| Core | GET | `/api/market/fx-dashboard` |
| Core | GET | `/api/market/ticker` |
| Core | GET | `/api/mcp/huggingface/tools` |
| Core | GET | `/api/mcp/status` |
| Core | GET | `/api/me` |
| Core | GET | `/api/operations` |
| Core | POST | `/api/query` |
| Core | POST | `/api/query/stream` |
| Core | GET | `/api/queue` |
| Core | POST | `/api/research/ask-table` |
| Core | POST | `/api/research/brief` |
| Core | GET | `/api/research/change-detection` |
| Core | GET | `/api/research/consistency` |
| Core | GET | `/api/research/contradictions` |
| Core | POST | `/api/research/financial-intelligence` |
| Core | GET | `/api/research/multi-compare` |
| Core | GET | `/api/research/skills` |
| Core | GET | `/api/research/skills/{skill_id}/schema` |
| Core | GET | `/api/research/{document_id}/auditor` |
| Core | GET | `/api/research/{document_id}/brief-export` |
| Core | GET | `/api/research/{document_id}/debt-liquidity` |
| Core | GET | `/api/research/{document_id}/earnings-quality` |
| Core | GET | `/api/research/{document_id}/evidence-graph` |
| Core | GET | `/api/research/{document_id}/geography` |
| Core | GET | `/api/research/{document_id}/guidance` |
| Core | GET | `/api/research/{document_id}/questions` |
| Core | GET | `/api/research/{document_id}/ratios-cashflow` |
| Core | GET | `/api/research/{document_id}/red-flags` |
| Core | GET | `/api/research/{document_id}/statements` |
| Core | GET | `/api/research/{document_id}/trends` |
| Core | GET | `/api/research/{document_id}/working-capital` |
| Core | GET | `/api/research/{document_id}/workspace` |
| Core | GET | `/api/storage/reports` |
| Core | GET | `/api/storage/reports/{report_id}/file` |
| Core | POST | `/api/voice/scribe-token` |
| Core | POST | `/api/voice/session` |
| Core | POST | `/api/voice/speak` |
| Core | GET | `/api/voice/status` |
| Core | GET | `/api/watchlist` |
| Core | POST | `/api/watchlist` |
| Core | DELETE | `/api/watchlist/{document_id}` |
| Fin workspace actions | POST | `/api/fin/actions` |
| Fin workspace actions | GET | `/api/fin/artifacts` |
| Governed financial analytics | POST | `/api/analytics/portfolio-risk` |
| Governed financial analytics | POST | `/api/analytics/statements` |
| Governed financial analytics | POST | `/api/analytics/valuation` |
| History | GET | `/api/v1/history/{source}` |
| History | DELETE | `/api/v1/history/{source}/{ref}` |
| History | PATCH | `/api/v1/history/{source}/{ref}` |
| History | GET | `/api/v1/history/{source}/{ref}/pdf` |
| Investment Board | GET | `/api/board/capabilities` |
| Investment Board | POST | `/api/board/discover` |
| Investment Board | POST | `/api/board/evidence-check` |
| Investment Board | POST | `/api/board/fundamentals-preview` |
| Investment Board | POST | `/api/board/intent` |
| Investment Board | POST | `/api/board/market-preview` |
| Investment Board | GET | `/api/board/provider-status` |
| Investment Board | GET | `/api/board/public-reports` |
| Investment Board | DELETE | `/api/board/runs` |
| Investment Board | GET | `/api/board/runs` |
| Investment Board | POST | `/api/board/runs` |
| Investment Board | DELETE | `/api/board/runs/{run_id}` |
| Investment Board | GET | `/api/board/runs/{run_id}` |
| Investment Board | GET | `/api/board/runs/{run_id}/events` |
| Investment Board | GET | `/api/board/runs/{run_id}/memo.pdf` |
| Investment Board | POST | `/api/board/runs/{run_id}/{action}` |
| Investment Board | GET | `/api/board/universe` |
| Investment Board | GET | `/api/board/us-fundamentals/{ticker}` |
| Market data | GET | `/api/market/history` |
| Market data | GET | `/api/market/overview` |
| Operations | GET | `/api/ops/prompt-catalog` |
| Pages | POST | `/api/compare/companies` |
| Pages | DELETE | `/api/history/item/{uid}` |
| Pages | GET | `/api/history/item/{uid}` |
| Pages | PATCH | `/api/history/item/{uid}` |
| Pages | DELETE | `/api/history/portfolio` |
| Pages | GET | `/api/history/{page}` |
| Pages | GET | `/api/markets/today` |
| Pages | GET | `/api/pages/jobs/{job_id}` |
| Pages | POST | `/api/pages/jobs/{job_id}/stop` |
| Pages | POST | `/api/portfolio/checkup` |
| Pages | POST | `/api/portfolio/checkup/parse` |
| Pages | GET | `/api/portfolio/checkup/sample` |
| Pages | POST | `/api/portfolio/checkup/save` |
| Pages | GET | `/api/portfolio/checkup/template.csv` |
| Policy and portfolio evidence | POST | `/api/capstone/initialize` |
| Policy and portfolio evidence | POST | `/api/capstone/query` |
| Policy and portfolio evidence | GET | `/api/capstone/status` |
| Portfolio review | GET | `/api/portfolio-review` |
| Portfolio review | POST | `/api/portfolio-review/samples` |
| Portfolio review | POST | `/api/portfolio-review/upload` |
| Portfolio review | GET | `/api/portfolio-review/{portfolio_id}` |
| Private memory | DELETE | `/api/me/memory` |
| Private memory | GET | `/api/me/memory` |
| Private memory | DELETE | `/api/me/memory/{memory_id}` |

</details>
