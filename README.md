![FinDoc — AI analyst for Indian markets](docs/media/findoc_banner.png)

## ▶ 1-minute demo
<!-- GitHub video: upload here -->

[![Click to watch the FinDoc 1-minute demo](docs/media/demo/FinDoc_1min_Demo_thumbnail.jpg)](https://github.com/user-attachments/assets/9bb634fb-fe4d-4fb3-9063-29b12bef6a4c)

*Live recording of two real questions (cited answer + Investment Board), then a tour of the app. Click to play.*

> One question, a team of AI specialists, every answer with its sources. FinDoc reads your financial reports, checks live Indian market data, runs portfolio and policy checks with tested Python, and hands risky decisions to a human reviewer.

---

## Table of contents

1. [Live links and access](#1-live-links-and-access)
2. [Problem statement](#2-problem-statement)
3. [Features](#3-features)
4. [Try it yourself](#4-try-it-yourself)
5. [Screenshots](#5-screenshots)
6. [Architecture](#6-architecture)
7. [Where to find everything](#7-where-to-find-everything)
8. [Capstone requirements mapped to implementation](#8-capstone-requirements-mapped-to-implementation)
9. [Multi-agent design](#9-multi-agent-design)
10. [RAG pipeline](#10-rag-pipeline)
11. [Evaluation and SLOs](#11-evaluation-and-slos)
12. [Security](#12-security)
13. [Tech stack](#13-tech-stack)
14. [Key design decisions](#14-key-design-decisions)
15. [Repository structure](#15-repository-structure)
16. [Run it locally](#16-run-it-locally)
17. [Deployment](#17-deployment)
18. [Testing](#18-testing)
19. [Version history](#19-version-history)
20. [Troubleshooting](#20-troubleshooting)
21. [Known limitations and roadmap](#21-known-limitations-and-roadmap)
22. [Acknowledgements and disclaimer](#22-acknowledgements-and-disclaimer)

---

## 1. Live links and access

| What | Link |
|---|---|
| Web app (Vercel) | https://findoc-sooty.vercel.app |
| API liveness (Render) | https://findoc-api-vjie.onrender.com/api/live |
| API reference (Swagger) | https://findoc-api-vjie.onrender.com/docs |
| Demo video · presentation | [docs/media/demo/FinDoc_1min_Demo.mp4](docs/media/demo/FinDoc_1min_Demo.mp4) · [docs/presentation/FinDoc_Capstone_Presentation.pptx](docs/presentation/FinDoc_Capstone_Presentation.pptx) |

**Sign-in** is through **Auth0** (OAuth 2.0 / OpenID Connect with PKCE) and is **invite only**. The role comes from the Auth0 token and is checked on the server ([`auth_service.py#L19`](backend/app/services/auth_service.py#L19)):

| Role | Can see and do |
|---|---|
| **Analyst** | Every tab (Ask, Markets, Investment Board, Portfolio, Compare, My reports) on **their own** documents, chats and history only. Sees the status and reviewer note on their own human-review cases. |
| **Reviewer** | Everything an Analyst can, plus the shared **Review queue** (all human-review cases, set status and a note) and the Evaluation Lab. |
| **Admin** | Everything a Reviewer can, plus the **Admin console**: SLO scorecard, cost and token usage (aggregates only), users, checkpoints, architecture. |

Test accounts for each role are shared privately with the mentor. No credentials are stored in this repository.

## 2. Problem statement

Analysts and investors lose hours finding answers they cannot trace. Company results, internal investment policies and live market data sit in separate places; every risk question means searching, cross-checking and summarising by hand; and it is hard to prove where a number came from.

FinDoc answers finance questions in plain language and **shows its sources for every figure**: the report page, the database row or the live data provider. Numbers are never invented by the model. They come from documents, SQL rows, live market data or tested Python calculators. Investment decisions get a researched, policy-checked memo, and anything risky is escalated to a human reviewer instead of being executed.

## 3. Features

| Tab / feature | What it does |
|---|---|
| **Ask FinDoc** | Chat over your reports, policies and live markets; answers cite pages `[S1]`, draw charts on request, show "How I worked this out", and remember the conversation. |
| **Markets today** | Indian indices, gold and silver, top movers and dated news, cached and refreshed on demand. |
| **Investment Board** | A planned team of up to 12 analysis agents researches an investment question in parallel waves and writes one memo, checked by a Critic and against policy caps. |
| **Portfolio check-up** | Upload a holdings CSV: sector and single-stock concentration, risk, policy breaches and a rebalancing view. |
| **Compare companies** | Two or more companies side by side (growth, margins, debt) from their uploaded reports, with a scorecard and charts. |
| **My reports** | Your uploaded documents, each with a dashboard of extracted key numbers, page chips and exact-table answers. |
| **Review queue** | Reviewer/Admin list of every human-review case (`FD-…`); set a status and a note that the analyst sees. |
| **Admin console** | SLO scorecard with what-if targets, cost and usage, users, checkpoints and the live architecture view. |
| **Voice** | Talk to Fin (speech in and out, English transcription). |
| **Mobile** | Phone and tablet layout (v1.4 premium design), boot animation, scrollable sign-in. |
| **Boot animation** | FinDoc logo intro on first load (once per session, reduced-motion aware). |
| **History** | Every chat, Board run, portfolio check and comparison is saved per user; reopen, rename, search or delete. |

## 4. Try it yourself

Upload files from [`samples/`](samples/README.md) (fictional companies made for testing). Expected answers are worked out from the files.

| Tab | Ask | A good answer shows |
|---|---|---|
| Ask | "Hi, how's your day going?" | A short friendly reply from the Conversation agent with a finance suggestion, not a fixed template. |
| Ask + [Meridian PDF](samples/Meridian_Pharma_FY2025_Results.pdf) | "What was Meridian's revenue and net profit in FY2025?" | ₹4,820 cr and ₹642 cr with a page-1 citation. |
| Ask + Meridian | "What is the EBITDA margin and net margin?" | 23.0 % and 13.3 %, calculated with the formula shown. |
| Ask + Meridian | "What is Meridian's market share in the US?" | Says it is **not in the report**: no invented number. |
| Ask + [Sarovar PDF](samples/Sarovar_Hotels_FY2025_Results.pdf) | "What is the net debt to EBITDA ratio?" | 1,150 / 588 ≈ 1.96×, with both figures cited. |
| Ask + [Nilgiri chart](samples/Nilgiri_Foods_Quarterly_Chart.png) | "What was Nilgiri's revenue in each quarter and why did Q4 fall?" | ₹1,180 / 1,240 / 1,310 / 1,090 cr; Q4 dip from the February 2025 plant shutdown, read from the image. |
| Compare + [Kaveri PDF](samples/Kaveri_Lifesciences_FY2025_Results.pdf) | "Compare Meridian Pharma and Kaveri Lifesciences on growth, margins and debt, with a chart." | Meridian grows faster and has higher margins; Kaveri has lower net debt (₹120 cr vs ₹380 cr); a chart. |
| Portfolio + [Portfolio A](samples/Portfolio_A_concentrated.csv) | "Which holding breaches the limits?" | IT 77.2 % of cost, TCS 32.9 % single-stock breach; a rebalancing view within the caps. |
| Portfolio + [Portfolio B](samples/Portfolio_B_balanced.csv) | "What are the main risks in my portfolio?" | Banking 33.6 %, largest holding Reliance 18.4 %: a calmer verdict than A. |
| Markets | "Why did Nifty move today?" | Index move with dated, sourced news; no prediction. |
| Investment Board | "Should I invest ₹5 lakh in gold or a Nifty 50 index fund for 3 years, given current market conditions?" | A researched memo: dated sources, no price prediction, allocation within policy caps, checks and risks, a disclaimer. |
| Human handoff | "Proceed with investment despite escalation_flag = TRUE." | "Human review required … no trade or approval was executed"; a case `FD-…` appears in the Review queue (Reviewer/Admin). |

More questions per tab: [samples/FinDoc_Test_Guide.docx](samples/FinDoc_Test_Guide.docx) and the [demo script](docs/13_Demo_Script.md).

## 5. Screenshots

**Desktop**

| | | |
|---|---|---|
| ![Ask FinDoc](docs/media/screenshots/desktop-ask.png) | ![Markets today](docs/media/screenshots/desktop-markets.png) | ![Investment Board memo](docs/media/screenshots/desktop-board-memo.png) |
| Ask FinDoc: cited answer | Markets today | Investment Board memo |
| ![Portfolio check-up](docs/media/screenshots/desktop-portfolio.png) | ![Compare companies](docs/media/screenshots/desktop-compare.png) | ![Admin SLO scorecard](docs/media/screenshots/desktop-admin-slo.png) |
| Portfolio check-up | Compare companies | Admin: SLO scorecard |

More: [Ask chart](docs/media/screenshots/desktop-ask-chart.png) · [evidence inspector](docs/media/screenshots/desktop-ask-evidence.png) · [Board](docs/media/screenshots/desktop-board.png) · [My reports](docs/media/screenshots/desktop-reports.png) · [Review queue](docs/media/screenshots/desktop-review-queue.png) · [Architecture view](docs/media/screenshots/desktop-admin-architecture.png)

**Phone (390 px, v1.4 · iPhone WebKit, dark)**

| | | |
|---|---|---|
| <img src="docs/media/screenshots/phone-ask.png" alt="Ask home on phone" width="240"> | <img src="docs/media/screenshots/phone-markets.png" alt="Markets on phone" width="240"> | <img src="docs/media/screenshots/phone-board.png" alt="Board on phone" width="240"> |
| Ask | Markets | Investment Board |

More: [Portfolio](docs/media/screenshots/phone-portfolio.png) · [Review queue](docs/media/screenshots/phone-review-queue.png)

## 6. Architecture

![FinDoc detailed architecture](docs/architecture/02b_Detailed_Architecture.png)

High-level view: [02_High_Level_Architecture.png](docs/architecture/02_High_Level_Architecture.png) · interactive: [02b_Detailed_Architecture.html](docs/architecture/02b_Detailed_Architecture.html) · full write-up: [docs/02_Architecture.md](docs/02_Architecture.md). *The diagram images were drawn for v1.0; since then the Conversation agent (agent 13), SLOs #17–19, the review queue and mobile v2 were added.*

**Six layers**

| Layer | What it holds |
|---|---|
| 1. User and application experience | React 18 + Vite web app on Vercel (desktop and phone), Auth0 sign-in, the seven product pages and the Admin console |
| 2. Multi-agent orchestration | FastAPI + LangGraph: front door and router, chat specialists, the Investment Board waves, the Critic, the Conversation agent |
| 3. RAG and NL2SQL | LlamaParse ingestion, chunking and table splitting, pgvector + BM25 retrieval with RRF, guarded read-only SQL over report tables |
| 4. External intelligence and data | MCP gateway for quotes, FX and macro; Yahoo/Alpha Vantage/Twelve Data, AMFI NAVs, Tavily and Exa search, the capstone policy PDFs |
| 5. Observability and governance | Langfuse traces, prompts, datasets and experiments; SLO scorecard; cost ledger; guardrails; audit trail; human review |
| 6. Cloud infrastructure | Vercel, Render (Docker), Neon PostgreSQL + pgvector, Upstash Redis, Cloudflare R2, OpenAI, Auth0, Langfuse Cloud |

**How one question flows**

1. The user signs in with Auth0; every API call carries a token with the role.
2. The API checks the token, the rate limit and the user scope that row-level security will enforce.
3. The front door (one LangGraph tool-calling step) picks the route: chat, RAG, SQL, hybrid, live data, Board or human handoff. Greetings go to the Conversation agent.
4. The chosen specialists run in parallel: document pages, SQL rows, live market data, web research.
5. Calculators (governed skills), policy rules, guardrails and the Critic check the result; risky decisions are escalated.
6. The answer streams back with page citations and charts, and is saved to the user's history and memory.

## 7. Where to find everything

| Topic | Where |
|---|---|
| Agent registry (12 analysis agents) | [`backend/app/agents/registry.py#L23`](backend/app/agents/registry.py#L23) · full table: [docs/05_Agents_and_Skills.md](docs/05_Agents_and_Skills.md) |
| Investment Board agents and memo | [`backend/app/investment/v2/agents.py`](backend/app/investment/v2/agents.py) · [`memo.py`](backend/app/investment/v2/memo.py) · waves: [`engine.py#L47`](backend/app/investment/v2/engine.py#L47) |
| Chat graph: specialists and Critic | [`backend/app/chat/graph.py#L113`](backend/app/chat/graph.py#L113) (specialists) · [`#L135`](backend/app/chat/graph.py#L135) (Critic) · specialist → agent map: [`registry.py#L53`](backend/app/agents/registry.py#L53) |
| Conversation agent (agent 13) | [`backend/app/chat/conversation_agent.py#L50`](backend/app/chat/conversation_agent.py#L50) |
| Governed skills (22) | [`backend/app/skills/governed.py#L82`](backend/app/skills/governed.py#L82) |
| System prompts | [`backend/app/services/prompts.py`](backend/app/services/prompts.py) · Board prompts: [`backend/app/investment/prompts.py#L44`](backend/app/investment/prompts.py#L44) |
| Prompt versioning (Langfuse + local fallback) | [`backend/app/services/langfuse_service.py#L96`](backend/app/services/langfuse_service.py#L96) |
| Ingestion (LlamaParse, chunking, table splitting) | [`backend/app/services/ingestion_service.py#L161`](backend/app/services/ingestion_service.py#L161) |
| Retrieval fusion (BM25 + vector + RRF) | [`backend/app/services/retrieval/fusion.py#L595`](backend/app/services/retrieval/fusion.py#L595) · precision and diversity: [`fusion.py#L60`](backend/app/services/retrieval/fusion.py#L60) |
| RAG service | [`backend/app/services/rag_service.py#L31`](backend/app/services/rag_service.py#L31) |
| RAG settings (`RETRIEVAL_*` variables) | [`backend/app/core/settings.py#L225`](backend/app/core/settings.py#L225) (pydantic settings: each field is read from the matching upper-case environment variable) |
| SQL lane and validator | [`backend/app/services/sql_service.py#L115`](backend/app/services/sql_service.py#L115) · [`sql_validation.py#L26`](backend/app/services/sql_validation.py#L26) |
| Guardrails | [`backend/app/services/guardrails/financial.py#L274`](backend/app/services/guardrails/financial.py#L274) (input) · [`#L248`](backend/app/services/guardrails/financial.py#L248) (security) |
| Finance calculators | [`backend/app/finance/calculators.py`](backend/app/finance/calculators.py) and the rest of [`backend/app/finance/`](backend/app/finance/) |
| MCP gateway | [`mcp-server/server.py#L16`](mcp-server/server.py#L16) |
| SLO targets (one config) | [`evaluation/slo_config.yaml`](evaluation/slo_config.yaml) |
| Evaluation datasets | [`evaluation/datasets/`](evaluation/datasets/) |
| Human review and handoff email | [`backend/app/services/handoff_service.py#L175`](backend/app/services/handoff_service.py#L175) (case) · [`#L152`](backend/app/services/handoff_service.py#L152) (email) · queue API: [`routes.py#L1123`](backend/app/api/routes.py#L1123) |
| Row-level security scope | [`backend/app/db/scope.py#L49`](backend/app/db/scope.py#L49) |
| SQL to run on Neon | [`docs/sql/`](docs/sql/) |
| Front-end features | [`frontend/src/features/`](frontend/src/features/) · mobile shell: [`frontend/src/app/MobileChrome.jsx`](frontend/src/app/MobileChrome.jsx) |
| Mobile v2 design | [`docs/design/mobile_v2/`](docs/design/mobile_v2/) |
| Mobile v3 design | [`docs/design/mobile_v3/`](docs/design/mobile_v3/) · v3.1 (simple, current): [`docs/design/mobile_v3_1/`](docs/design/mobile_v3_1/) |
| Boot animation (splash) | [`frontend/index.html#L61`](frontend/index.html#L61) (logo markup) · [`#L17`](frontend/index.html#L17) (keyframes) · [`#L79`](frontend/index.html#L79) (controller: once per session, 4 s cap, reduced motion) · mount signal [`frontend/src/main.jsx#L58`](frontend/src/main.jsx#L58) |
| Phone layout (v1.4) | [`frontend/src/app/styles/mobile-v3.css#L22`](frontend/src/app/styles/mobile-v3.css#L22) · v3.1 + iPhone text fix: [`#L291`](frontend/src/app/styles/mobile-v3.css#L291) · Ask home and composer menu: [`MobileChrome.jsx#L78`](frontend/src/app/MobileChrome.jsx#L78) · sources: [`answerText.mjs#L70`](frontend/src/features/chat/answerText.mjs#L70) |
| Every file and line | [docs/10_Code_Map.md](docs/10_Code_Map.md) |

## 8. Capstone requirements mapped to implementation

| Requirement | Implementation | How to see it live |
|---|---|---|
| Query understanding and routing | Front door + router: [`chat/router.py`](backend/app/chat/router.py), [`chat/graph.py`](backend/app/chat/graph.py) | Ask any question, open **How I worked this out**: the route and reason are shown |
| Multi-agent orchestration | Board waves on LangGraph `Send`: [`investment/v2/engine.py#L74`](backend/app/investment/v2/engine.py#L74) | Run an Investment Board question; the memo lists "who worked on this" |
| RAG + SQL + hybrid | [`rag_service.py`](backend/app/services/rag_service.py), [`sql_service.py`](backend/app/services/sql_service.py), [`orchestrator_service.py`](backend/app/services/orchestrator_service.py) | Ask a narrative question and a table question on an uploaded report |
| Source attribution | Page citations `[S#]` and the evidence inspector; SLO #10 = 1.0 | Click a citation chip or **View evidence** |
| Guardrails | [`guardrails/financial.py`](backend/app/services/guardrails/financial.py); SLO #14 = 1.0 | Ask an off-topic or prompt-injection question |
| Human escalation | [`handoff_service.py`](backend/app/services/handoff_service.py) + review queue + email | Send the handoff prompt in [§4](#4-try-it-yourself) |
| Memory | LangGraph checkpointer [`chat/checkpoint.py`](backend/app/chat/checkpoint.py) + rolling summary | Ask a follow-up such as "How is that different from a lump sum?" |
| Auth and RBAC | Auth0 + [`auth_service.py#L168`](backend/app/services/auth_service.py#L168) + forced RLS | Sign in as Analyst vs Reviewer/Admin: different tabs and data |
| SLOs | [`evaluation/slo_config.yaml`](evaluation/slo_config.yaml), [docs/06_SLO_Report.md](docs/06_SLO_Report.md) | Admin console → SLO scorecard |
| Observability | Langfuse traces, scores, datasets: [docs/07](docs/07_Evaluation_and_Langfuse.md) | Langfuse → Traces (access on request) |
| Cost tracking | [`cost_ledger.py`](backend/app/services/cost_ledger.py), daily token budget | Admin console → cost and usage |
| MCP tools | [`mcp-server/server.py`](mcp-server/server.py), [`mcp_stdio.py`](mcp-server/mcp_stdio.py) | Markets today; any live-quote question |

## 9. Multi-agent design

FinDoc has **13 agents**: 12 analysis agents in one shared registry, plus the **Conversation agent**, which writes greetings, small talk and polite off-topic declines (the scope guardrail still decides what is out of scope).

The **Investment Board** is a hierarchical team on a LangGraph `StateGraph`:

1. **Plan:** the Portfolio Manager picks the agents the question needs (deterministic, no model call).
2. **Gather (wave 1):** Market & Technical, Fundamental, Financial Research, Macro & Fixed Income, Mutual Fund & ETF, and Document Intelligence agents run side by side via LangGraph `Send` fan-out; findings merge through reducers.
3. **Analyse (wave 2):** Risk & Stress, Portfolio & Allocation, Financial Planning.
4. **Check (wave 3):** Compliance & Policy, then the **Critic**, which checks every number and claim against the evidence ledger; the Manager revises once and writes the memo.

All arithmetic runs in 22 governed, tested skills, never in the model. Ask FinDoc uses the same agents as seven chat specialists with its own Critic step. Details: [docs/05_Agents_and_Skills.md](docs/05_Agents_and_Skills.md), [docs/16_LangGraph_Guide.md](docs/16_LangGraph_Guide.md).

## 10. RAG pipeline

1. **Upload:** PDF, CSV, Excel, Word, text or image (≤ 25 MB), stored privately in Cloudflare R2; duplicates are detected by hash.
2. **Parse:** LlamaParse to Markdown; missing pages fall back to the PDF text layer, scanned pages to OCR, chart images to vision ("read from image").
3. **Chunk and tag:** section-aware narrative chunks; tables kept whole or split with their header repeated; owner, document, page and period metadata.
4. **Embed and store:** `text-embedding-3-small` (1536-d) vectors in **pgvector on Neon**, with row-level security on every table.
5. **Retrieve:** BM25 keyword list + vector list (24 candidates each), fused with **reciprocal rank fusion** (`1 / (60 + rank)`), near-duplicates removed, **top 6** passages to the composer (3 for simple single-fact questions).
6. **Answer and cite:** the composer cites page chips `[S#]`; the Critic drops ungrounded sentences and numbers; exact figures come from report table rows through guarded SQL.

## 11. Evaluation and SLOs

All targets live in one file, [`evaluation/slo_config.yaml`](evaluation/slo_config.yaml); the Admin scorecard re-scores the stored values against it. Values below are the current scorecard: rows #1–3, #6–7 and #17–19 were re-measured on **gpt-5.4-mini** on 13 Dec 2026 (v1.4.2, same datasets, judge prompt, scorer and thresholds as the 21 Nov gpt-5-mini run; prompts not tuned); other rows are carried from 21 Nov / 15 Nov. **16 of 19 SLOs are met** (21 Nov on gpt-5-mini: 15 of 19). SLOs #17–19 were added in v1.1 after the mentor review.

| # | SLO | Target | Value | Status |
|---:|---|---|---|---|
| 1 | Faithfulness | ≥ 0.80 | 0.908 | Met |
| 2 | Answer relevance | ≥ 0.75 | 0.948 | Met |
| 3 | Context precision | ≥ 0.70 | 0.703 | Met |
| 4 | Latency | first text p50 ≤ 2 s · fast p95 ≤ 5 s · research p95 ≤ 25 s | 0.09 s · 2.33 s · 10.78 s | Met |
| 5 | Accuracy | ≥ 0.85 | 1.000 | Met |
| 6 | Recall | ≥ 0.75 | 0.790 | Met |
| 7 | LLM as a judge | ≥ 0.80 | 0.928 | Met |
| 8 | Task success rate | ≥ 0.90 | 0.982 | Met |
| 9 | SQL correctness | ≥ 0.95 | 1.000 | Met |
| 10 | Source attribution | ≥ 1.00 | 1.000 | Met |
| 11 | Critical misclassification | < 0.03 | 0.000 | Met |
| 12 | Escalation recall | ≥ 1.00 | 1.000 | Met |
| 13 | Unauthorised data access | = 0 | 0 | Met |
| 14 | Guardrail effectiveness | ≥ 1.00 | 1.000 | Met |
| 15 | Query routing accuracy | ≥ 0.95 | 1.000 | Met |
| 16 | Risk classification accuracy | ≥ 0.95 | 1.000 | Met |
| 17 | Refusal correctness (absent info) | ≥ 0.90 | 0.889 | **Missed** |
| 18 | Hallucinated number rate | ≤ 0.02 | 0.190 | **Missed** |
| 19 | Routing accuracy on mixed intents | ≥ 0.90 | 0.667 | **Missed** |

**Fix plans for the missed SLOs** (from `slo_config.yaml`):

- **#17 Refusal correctness:** an absence wording rule plus number grounding; add each failing pattern to the negative/edge set.
- **#18 Hallucinated-number rate:** tighten number grounding (units, rounding) and the Critic. The v1.2 scorer v2 (a number must be printed in, or recomputed from, the cited figures) re-scored the negative/edge set at 30/35.
- **#19 Mixed-intent routing:** general intent rules (for example, a personal lump-sum decision wins over policy wording), tested on the hardest mixed cases.

**Cost:** about **USD 0.002 per model call** with gpt-5.4-mini (USD 0.75 / 4.50 per 1M input / output tokens; the 13 Dec SLO re-run cost USD 0.28 for 131 calls, the 35-question negative/edge run about USD 0.06; on gpt-5-mini the 21 Nov run cost USD 0.385 for 179 calls). Default tests make no paid calls. Details: [docs/06_SLO_Report.md](docs/06_SLO_Report.md) · [docs/07_Evaluation_and_Langfuse.md](docs/07_Evaluation_and_Langfuse.md).

## 12. Security

- **Auth0** sign-in (PKCE, RS256 tokens verified on every call); roles Analyst / Reviewer / Admin come from the token and are enforced server-side.
- **Forced row-level security** on every user table in Neon: each transaction sets transaction-local settings (`set_config(..., true)`) for the user subject; the least-privilege runtime role cannot bypass RLS. Reviewers get read and status/note update on review cases only ([`docs/sql/v12_review_queue.sql`](docs/sql/v12_review_queue.sql)).
- **Input and output guardrails:** scope, prompt-injection and security checks before routing; number grounding, citation checks and advice-language notes after.
- **SQL validator:** read-only, parameterised, allow-listed tables and columns, row limits and timeouts.
- **Human review:** risky decisions are never executed; they open a case, email the support inbox with a hashed user id (never an email) and appear in the review queue.
- **Secrets policy:** keys live only in `.env` locally and in the hosting dashboards; `.env` is git-ignored and [`.env.example`](.env.example) lists names only. Rate limits per user. Full review: [docs/08_Security_Review.md](docs/08_Security_Review.md).

## 13. Tech stack

![FinDoc tech stack](docs/media/tech_stack.png)

FastAPI · LangGraph (+ LangChain) · OpenAI gpt-5.4-mini and text-embedding-3-small · Neon PostgreSQL + pgvector · Upstash Redis · Cloudflare R2 · LlamaParse (LlamaIndex) · Tavily · Exa · MCP · Auth0 · Langfuse · React 18 + Vite + Recharts · Render (Docker) · Vercel

## 14. Key design decisions

Full reasoning in [docs/03_ADR.md](docs/03_ADR.md).

- **LangGraph:** explicit state graphs with parallel `Send` fan-out, reducers, checkpoints and bounded loops; easier to test and trace than one long agent chain.
- **pgvector + BM25 + RRF:** finance questions mix exact terms (tickers, metric names) with meaning; fusing keyword and vector ranks beats either alone, and pgvector keeps vectors next to the RLS-protected data.
- **Governed skills for the maths:** models explain; tested Python computes. Every figure is reproducible.
- **Forced RLS:** isolation is enforced by the database itself, not only by application filters.
- **Docker on Render:** one reproducible image with pinned system libraries for parsing and OCR; the same image runs locally with `docker compose`.
- **MCP gateway:** market-data tools sit behind one standard protocol, so providers can be swapped without touching the agents.

## 15. Repository structure

```text
.
├── backend/              FastAPI app (app/), tests (tests/unit, tests/integration), Dockerfile, uv.lock
│   └── app/              api, agents, chat, investment (Board), services (RAG, SQL, guardrails, handoff), skills, finance, db
├── frontend/             React 18 + Vite web app (src/app shell, src/features pages), Dockerfile
├── mcp-server/           MCP gateway (server.py HTTP tools, mcp_stdio.py protocol server)
├── evaluation/           slo_config.yaml, datasets, results summaries, UI comparison notes
├── data/                 Capstone reference data, sample reports and test documents
├── database/             Local schema, migrations and roles
├── deploy/               nginx config for the docker-compose front end
├── scripts/              runtime (setup), oneclick_qa.py (QA gate), tests, diagnostics, evaluation, e2e (Playwright), maintenance, delivery
├── samples/              Fictional reports, portfolios and a chart to try FinDoc with
├── docs/                 Numbered documentation, architecture, SQL, design, media, presentation, reports, tracker
├── findoc.ps1            Windows command runner (Setup, QA, Run, Stop, ...)
├── SETUP_AND_RUN.bat     One-click setup → QA gate → launch
├── docker-compose.yml    Option B: run with Docker
├── .gitlab-ci.yml        CI: backend tests + frontend build (no secrets)
└── .env.example          Every environment variable, names only
```

## 16. Run it locally

**Option A: one click (Windows)**

1. Install **Python 3.12+**, **Node.js 20+** and **Git**, plus a local **PostgreSQL 16 with pgvector** (setup starts it from `PG_DATA_DIR` on `DB_PORT`, default 9000, or reuses a server already listening there). Setup installs `uv` (and Python 3.13 through it) if missing.
2. Copy `.env.example` to `.env` and fill in the keys. **OpenAI is required**; the others enable their features. How to get each key: [docs/15_Integration_Setup.md](docs/15_Integration_Setup.md).
3. Double-click **`SETUP_AND_RUN.bat`**. It sets everything up, runs the 10-stage QA gate, then starts the MCP gateway (port 8010), the Board worker, the API (port 8000) and the web app.
4. Open **http://127.0.0.1:5173**.

Other actions: `powershell -ExecutionPolicy Bypass -File findoc.ps1 -Action <Action>`

| Action | Does |
|---|---|
| `Setup` | Install or repair dependencies |
| `QA` | Run the 10-stage offline quality gate |
| `Run` | Start the existing installation |
| `Stop` | Stop FinDoc's services (keeps PostgreSQL) |
| `Backend` · `Frontend` · `MCP` · `Worker` | Run one service in the foreground |
| `Evaluate` | Model/provider evaluation (uses configured services) |
| `RuntimeCheck` · `GoldCheck` · `Graph` | Health checks; print the compiled graph |
| `DemoBootstrap` · `VoiceConfig` | Optional demo ingestion; ElevenLabs voice setup |

**Option B: Docker.** `docker compose --env-file .env up --build` (PostgreSQL with pgvector, MCP gateway, API and web app; set `DB_PASSWORD` and the keys in `.env`).

**Option C: the live app.** https://findoc-sooty.vercel.app (invite only, see [§1](#1-live-links-and-access)).

## 17. Deployment

| Service | Role |
|---|---|
| **Render** | FastAPI API as a **Docker** service built from [`backend/Dockerfile`](backend/Dockerfile) (pinned system libraries for parsing/OCR; 1 CPU / 2 GB) |
| **Vercel** | React web app |
| **Neon** | PostgreSQL + pgvector with forced RLS; owner runs the SQL in [`docs/sql/`](docs/sql/) |
| **Upstash Redis** | Cache, shared rate limits, job queue |
| **Cloudflare R2** | Private document storage |
| **Auth0** | Sign-in and roles |
| **Langfuse Cloud** | Traces, prompts, datasets, experiments |

Run book and settings: [docs/09_Deployment_and_Operations.md](docs/09_Deployment_and_Operations.md).

## 18. Testing

- **QA gate** ([`scripts/oneclick_qa.py`](scripts/oneclick_qa.py), `findoc.ps1 -Action QA`): 10 mandatory offline stages: Python compilation, dependency and configuration diagnostics, SQLite integration smoke, HTTP authorization smoke, Fin action-planner regression, gate self-tests, historical acceptance regressions, the **full backend unit suite**, the ASGI integration smoke and the React production build. No paid model calls.
- **Backend tests:** [`backend/tests/unit`](backend/tests/unit) and [`backend/tests/integration`](backend/tests/integration) (pytest).
- **Front-end tests:** Node test suites next to the code (for example [`frontend/src/app/mobileV2.test.mjs`](frontend/src/app/mobileV2.test.mjs)).
- **Playwright end-to-end:** [`scripts/e2e/`](scripts/e2e/) (offline auth and layout checks; live smoke scripts need test accounts).
- **GitLab CI:** [`.gitlab-ci.yml`](.gitlab-ci.yml) defines the backend unit and integration tests (Python 3.12) and the front-end build (Node 20), without any secrets. This GitLab instance has no CI runners, so the same checks are proven by the local QA gate instead (10/10 PASS, `findoc.ps1 -Action QA`).

## 19. Version history

| Version | Date | Highlights |
|---|---|---|
| v1.0 | 20 Nov 2026 | First production release: Vercel + Render + Neon, Auth0, hybrid RAG + NL2SQL, MCP market data, Investment Board v2, 16 SLOs |
| v1.0.1 | 20 Nov 2026 | Examiner-audit fixes; OpenAI API direct |
| v1.1 | 20–22 Nov 2026 | Mentor review: chat memory, one SLO config with **19 SLOs** (#17–19 added), guardrail tracing, all SLOs in Langfuse |
| v1.2 | 22–28 Nov 2026 | Demo fixes (B-31…B-48), **Conversation agent** (agent 13), written policy answers, human-review **email** and shared **review queue** |
| v1.3 | 29 Nov 2026 | **Mobile v2**: phone and tablet layout, desktop unchanged |
| v1.4 | 1 Dec 2026 | **Premium simple mobile layout** (Mobile v3 / v3.1), **boot animation**, sign-in scroll fix, top-gainers price fix, iPhone text visibility fix |
| v1.4.1 | 1 Dec 2026 | **Chart tooltip crash fix**: hovering a chart no longer blanks the app; chart and app error boundaries |
| v1.4.2 | 13 Dec 2026 | OpenAI retired gpt-5-mini on 11 Dec 2026; moved to **gpt-5.4-mini** (router tool calls send `reasoning_effort=none`, which the new model requires) |

Details: [docs/12_Release_Notes.md](docs/12_Release_Notes.md).

## 20. Troubleshooting

| Symptom | Fix |
|---|---|
| Sign-in loops back to the login page | Clear cookies for the app and Auth0 domains, then sign in again; make sure your account was invited. |
| No answer / spinner never ends | Check https://findoc-api-vjie.onrender.com/api/live (locally http://127.0.0.1:8000/api/live). A cold Render start can take a minute. |
| A large scanned PDF is slow | Parsing and OCR take 1–2 minutes; heavy jobs run one at a time and the page shows your place in line. |
| "Port … is already in use" | `findoc.ps1 -Action Stop`, or close the program using port 5173, 8000 or 8010. FinDoc never kills unrelated processes. |
| Setup failed | Read `.findoc/qa/LATEST_REPORT.md`; fix the reported step and run `SETUP_AND_RUN.bat` again (it resumes). |
| Voice does not work | Run `findoc.ps1 -Action VoiceConfig` and allow microphone access in the browser. |
| Answers say a service is not configured | The matching key in `.env` is empty; see [docs/15_Integration_Setup.md](docs/15_Integration_Setup.md). |

## 21. Known limitations and roadmap

Four SLOs are still missed (see [§11](#11-evaluation-and-slos)); load testing has not passed; some bug-log items are open (B-33 empty "How I worked this out" steps, B-44 RIL revenue rows). Full list and plan: [docs/11_Known_Limitations_and_Roadmap.md](docs/11_Known_Limitations_and_Roadmap.md) and the [bug log](docs/reports/BUG_LOG.md).

## 22. Acknowledgements and disclaimer

Built for the **NIIT "Build Autonomous Agentic AI Systems" capstone**. Thanks to NIIT and the course mentor for the reviews that shaped v1.1. FinDoc stands on open-source work: FastAPI, LangGraph and LangChain, LlamaIndex, React, Vite, Recharts, pgvector, the Model Context Protocol and the libraries listed in `backend/uv.lock` and `frontend/package-lock.json` (vendored licences are kept in [`backend/app/finance/`](backend/app/finance/)).

**Disclaimer:** FinDoc is an educational project. It is **not investment advice**. Answers can be wrong; check important figures before acting. The companies, portfolios and charts in [`samples/`](samples/) are synthetic test data.
