# 10 Code Map

Drafted read-only by Codex from eadbe70, then every function line number was re-checked by script against feat/v1-layouts-slo after the 27 Nov demo fixes (rows that are not a function, such as a call site or a dispatch line, were checked by hand). Deployment settings and test results come from repository records; no live cloud setting was inspected. All line numbers were re-verified on 29 Nov 2026 against the submitted code (`release/11` at `2c39851`).

## 1. Request entry

FastAPI exposes ordinary and streaming chat endpoints. Both use the same orchestrator after authentication and document-access checks.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/main.py` | `lifespan` | 73 | Runs application startup and shutdown work. |
| `backend/app/main.py` | `app` | 102 | Creates the FastAPI application. |
| `backend/app/api/routes.py` | `_assert_document_access` | 53 | Checks access to supplied document IDs. |
| `backend/app/api/routes.py` | `query` | 248 | Handles `POST /api/query` and returns a structured response. |
| `backend/app/api/routes.py` | `query_stream` | 307 | Handles `POST /api/query/stream` and streams events around the same analysis call. |
| `backend/app/services/auth_service.py` | `_jwks`, `_decode` | 66, 79 | Obtains Auth0 signing keys and validates the JWT. |
| `backend/app/services/auth_service.py` | `get_current_user`, `_authenticate` | 134, 139 | Resolves the authenticated identity used by protected routes. |

## 2. Chat router and lane selection

The orchestrator considers the question, recent context, and permitted source scope. It can answer directly, run document or public-data tools, use the fallback router, or hand an investment decision to the Board.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/services/orchestrator_service.py` | `FinDocOrchestrator.analyze` | 1020 | Coordinates chat, evidence gathering, response checks, and persistence. |
| `backend/app/chat/router.py` | `decide_from_calls`, `decide` | 164, 234 | Interprets typed tool calls and returns a routing decision. |
| `backend/app/chat/graph.py` | `front_door`, `research` | 225, 234 | Runs front-door routing or specialist research. |
| `backend/app/services/router_service.py` | `QueryRouter.route` | 53 | Supplies fallback routing for the orchestration path. |
| `backend/app/services/orchestrator_service.py` | `_scoped_rag_bundle`, `_multi_sql_bundle` | 524, 453 | Builds scoped narrative or structured evidence for document answers. |
| `backend/app/chat/exact_table_lane.py` | `build` | 23 | Answers supported exact-table requests from owned document rows. |
| `backend/app/chat/quotes.py` | `stock_quote`, `index_level` | 53, 95 | Handles simple stock quote and index-level requests. |
| `backend/app/services/news_research.py` | `public_news_report` | 7 | Builds a public news report from a recognized intent. |
| `backend/app/chat/board_intent.py` | `classify` | 37 | Classifies investment-decision wording for Board routing. |
| `backend/app/chat/small_talk.py` | `kind`, `reply` | 14, 27 | Recognises small talk; its fixed reply is now only the no-model fallback for the Conversation agent. |
| `backend/app/chat/turn_intent.py` | `invest_decision`, `forecast_question` | 43, 34 | Deterministic lanes (27 Nov): "Should I invest in / buy X?" always goes to the Investment Board; "Will gold go up or down?" gets a trend-and-drivers answer with no prediction. |

## 3. RAG pipeline

Ingestion turns source pages and tables into chunks with provenance. Retrieval combines keyword and vector rankings, then supplies the selected evidence to synthesis with citation labels.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/api/routes.py` | `upload_document` | 451 | Accepts an authenticated upload. |
| `backend/app/services/ingestion_service.py` | `_extract_pdf`, `build_chunks` | 436, 571 | Extracts PDF pages and constructs chunks. |
| `backend/app/services/ingestion_service.py` | `_page_leaf_chunks`, `_split_table_preserving_headers` | 277, 161 | Builds page-level leaf chunks and retains headers when splitting tables. |
| `backend/app/services/ingestion_service.py` | `persist_chunks`, `index_chunks_vector` | 800, 909 | Persists SQL chunk records and indexes embeddings through `PGVectorStore`. |
| `backend/app/services/retrieval/fusion.py` | `FusionRetriever._bm25`, `FusionRetriever._vector` | 302, 332 | Retrieves lexical and vector candidates. |
| `backend/app/services/retrieval/fusion.py` | `_authorized_vector_query`, `FusionRetriever.retrieve` | 182, 528 | Constrains vector retrieval to authorized chunk IDs and combines rankings with reciprocal rank fusion. |
| `backend/app/services/retrieval/fusion.py` | `FusionRetriever._llm_rerank` | 402 | Optionally reranks a bounded candidate pool, retaining hybrid order if the rerank times out. |
| `backend/app/services/rag_service.py` | `RAGService.evidence`, `RAGService.answer` | 59, 89 | Builds filename, page, document, and chunk citations and synthesizes an answer or returns an evidence-based fallback. |

## 4. Governed finance calculations

Python calculates supported figures from typed inputs and resolved source records. The calculation layer also checks which measures can be compared and applies portfolio constraints.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/finance/resolver.py` | `identity`, `resolve_metric_series` | 84, 116 | Identifies measurements and selects compatible source observations. |
| `backend/app/finance/resolver.py` | `growth_pct`, `build_comparison`, `resolve_ratio` | 77, 192, 218 | Calculates growth, builds comparable series, and resolves ratio inputs. |
| `backend/app/finance/calculators.py` | `run`, `sip`, `xirr` | 254, 58, 130 | Dispatches personal-finance calculations and implements SIP and XIRR arithmetic. |
| `backend/app/finance/valuation.py` | `discounted_cash_flow` | 68 | Computes DCF from explicit valuation inputs. |
| `backend/app/finance/portfolio.py` | `optimize` | 20 | Computes a constrained illustrative allocation. |
| `backend/app/finance/policy.py` | `classify_risk`, `concentration_checks` | 33, 46 | Applies deterministic risk-tier and concentration rules. |

## 5. Read-only SQL lane

Structured lookup favors deterministic queries. Generated SQL is parsed before execution and must use approved tables and functions.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/services/sql_service.py` | `FinancialSQLService.deterministic`, `FinancialSQLService.query` | 190, 406 | Handles known structured lookups and selects the SQL execution path. |
| `backend/app/services/sql_service.py` | `FinancialSQLService.nl_sql`, `FinancialSQLService._run` | 383, 181 | Processes generated SQL and executes through the service. |
| `backend/app/services/sql_validation.py` | `validate_select_sql` | 26 | Parses the PostgreSQL AST, rejects multiple statements and write/DDL nodes, and checks table and function allowlists. |
| `backend/app/chat/exact_table_lane.py` | `build` | 23 | Serves eligible document-table requests through a separate exact-row path. |

## 6. Investment Board LangGraph

The legacy Board persists an owner-bound 12-node workflow with verification, correction, and review. Board v2 has its own wave-based graph and compiles without the legacy checkpoint saver.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/investment/graph.py` | `build_graph` | 14 | Builds the legacy graph, sets conditional edges and the deadline, and compiles with a checkpoint saver. |
| `backend/app/investment/nodes.py` | `create_nodes` | 9 | Binds the request, tools, and state handlers. |
| `backend/app/investment/nodes.py` | `create_nodes` return mapping | 73 | Registers `intake`, `manager_plan`, `dispatch`, `fundamental`, `market`, `risk`, `portfolio`, `verify`, `manager_synthesis`, `critic`, `finalize`, and `human_review`. |
| `backend/app/investment/state.py` | `BoardState` | 8 | Defines the legacy graph’s typed state. |
| `backend/app/investment/checkpointer.py` | `OwnedCheckpointSaver.get_tuple`, `OwnedCheckpointSaver.put`, `OwnedCheckpointSaver.put_writes` | 32, 52, 64 | Reads and writes checkpoints and pending writes under the Board’s ownership and execution context. |
| `backend/app/investment/models.py` | `BoardCheckpoint` | 43 | Maps stored legacy Board checkpoints. |
| `backend/app/investment/worker.py` | `claim`, `main` | 26, 42 | Claims and processes work from the durable SQL queue. |
| `backend/app/investment/v2/engine.py` | `V2State`, `build` | 29, 47 | Defines and wires planning, parallel gathering and analysis, checks, and memo composition. |
| `backend/app/finance/portfolio.py` | `POLICIES`, `optimize` | 12, 20 | Sets issuer caps of 35%, 45%, and 60% and cash targets of 40%, 20%, and 10% for conservative, balanced, and aggressive profiles respectively. |
| `backend/app/investment/v2/checks.py` | `policy_compliance` | 16 | Checks issuer caps and flags cash, sector, diversification, and advice-language issues. |

## 7. Conversation memory

Saved messages provide recent conversation context. A separate optional chat checkpoint stores compact conversation state, and owner-scoped user memory carries eligible facts between conversations.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/services/conversation_service.py` | `ConversationService.add_message`, `ConversationService.messages` | 27, 115 | Persists messages and loads a conversation for its owner. |
| `backend/app/db/models.py` | `ChatCheckpoint`, `UserMemory` | 25, 12 | Maps the separate chat-checkpoint and user-memory records. |
| `backend/app/chat/checkpoint.py` | `record_turn`, `load`, `rebuild` | 253, 277, 299 | Saves turn state, retrieves it when available, and reconstructs it from messages as a fallback. |
| `backend/app/chat/checkpoint.py` | `accepted_offer` | 80 | Interprets a short acceptance in the context of a previous offer. |
| `backend/app/chat/memory.py` | `resolve`, `clarify_choices` | 180, 214 | Resolves inherited subjects and periods or surfaces ambiguity. |
| `backend/app/chat/conversation_context.py` | `resolve` | 20 | Supplies conversational follow-up context. |
| `backend/app/services/user_memory.py` | `capture`, `profile_context`, `delete_memory` | 114, 145, 54 | Stores eligible facts, supplies relevant preferences, and supports forgetting. |

## 8. Guardrails

FinDoc checks question scope, blocks or sanitizes recognized unsafe input, and checks generated claims and citations. Evidence gaps can produce a qualified answer or a review record.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/services/guardrails/financial.py` | `FinancialGuardrails.check_security`, `FinancialGuardrails.check_input` | 248, 274 | Applies prompt-injection, security, and scope rules. |
| `backend/app/services/orchestrator_service.py` | `_resolve_document_scope`, `_source_scope_limitation` | 302, 921 | Resolves permitted source documents and identifies scope conflicts. |
| `backend/app/services/answer_draft.py` | `redact_pii` | 30 | Applies deterministic PII redaction to answer text. |
| `backend/app/chat/faithfulness.py` | `enforce` | 192 | Applies evidence support and attribution checks. |
| `backend/app/chat/critic.py` | `review` | 174 | Reviews numeric grounding and citation issues in the research graph. |
| `backend/app/services/guardrails/financial.py` | `FinancialGuardrails.citation_check`, `FinancialGuardrails.investment_advice_note` | 422, 438 | Checks cited IDs and supplies qualified investment wording. |
| `backend/app/services/handoff_service.py` | `create` | 175 | Persists a review handoff with trace ID, reason, and context. |

## 9. Market data and news providers

Canonical adapters under `backend/app/data` retrieve market series, filings, and public news. News discovery and original-publisher verification are separate steps.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/data/market_data.py` | `weekly_history`, `company_fundamentals` | 203, 240 | Provides common interfaces to market history and fundamentals. |
| `backend/app/data/twelve_data.py` | `weekly_history` | 98 | Fetches weekly price history through Twelve Data. |
| `backend/app/data/nse_filings.py` | `company_filing` | 303 | Obtains a supported Indian issuer filing observation. |
| `backend/app/data/sec_edgar.py` | `company_statements` | 101 | Retrieves SEC company statements. |
| `backend/app/data/simfin_data.py` | `company_statements` | 81 | Retrieves supported statement data through the optional SimFin adapter. |
| `backend/app/data/research_providers.py` | `discover`, `research_search` | 86, 145 | Runs discovery using the supported provider modes. |
| `backend/app/data/web_research.py` | `original_page`, `search_company` | 99, 158 | Checks original publisher pages and returns verified company research observations. |

## 10. Langfuse, prompts, experiments, and SLOs

Langfuse records traces and experiment scores, and can serve managed prompts. Versioned local prompts provide a fallback, while the SLO file defines the targets used to evaluate recorded results.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/services/langfuse_service.py` | `start_trace`, `score_trace` | 190, 205 | Creates trace handles and attaches scores. |
| `backend/app/services/langfuse_service.py` | `get_prompt_details`, `sync_dataset` | 109, 229 | Resolves managed prompts with fallback and synchronizes evaluation datasets. |
| `backend/app/services/prompt_contracts.py` | `describe`, `resolve` | 23, 37 | Records prompt version and hash metadata and resolves the managed or local prompt. |
| `backend/app/services/prompts.py` | `router_prompt`, `answer_prompt`, `rewrite_prompt`, `validator_prompt` | 47, 51, 55, 59 | Supplies runtime prompt templates. |
| `scripts/evaluation/langfuse_experiments_v4.py` | `publish` | 60 | Publishes experiment results through the SDK experiment runner. |
| `scripts/evaluation/langfuse_slo_sync.py` | `score_config_plan`, `slo_metadata` | 50, 79 | Maps configured SLOs to Langfuse score configurations and metadata. |
| `evaluation/slo_config.yaml` | `version`, `slos` | 12, 17 | Defines versioned targets, measurement methods, datasets, and thresholds. |

## 11. Database and security

The authenticated subject follows each PostgreSQL transaction so database policies can enforce ownership. Production startup verifies the runtime role and policy configuration before serving normal application work.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/db/models.py` | `Conversation`, `Message`, `DocumentRecord`, `DocumentChunk`, `DocumentMetric` | 43, 55, 67, 84, 127 | Maps persisted chat, source, and extracted financial data. |
| `backend/app/db/models.py` | `QueryAudit`, `HumanHandoff` | 99, 115 | Maps audit and review records. |
| `backend/app/db/scope.py` | `transaction_scope`, `DatabaseScopeMiddleware` | 44, 54 | Carries request identity into transaction-local database scope. |
| `backend/app/db/row_security.py` | `policy_statements`, `migrate` | 8, 62 | Generates and applies PostgreSQL ownership policies. |
| `backend/app/db/init_db.py` | `prepare_schema`, `create_app_tables` | 41, 75 | Applies environment-specific startup schema handling and initializes local tables. |
| `backend/app/db/production_guard.py` | `report`, `require_production_role` | 5, 48 | Checks production role privileges, ownership, and RLS configuration. |

## 12. Frontend

The React shell mounts the workspace views and wires protected API access. Chat submission sends the question and context to the streaming endpoint and consumes the returned events.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `frontend/src/app/WorkspaceApp.jsx` | `App`, `send` binding | 68, 480 | Hosts workspace state and wires the chat submission handler. |
| `frontend/src/app/useApiAuth.js` | `useApiAuth` | 5 | Installs authenticated API access. |
| `frontend/src/features/chat/createChatSubmission.js` | `createChatSubmission`, `streamQuery` call | 11, 127 | Builds and submits the chat payload and handles streamed updates. |
| `frontend/src/services/api.js` | `streamQuery` | 90 | Sends the request to `/api/query/stream` and consumes events. |
| `frontend/src/features/chat/ConversationHistory.jsx` | `ConversationHistory` | 9 | Displays saved conversations and supports reopening them. |
| `frontend/src/features/v1/ReportsPage.jsx` | `ReportsPage` | 296 | Renders the reports workspace. |
| `frontend/src/features/research/ResearchWorkspace.jsx` | `ResearchWorkspace` | 25 | Renders research modules and scoped document actions. |
| `frontend/src/features/investment/InvestmentBoardWorkspace.jsx` | `InvestmentBoardWorkspace` | 26 | Renders the Board workflow and results. |

## 13. Deployment

The repository documents Render for the backend, Vercel for the frontend, and Neon for PostgreSQL with pgvector. Render service settings are documented as dashboard configuration.

| Exact file path | Key function/class or config | Line | What it does |
|---|---|---:|---|
| `backend/Dockerfile` | `HEALTHCHECK`, `CMD` | 28, 36 | Checks `/api/live` and starts Uvicorn on the configured port. |
| `docs/09_Deployment_and_Operations.md` | Render, Neon, Vercel sections | 61, 98, 148 | Records service setup, database role cutover, and frontend deployment settings. |
| `frontend/vercel.json` | `rewrites` | 6 | Configures frontend request rewrites. |
| `docs/sql/neon_setup.sql` | `CREATE EXTENSION IF NOT EXISTS vector` | 10 | Enables pgvector in the Neon setup script. |
| `docs/sql/v11_chat_checkpoints.sql` | `CREATE TABLE IF NOT EXISTS findoc_chat_checkpoints` | 16 | Adds chat checkpoint storage, with its owner policies defined in the same script. |

Render Blueprint (`render.yaml` or `render.yml`) — Not used.

## 14. Tests and QA gates

`findoc.ps1 QA` invokes ten offline checks. The repository also contains focused backend and frontend tests and separate evaluation runners for recorded or live campaigns.

| Exact file path | Key function/class or entry | Line | What it does |
|---|---|---:|---|
| `findoc.ps1` | `'QA'` dispatch | 250 | Invokes the repository QA runner. |
| `scripts/oneclick_qa.py` | `required_checks`, `run` | 46, 129 | Enumerates the mandatory checks and executes the gate. |
| `scripts/tests/v65_sqlite_smoke.py` | `check` | 27 | Runs assertions in the SQLite smoke script. |

Test locations include `backend/tests/unit/`, `backend/tests/`, `scripts/tests/`, `scripts/evaluation/`, and colocated frontend `.test.mjs` suites such as `frontend/src/fin/actionPlanner.test.mjs`.

## 15. All agents

FinDoc has 13 agents: the shared registry names the 12 analysis agents used by the Investment Board and chat, and the Conversation agent (agent 13, added 27 Nov) handles greetings, small talk and off-topic declines in chat. The table identifies their executable entry points, including wrappers where the registry names the underlying implementation module.

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/investment/v2/plan.py` | `build` | 37 | `manager` plans the work. |
| `backend/app/investment/v2/memo.py` | `write` | 256 | `manager` writes the memo. The same function returns the `critic` review alongside the memo. |
| `backend/app/investment/v2/agents.py` | `market` | 168 | `market` gathers market and technical observations. |
| `backend/app/investment/v2/agents.py` | `fundamental` | 210 | `fundamental` gathers filing and company metric evidence. |
| `backend/app/investment/v2/agents.py` | `research` | 246 | `research` builds issuer news findings. |
| `backend/app/investment/v2/agents.py` | `macro` | 267 | `macro` supplies the macro and fixed-income backdrop. |
| `backend/app/investment/v2/agents.py` | `mutual_fund` | 275 | `mutual_fund` supplies scheme NAV and return observations. |
| `backend/app/investment/v2/agents.py` | `document_quality` | 300 | `document_quality` assesses report evidence and coverage. |
| `backend/app/investment/v2/agents.py` | `risk` | 364 | `risk` summarizes historical risk and stress observations. |
| `backend/app/investment/v2/agents.py` | `portfolio` | 443 | `portfolio` builds an illustrative allocation. |
| `backend/app/investment/v2/agents.py` | `planning` | 462 | `planning` computes scenario ranges and planning illustrations. |
| `backend/app/investment/v2/agents.py` | `compliance` | 505 | `compliance` checks the proposed mix and applicable policy rules. |
| `backend/app/chat/graph.py` | `SPECIALISTS`, `_specialist` | 64, 113 | Implements the chat nodes `market_agent`, `fund_agent`, `company_agent`, `news_agent`, `document_agent`, `calculator_agent`, and `portfolio_agent`. |
| `backend/app/chat/conversation_agent.py` | `handles`, `reply` | 50, 86 | Agent 13, Conversation agent: model-written greetings, small talk and off-topic declines from the versioned prompt `findoc-conversation-agent` (local fallback); the fixed small-talk reply is used only when the model is unavailable. |
| `backend/app/agents/registry.py` | `AGENTS`, `catalog` | 23, 60 | Lists the shared logical agents and exposes their catalog. |

The chat research graph’s separate `critic` node is `_critic` in `backend/app/chat/graph.py:135`. The complete legacy Board node mapping is in `backend/app/investment/nodes.py:73`.

## 16. Demo fixes of 27 November 2026 (v1.2)

Each fix has its own commit and an offline regression test (no model or provider calls).

| Exact file path | Key function/class | Line | What it does |
|---|---|---:|---|
| `backend/app/chat/turn_intent.py` | `invest_decision` | 43 | B-37/B-38: a personal "should I invest / buy" decision always goes to the Investment Board (savings plans, calculations and firm decisions stay off the Board). |
| `backend/app/chat/turn_intent.py` | `resolve_reference`, `last_subject` | 104, 78 | B-32: "it / its / that" takes the subject of this conversation's previous exchange ("So shall I invest in it?" → "...in gold?"). |
| `backend/app/chat/turn_intent.py` | `vague_followup` | 52 | B-34: "What do I do now?" continues from the last answer, or asks one short question in a new chat; never straight to the Board. |
| `backend/app/chat/turn_intent.py` | `forecast_question` | 34 | B-39: forecast questions about gold or silver get the one-year trend, the usual drivers and a clear "no prediction". |
| `backend/app/services/orchestrator_service.py` | Conversation agent entry | 1039 | B-43: greetings and casual messages go to the Conversation agent before any routing. |
| `backend/app/services/orchestrator_service.py` | reference resolution | 1153 | B-32: rewrites the pronoun before the guardrail and router see the question. |
| `backend/app/services/orchestrator_service.py` | forecast lane, vague follow-up | 1206, 1202 | B-39 and B-34 lanes, before the scope guard. |
| `backend/app/services/orchestrator_service.py` | off-topic decline | 1268 | B-43: the guardrail still blocks off-topic questions; the Conversation agent only words the decline. |
| `backend/app/services/orchestrator_service.py` | Board lane | 1338 | B-37/B-38: the deterministic Investment Board hand-off, ahead of every planner or shortcut lane. |
| `backend/app/investment/commodity.py` | `commodity_subject`, `commodity_view` | 17, 50 | B-31/B-36: gold/silver as an asset class: public one-year price history, an allocation view bounded by the profile caps, drivers, no prediction. |
| `backend/app/investment/agents.py` | `classify` | 135 | B-31/B-36: a gold/silver question returns the commodity view; it never becomes a stock plan, an earlier selection or the open report. |
| `backend/app/investment/routes.py` | selected-report note | 137 | B-38: with a report selected, the commodity view says the subject is not in the report. |
| `backend/app/investment/v2/agents.py` | `enforce_caps` | 410 | B-36 hard check: a Board mix that breaks the profile's single-holding cap (45% balanced) is rejected and re-planned (cut to the cap, the rest in cash). |
| `backend/app/services/guardrails/financial.py` | commodity scope signal | 199 | Gold/silver questions (including news) are in scope without a classifier call. |
| `backend/app/services/chat_agent.py` | `_web_keys` | 590 | B-41: the same news article (canonical URL or headline) is listed once. |
| `frontend/src/features/chat/createChatSubmission.js` | `boardQuery` | 49 | The Board classifies the chat's resolved objective, not the raw "it" question. |
| `frontend/src/voice/voiceLanguage.mjs` | `SCRIBE_LANGUAGE_CODE` | 5 | B-48: voice input is always transcribed as English (`en`; no language auto-detect). |
| `frontend/src/app/login-d.css`, `frontend/src/app/styles/design-v2.css` | `.ld-signin svg`, `.profile-menu` | n/a | B-47: sign-in icon on one line with its label. B-46: account menu inside the viewport. |

## How one question flows

Example question about the reasons a selected report gives for a margin change.

1. The shell wires the active workspace’s chat handler. `frontend/src/app/WorkspaceApp.jsx:App`
2. Submission packages the question, conversation, and document context. `frontend/src/features/chat/createChatSubmission.js:createChatSubmission`
3. The client opens the authenticated stream. `frontend/src/services/api.js:streamQuery`
4. FastAPI validates the identity and checks the requested document access. `backend/app/services/auth_service.py:get_current_user` → `backend/app/api/routes.py:query_stream`
5. The orchestrator restores recent context, applies guardrails, and resolves the source scope. `backend/app/services/orchestrator_service.py:FinDocOrchestrator.analyze`
6. The report path retrieves narrative evidence and may add relevant structured figures for a combined question. `backend/app/services/orchestrator_service.py:_scoped_rag_bundle` → `backend/app/services/retrieval/fusion.py:FusionRetriever.retrieve`
7. Sources receive citation IDs tied to the underlying chunks. The orchestrator composes and checks the response. `backend/app/services/rag_service.py:RAGService.evidence` → `backend/app/services/orchestrator_service.py:FinDocOrchestrator.analyze`
8. The turn is persisted and the client receives the answer and source data. `backend/app/services/conversation_service.py:ConversationService.add_message` → `backend/app/api/routes.py:query_stream` → `frontend/src/services/api.js:streamQuery`
