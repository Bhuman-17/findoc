> **Documentation edition:** Full checkpoint content is retained. Current verified QA takes precedence over historical counts or pending items.

## Current implementation snapshot — 20 November 2026

Production uses OpenAI direct with GPT-5.4-mini (since v1.4.2; GPT-5-mini until OpenAI shut it down on 11 Dec 2026, ADR-23) and the same1536-d embedding family. The registry has 12 logical agents and 21 governed skills (chat adds the Conversation agent, 13 agents in all); the retained legacy Board graph has12 persistent nodes. The API/runtime model clients are synchronous in worker threads or scoped asynchronous clients owned/closed by their call loop. First protected React reads wait for layout-phase token-provider installation.

Live A4 evidence verifies three identities, old-history retention, Admin/cross-owner denial, repaired SIP follow-up, existing-file page citation, qualified limited Board memo,20 layout checks and18 mobile checks. Source1947/0 and QA10/10 are separate from paid campaign results. Prior production RLS baseline28 tables; owner setup adds memory as table29. Source configuration has no HNSW/IVFFlat DDL. Read the Mentor Q&A for precise library/index/LCEL distinctions. Earlier dated checkpoints below are historical, not the current scope.


# LangGraph guide

Current inventory: six callable financial skills, six existing roles and twelve persistent nodes. See PLATFORM_STATUS.md for the latest verified runtime scope. Global/topic news in Ask FinDoc and the shared news panel uses the existing public research service without starting a graph. Existing Board issuer-news tools, state identities and checkpoint schema remain unchanged.

25 October addition: `app/skills/registry.py` wraps existing governed weekly technical analysis beneath the Market history tool and the shared research facade. This introduces a tool adapter and read-model metadata, not an LLM agent or graph node. Skill/version/role/tool metadata appears in existing observability spans. Saved observations/checkpoints keep their identities, and the registry does not execute third-party skill scripts. Current verification and limitations, [setup](15_Integration_Setup.md).

A portfolio is a collection of investments. The Board is a hierarchical team with sequential, dependency-aware specialist dispatch and bounded correction cycles. It does not execute trades.

| Module | Role |
| --- | --- |
| `investment/graph.py` | Compiles the state machine and conditional edges |
| `state.py`, `schemas.py` | Shared checkpoint state and validated input/output contracts |
| `manager.py` | Plans specialist tasks, dependencies and final synthesis |
| `agents.py`, `prompts.py` | Role-specific model decisions and bounded model calls |
| `nodes.py` | Runs the 12 persisted graph nodes |
| `tools.py` | Authorized financial, document, market and optimization calls |
| `verify.py`, `critic.py` | Checks evidence and requests targeted corrections |
| `checkpointer.py`, `service.py`, `worker.py` | Durable owned checkpoints, execution coordination, pause/resume and worker recovery |
| `evidence.py`, `report_sources.py`, `request_binding.py` | Source identity, upload fallback and conversational request binding |
| `summary.py`, `observability.py`, `policy.py` | Simple final explanation, traces and bounded execution budgets |

```mermaid
flowchart TD
    intake --> manager_plan --> dispatch
    dispatch --> fundamental
    dispatch --> market
    dispatch --> risk
    dispatch --> portfolio
    fundamental --> verify
    market --> verify
    risk --> verify
    portfolio --> verify
    verify --> dispatch
    verify --> human_review
    dispatch --> manager_synthesis --> critic
    critic -->|targeted correction within budget| dispatch
    critic --> finalize
    critic --> human_review
```

These are the original 12 persisted names. The Manager selects the next task; tools return observations, verification admits supported findings, and the Critic approves or requests refinement. Checkpoints retain validated progress. A request may finish limited or need review when data is unavailable; this is distinct from a successful complete recommendation.

In VS Code PowerShell, `.\findoc.ps1 Graph` prints Mermaid text. `.\findoc.ps1 Worker` shows structured node/tool events; no `verbose=True` switch or hidden private reasoning is required. The app displays the recorded execution graph and trace. See QA status for actual live versus controlled tests.

## Technical viva reference - 23 October 2026

The six roles are Manager, Fundamental, Market, Risk, Portfolio and Critic. Roles are not the same as nodes: the Manager plans and synthesizes; intake, dispatch, verify, finalize and human_review are orchestration steps. No extra agents or graph nodes were introduced for financial research.

The following are actual excerpts from `backend/app/investment/graph.py`:

```python
g = StateGraph(BoardState)
nodes = create_nodes(owner, run_id, request, read_all, tools, SessionLocal)
for name, fn in nodes.items():
    g.add_node(name, wrap(name, fn))
g.add_edge(START, 'intake')
g.add_edge('intake', 'manager_plan')
g.add_edge('manager_plan', 'dispatch')
g.add_conditional_edges('dispatch', lambda s: s['current'], {n: n for n in ('fundamental', 'market', 'risk', 'portfolio', 'manager_synthesis', 'human_review')})
```

Compilation uses the existing SQL saver:

```python
return g.compile(checkpointer=OwnedCheckpointSaver(owner, run_id, execution_lease), interrupt_after='*')
```

`backend/app/investment/state.py` defines `BoardState(TypedDict, total=False)`: request, tasks, current, findings, corrections, correction_evidence, issues, draft, critique, status, usage and execution metadata. TypedDict describes checkpoint state; Pydantic request/decision/report models perform runtime validation. The twelve persisted names are unchanged: `intake`, `manager_plan`, `dispatch`, `fundamental`, `market`, `risk`, `portfolio`, `verify`, `manager_synthesis`, `critic`, `finalize`, `human_review`.

`router.dispatch()` selects one pending task whose dependencies are validated. Fundamental and Market have no specialist dependencies; Risk needs both; Portfolio needs Fundamental and Risk. The dispatcher chooses one ready task at a time. Independent provider downloads inside a tool may overlap; specialist execution remains sequential.

`agents.specialist()` implements a bounded action/observation loop: select an allowed tool, receive its actual observation, then finish a finding. One remaining mandatory tool is selected by contract without a redundant model call. `verify.verify_task()` checks against canonical evidence and validated upstream findings. `critic.review_assessment()` can invalidate the named specialist and its dependents. Verifier and Critic share two correction rounds; repeated unchanged evidence can route to human_review rather than loop indefinitely. This records actions and checks, not private chain-of-thought.

`service.create()` creates an owned SQL queue row. `worker.py` claims a lease, calls the compiled graph and persists checkpoints/events. `checkpointer.OwnedCheckpointSaver` enforces run/thread/owner/lease identity. Pause/resume retains the same run ID and resumes committed progress; it does not mean every in-flight provider request can be cancelled instantly. Human review is a terminal review outcome here, not a separate approval endpoint.

`observability.observation()` wraps nodes/models with Langfuse spans and content-free metadata. `prompts.py` contains versioned local prompts and optional remote prompt resolution with a local fallback. Node completion events contain elapsed_ms; model events record transport retries, schema repairs, tokens and prompt identifiers. A trace ID alone is not proof of remote export: verify it through the Langfuse API/UI.

`policy.py` retains bounded model/transport/schema-repair and execution budgets. The existing default graph window is 1,200 seconds per execution session, not a promise to finish every financial question in twenty minutes. Missing evidence, provider access and review outcomes remain possible. See the current checkpoint for actual timings and external blockers.

## Financial delivery and debugging

| File/function | What to explain |
| --- | --- |
| `backend/app/finance/resolver.py::resolve_statement_records` | Reuses authorized stored cells, including exact operating-cash-flow aliases and nonannual periods. Does not annualize or rewrite source data. |
| `backend/app/services/financial_intelligence.py::fundamentals` | Reuses canonical adapters and a public-only six-hour PostgreSQL cache; uploaded evidence bypasses the shared public cache. |
| `backend/app/services/financial_intelligence.py::research` | Deterministic company research outside the Board, without claiming an agent workflow ran. |
| `backend/app/investment/agents.py::compact` | Keeps representative issuer/metric/scope cells and discloses compression; truncation does not prove source absence. |
| `backend/app/investment/report.py::assessment` | Separates execution, material gaps, optional observations, disclosures and calculation availability. |
| `backend/app/investment/report.py::build_report` | Validated KPIs/charts from approved findings; retains definitions, periods, units and provenance. |
| `backend/app/finance/research_skills.py` | Small reviewed methodology registry and deterministic weekly indicators. No downloaded trading executable, broker or new model. |
| `backend/app/data/web_research.py` | Optional configured search; approved primary hosts, public DNS, TLS, no redirects and bounded retrieval. Search snippets are not financial statements. |
| `frontend/src/features/investment/FinancialResearchReport.jsx` | Shared readable report and real numeric charts in chat and Investment Board. |

A `completed` research run means validated scoped execution with no identified essential gap under its contract; it is not a full audit, a buy certification or a prediction. `limited` retains usable findings with material missing evidence. `needs_review` lacks an approved final assessment. Saved is an independent persistence flag. Historical runs retain their original statuses; the new read-only report does not rewrite them.

For a failure: inspect root status, the last failed node event, its error_type/timing and attempts, then the tool observation and metric identity. Check provider entitlement, source date/page, period, scope and definition before changing a prompt. Missing extraction is described as not extracted/verified, not as proof that a PDF omitted the information.

Use `FINANCIAL_INTELLIGENCE_ENABLED=false` to disable shared public chat research and `BOARD_RESEARCH_REPORT_ENABLED=false` for legacy Board delivery/status behavior. Flags do not rewrite old checkpoints. Full rollback uses the source checkpoint recorded in QA_STATUS; do not reset a database or restore private runtime files from Git.

## Market news tool - final ITC verification

The Market role has an additional tool, not an additional agent or node. For explicit news/Tavily requests in Indian-stock mode, `tools.required_tools(request, 'market')` returns `market_history` and `market_news`. Ordinary requests retain their existing tools. Selected Only and report-only requests do not silently gain external-news permission.

The existing ReAct loop must call every required tool before finishing. `BoardTools._invoke('market_news', ...)` uses `data/web_research.search_company(symbol, fresh=True)` for canonical public names/tickers. It never sends a private report or the full conversation. Original articles retain publisher, URL, title, publication/retrieval dates and a short excerpt. News is untrusted narrative and does not become a revenue/profit/cash-flow observation. Generic discovery indexes are excluded; undated/old/missing news remains qualified.

One run retains one owned news observation. Market verification compares that immutable ledger rather than doing another live search. Risk consumes validated Market findings; Manager synthesis and Critic see the same sources and limitations. Missing news can yield a qualified result alongside valid price/risk calculations. No graph, BoardState or checkpoint identity changes are involved.

In the app, open the newest saved ITC evaluation `cbd63a0d44924ab0b553cb3e73d1bf82` and scroll to **Latest Company Developments / Market News**. It shows one real Tavily request, HTTP200 and one direct dated Mint article. The link was opened in the browser. Four specialists, Critic approval, 20 checkpoints and two charts remain present; the plan is LIMITED because ITC financial statements are still unavailable.

In Swagger, the existing authenticated `GET /api/board/runs/{run_id}` exposes `tools` (find `market_news`), Market's `state.findings`, `financial_report.news`, `financial_report.news_status` and source-specific gaps. The exact tool timing, request count and retry count are recorded in the owned ledger. Actual Langfuse export was verified for trace `9b732f574d44c0d33f61eb999b5a7e9a`, child span `board.tool.market_news`; a generated trace ID alone would not prove export. See QA_STATUS.md for the sanitized proof, exact changed-file list and frozen source receipt.

## Twenty scenario questions for the viva

| Question | Short answer |
| --- | --- |
| 1. Is this sequential or hierarchical? | Hierarchical Manager delegation with sequential dependency-aware specialist execution. |
| 2. Why six roles but twelve nodes? | Planning, routing, verification and finalization are graph steps in addition to specialist roles. |
| 3. Where is the state machine created? | `graph.build_graph()`, with `StateGraph(BoardState)`, nodes, edges and conditional routes. |
| 4. Can Risk run before Fundamental? | No. The dispatcher requires validated Fundamental and Market tasks. |
| 5. Why does a specialist call a tool? | Its task requires an allowlisted observation; model prose is not a financial data source. |
| 6. What is Plan-Act-Check here? | Manager plans, specialists act through tools, Verifier checks, then Critic reviews synthesis. |
| 7. What does ReAct mean in this app? | Bounded recorded tool selection and observation steps before a finding, without exposing private reasoning. |
| 8. What happens on a wrong source value? | Verifier detects disagreement with canonical evidence; bounded correction or review follows. |
| 9. What happens when Critic rejects Risk? | Risk and dependent Portfolio findings are invalidated and reassessed within the shared budget. |
| 10. What prevents endless reflection? | Two shared correction rounds, unchanged-evidence detection and execution budgets. |
| 11. Does a missing API response become zero? | No. It remains unavailable with a reason; no invented price or metric is substituted. |
| 12. Is a quarterly cash-flow number an annual value? | No. Exact period and consolidated/standalone scope remain attached to the cell. |
| 13. Why did the old RIL result omit cash flow? | Exact-name matching and annual-only lookup omitted stored half-year aliases; a short model prefix could hide further cells. |
| 14. Does every disclaimer mean LIMITED? | No. Material evidence gaps are assessed separately from routine historical-risk disclosures. |
| 15. What survives a pause? | Owned committed state, tool ledger and checkpoints; resume uses the same run ID. |
| 16. What if a replaced worker tries writing? | Lease fencing rejects its checkpoint/tool writes. |
| 17. Can one user open another user's run? | API, tool and checkpoint ownership checks must reject it. The live second-account test is excluded, not silently passed. |
| 18. Are historical illustrations forecasts? | No. They extend a documented historical mean under assumptions and may differ greatly from future outcomes. |
| 19. Did adding skills train new financial models? | No. A few reviewed methods were adapted into deterministic calculations/checklists for existing roles. |
| 20. What proves the demo worked? | Actual authenticated responses, verified source cells, rendered charts, trace readback, checkpoint/recovery receipts and passing regression gates, with limitations reported separately. |

For the click sequence and Swagger recipes see [DEMO.md](13_Demo_Script.md) and the root Swagger master PDF. Those PDFs retain their dated screenshots; QA_STATUS.md is the current authority after this upgrade.

## Ask FinDoc graphs - 11 November 2026

Two small graphs in `backend/app/chat/graph.py`, compiled once, no checkpointer (the persistent 12-node Investment Board graph in `backend/app/investment` is unchanged):

- `front_door`: `START -> plan -> {general | research | documents | board | legacy} -> END`. `plan` is a single LangChain `bind_tools` call; `legacy` means the model was unavailable and the tested router answers.
- `research`: `START -> dispatch -> [market_agent | fund_agent | company_agent | news_agent | document_agent | calculator_agent] -> collect -> compose -> critic -> (revise) -> END`. `dispatch` fans out with `Send`, one task per specialist with work; specialists append `(plan index, raw result)` to an `operator.add` channel, so `collect` can label sources in plan order however the tasks finish. The critic routes to `revise` only when its deterministic review fails.

Viva points: why one planning call (latency: the planner is the only model call before tools); why specialists are code, not extra LLM calls (parallel, deterministic, authorization-bound callables from the orchestrator); why the critic is deterministic first (cost: a clean answer adds no model call).

## Additive memory context - 16 November 2026

The existing twelve persistent Board nodes, identities and checkpoint schema are retained. An owner-scoped profile block is attached at request binding and included as preference data in planning/composition. Explicit risk settings or risk language in the current objective override remembered defaults. Missing memory storage disables this optional context without interrupting the graph. Memory values never count as financial evidence or authorize private tools. Ask FinDoc carries bounded owner-authorized conversation state separately from this cross-chat profile.
