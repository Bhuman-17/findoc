# FinDoc — Initial System Blueprint

> **Implementation and evidence: 20 November 2026.** Production uses OpenAI direct with `gpt-5.4-mini` (since v1.4.2; `gpt-5-mini` until its 11 Dec 2026 shutdown) and `text-embedding-3-small` (1536 dimensions). Saved quality campaigns were measured through Azure OpenAI/Foundry: **15/16 SLOs**, precision **0.695**, target **0.70**, **CLOSE (below target)** (the 16 SLOs of 15 Nov; since v1.1 there are **19 SLOs** and the current scorecard shows **15/19 met**, see [06](06_SLO_Report.md)); faithfulness **0.830**, relevance **0.953**, recall **0.850**, judge **0.891**, first-text p50 **0.09 s**, golden **49/50**, policy **15/15**, front-door **56/57**, attribution **100%**. They were not rerun on OpenAI direct. Current source: **1,983 backend tests / zero failures**, QA **10/10**, frontend **35/35** and build; current live smoke is separate evidence. Memory source extensions pass; long-term memory awaits owner-run SQL, and C acceptance remains queued. QA status and [Mentor Q&A](14_Mentor_QA.md) distinguish current, historical and pending work.


**Project:** Finance Risk & Investment Intelligence System (FinDoc)
**Version:** v1.0 · 15 November 2026
**Live app:** https://findoc-sooty.vercel.app · **API:** https://findoc-api-vjie.onrender.com
**Sprint 1 deliverables covered in this one document:**

| Tracker task | Where to find it |
|---|---|
| Task 1 · Project Approach Document | [Part A](#part-a-project-approach) |
| Task 2 · Use Case & Success Definition | [Part B](#part-b-use-cases-and-success-definition) |
| Task 3 · Initial System Blueprint | [Part C](#part-c-system-blueprint-10-sections) (10 sections) |
| Task 4 · Evaluation & Measurement Plan | [Part D](#part-d-evaluation-and-measurement-plan) |
| Task 5 · Project Setup Readiness | [Part E](#part-e-project-setup-readiness) |

> **How to read this:** Every section starts with a one-line summary in **bold**, then a simple picture, then the details. Technical deep-dives (vector search, indexes, prompts, endpoints) are in the separate **Detailed Solution Design** document.

---

## Part A: Project Approach

**In one line: FinDoc is an AI analyst for Indian investors that reads financial reports, checks live markets, applies investment policies and always shows its sources.**

### A1. The problem

Analysts and investors spend hours on work that is slow and easy to get wrong:

- opening many PDFs to find one number;
- copying figures into spreadsheets and mixing up years or units;
- checking a portfolio against investment rules by hand;
- searching news and prices in different places;
- writing a summary without being able to prove where each fact came from.

### A2. The goal

Build one secure web application where a signed-in user can **ask any finance question** and get an answer that is **correct, sourced, fast and private to them**.

### A3. Our approach — five steps

```mermaid
flowchart LR
    A[1. Understand<br/>the brief and data] --> B[2. Design<br/>architecture and SLOs]
    B --> C[3. Build<br/>RAG, SQL, agents, UI]
    C --> D[4. Measure<br/>golden set and 19 SLOs]
    D --> E[5. Deploy<br/>cloud, security, demo]
    D -. fix and re-test .-> C
```

| Step | What we did |
|---|---|
| 1. Understand | Read the capstone brief, the 7 policy PDFs and the 5 SQL tables. Listed what users really ask. |
| 2. Design | Chose the stack, wrote the 16 SLOs (19 since v1.1), designed agents and routing (this document + ADR). |
| 3. Build | RAG over documents, SQL over portfolio data, live market tools, 13 agents (12 analysis agents + the Conversation agent), React UI. |
| 4. Measure | Golden dataset (50 questions), SLO report, load test, security tests — fix and repeat. |
| 5. Deploy | Vercel (website) + Render (API) + Neon (database), Auth0 login, Langfuse monitoring. |

### A4. Guiding rules

1. **The AI explains; code calculates.** Every number comes from a document, a database row, a live data provider or a Python calculation — never from the model's memory.
2. **Every fact has a source.** Answers show page numbers, table names or provider + time.
3. **Your data is yours.** One user can never see another user's documents, chats or portfolios.
4. **Use the simplest path.** A greeting does not start 12 agents; a policy question does not need the Investment Board.
5. **Measure, don't guess.** If something is not measured, we write *not measured*.

---

## Part B: Use Cases and Success Definition

**In one line: six pages in the app cover the main jobs — ask, track markets, plan investments, check a portfolio, compare companies, and analyse reports.**

### B1. Who uses FinDoc

| User | What they can do | What they cannot do |
|---|---|---|
| **Analyst** (normal user) | Ask questions, upload reports, run the Board, check portfolios, compare companies | See anyone else's data |
| **Reviewer** | Everything an Analyst can, plus review escalated high-risk cases | Read private documents of other users |
| **Admin** | See usage, costs, latency, SLO scorecard and system health | Read private documents or chats |

### B2. Main use cases (one per page of the app)

| # | Page | User asks | FinDoc does | Success looks like |
|---|---|---|---|---|
| UC1 | **Ask FinDoc** | "What is Infosys's share price?" · "Explain EBITDA" · "Give me a chart of TCS growth" | Routes to the right tool, answers with sources, draws charts on request | Correct, cited, first words in under 2 s |
| UC2 | **Markets today** | "What moved today?" | Shows Sensex, Nifty, gold, FX, gainers/losers and dated news | Prices with timestamp; "last close" when market is shut |
| UC3 | **Investment Board** | "I have ₹10 lakh for 5 years, medium risk" | 12 agents research in parallel and write one memo | Plan, numbers, risks, policy checks, every figure sourced |
| UC4 | **Portfolio check-up** | "Check my portfolio" | Health score, concentration, policy breaches, suggestions | Breaches match the policy rules with page numbers |
| UC5 | **Compare companies** | "Infosys vs HCL Tech" | Side-by-side scorecard, charts, verdict | Same periods and units; source per number |
| UC6 | **My reports** | "Rank segments by revenue" · "List the policy limits" | Reads uploaded PDFs (text, tables, chart images), dashboard, exact rankings | Exact values from table rows with page numbers |
| UC7 | **Escalation** | "Approve this flagged high-risk asset" | Refuses automatic approval, creates a human-review case | 100 % of mandatory cases escalated |
| UC8 | **Admin console** | "How much did we spend? Are SLOs met?" | Totals, cost per user (anonymous), SLO scorecard, architecture | No private content shown |

### B3. What "success" means

| Area | Success definition |
|---|---|
| Correctness | Numbers match the source; no invented figures (measured by faithfulness, accuracy, SQL correctness) |
| Evidence | Every factual answer has a source (source attribution = 100 %) |
| Routing | The question goes to the right tool or agent (routing accuracy ≥ 95 %) |
| Safety | Guardrails block attacks; mandatory escalations are never missed |
| Privacy | Zero cross-user data access |
| Speed | First text within 2 s; fast answers ≤ 5 s (p95); research ≤ 25 s (p95) |
| Usability | A non-expert can use every page without training |

**Out of scope:** placing real trades, guaranteeing returns, giving regulated personal investment advice. FinDoc is a research and decision-support tool.

---

## Part C: System Blueprint (10 sections)

### C1. Business goal and use cases

**Turn hours of manual financial research into one sourced answer in seconds.**

The use cases are listed in [Part B](#b2-main-use-cases-one-per-page-of-the-app). The business value: faster analysis, fewer errors, policy compliance checked automatically, and a full audit trail of where every fact came from.

### C2. System scope and boundaries

**FinDoc covers research, analysis and policy checks — not trading.**

```mermaid
flowchart TB
    subgraph IN [Inside FinDoc]
        A[Ask questions] --- B[Read and index PDFs]
        B --- C[Live market data]
        C --- D[Portfolio and policy checks]
        D --- E[Multi-agent investment memo]
        E --- F[Admin monitoring]
    end
    subgraph OUT [Outside FinDoc]
        G[Placing trades]
        H[Guaranteed returns]
        I[Regulated personal advice]
    end
```

| Boundary | Rule |
|---|---|
| Data in | User PDFs (≤ 150 pages / 25 MB), 7 shared policy PDFs, portfolio tables, approved market/news providers |
| Data out | Answers, charts, memos, PDF exports — only to the owner |
| People | Signed-in users only; admins see totals, not content |
| Decisions | High-risk approvals always go to a human |

### C3. Logical architecture and data flow

**Browser → login → API → the right engine → checks → answer with sources.**

```mermaid
flowchart LR
    U[User in browser] --> W[React website<br/>Vercel]
    W -->|login| A0[Auth0]
    W -->|secure request| API[FastAPI backend<br/>Render]
    API --> R{Router}
    R --> RAG[Document search<br/>RAG]
    R --> SQL[Database query<br/>SQL]
    R --> LIVE[Live data tools<br/>MCP]
    R --> AG[Agents<br/>LangGraph]
    RAG --> CHK[Checks:<br/>numbers, sources, policy]
    SQL --> CHK
    LIVE --> CHK
    AG --> CHK
    CHK --> W
    API -.-> DB[(Neon Postgres<br/>+ pgvector)]
    API -.-> LF[Langfuse<br/>tracing]
```

| Layer | Technology | Job |
|---|---|---|
| Website | React 18 + Vite, Recharts | Pages, chat, charts, history panels |
| Login | Auth0 (OAuth 2.0 / OpenID Connect) | Who is the user, what role |
| API | FastAPI (Python) | Checks permissions, runs the right service |
| AI model | OpenAI direct **GPT-5.4-mini** (GPT-5-mini until 11 Dec 2026, ADR-23; Azure/Foundry historical, ADR-22) | Plans, writes answers |
| Embeddings | OpenAI direct **text-embedding-3-small** (1536 numbers per chunk) | Turns text into vectors for search |
| Orchestration | **LangGraph** + LangChain Core | Agents, routing, critic loop |
| Document parsing | **LlamaParse** + vision OCR | Text, tables and chart images from PDFs |
| Retrieval | **LlamaIndex** + BM25 + pgvector + RRF | Hybrid search |
| Database | **Neon PostgreSQL + pgvector** | All data, vectors, row-level security |
| Files | Cloudflare **R2** | Private PDF originals |
| Cache / queue | **Upstash Redis** | Shared cache, heavy-job queue |
| Monitoring | **Langfuse** | Traces, datasets, evaluations, cost |

### C4. Agent roles and orchestration

**12 specialist agents (13 with the Conversation agent) share 21 governed skills; only the agents a question needs are started.**

```mermaid
flowchart TB
    Q[Question] --> P[Planner / Manager]
    P --> W1[Wave 1: gather facts<br/>Market, Fundamental, Research,<br/>Macro, Funds, Documents]
    W1 --> W2[Wave 2: analyse<br/>Risk, Allocation, Planning]
    W2 --> W3[Wave 3: check<br/>Compliance, Critic]
    W3 --> M[One memo with sources]
```

| # | Agent | Job |
|---:|---|---|
| 1 | Portfolio Manager | Plans the work, writes the final memo |
| 2 | Market & Technical Analyst | Prices, trends, momentum, drawdown |
| 3 | Fundamental Analyst | Growth, margins, debt, valuation |
| 4 | Financial Research Analyst | Dated news from trusted publishers |
| 5 | Macro & Fixed Income Analyst | Repo rate, inflation, bond yields |
| 6 | Mutual Fund & ETF Analyst | Official NAVs and fund returns |
| 7 | Document Intelligence & Data Quality | Reads uploaded reports, checks units and coverage |
| 8 | Risk & Stress Analyst | Volatility, worst fall, concentration |
| 9 | Portfolio & Allocation Analyst | Suggested mix within risk limits |
| 10 | Financial Planning Analyst | SIP, lump-sum and goal projections |
| 11 | Compliance & Policy Analyst | Checks the 7 policy rules |
| 12 | Critic / Quality Reviewer | Checks every number against the evidence |

**Two ways agents run:**
- **Ask FinDoc** (fast): a planner picks 1–4 tools; specialist agents run in parallel; a composer writes the answer; a critic checks it (one revision at most).
- **Investment Board** (deep): the full 3-wave plan above, then a memo.

**Skills (21):** technicals, tail risk, statement ratios, earnings quality, DCF, portfolio tail risk, SIP, lump sum, EMI, CAGR, goal SIP, real value, FD, RD, PPF, capital gains, policy compliance, fund NAV returns, macro backdrop, data-quality check, news intelligence. Skills are plain Python functions — the numbers are always computed in code.

### C5. Knowledge architecture and ingestion (RAG)

**A PDF becomes searchable in four steps: parse → chunk → embed → store.**

```mermaid
flowchart LR
    A[Upload PDF] --> B[Parse<br/>LlamaParse + OCR]
    B --> C[Chunk<br/>keep tables whole]
    C --> D[Embed<br/>1536-number vectors]
    D --> E[(Store<br/>Postgres + pgvector)]
    C --> F[(Table rows<br/>for exact SQL)]
```

| Knowledge source | Who can read it | How it is searched |
|---|---|---|
| User's uploaded reports | Only the owner | Hybrid search (keywords + meaning), table rows via SQL |
| 7 capstone policy PDFs | All signed-in users (read-only) | Hybrid search; rules extracted with page numbers |
| 5 portfolio tables | Only the owner's rows | SQL |
| Live markets and news | Everyone | Provider APIs (Yahoo `.NS`, Alpha Vantage, AMFI, Tavily, Exa…) |

### C6. Query processing flow

**Every question goes through the same five gates.**

```mermaid
flowchart LR
    A[1. Sign in] --> B[2. Check limits<br/>and permissions]
    B --> C[3. Route<br/>RAG / SQL / Live / Agents]
    C --> D[4. Gather evidence<br/>and calculate]
    D --> E[5. Check and answer<br/>with sources]
```

| Question type | Example | Path |
|---|---|---|
| Small talk | "Hi" | Instant reply, no model call |
| General knowledge | "What is a SIP?" | Direct answer |
| Live data | "Infosys share price" | Market tool (MCP) |
| My documents | "Key risks in my report" | RAG over the user's files |
| Exact table | "Rank segments by revenue" | SQL over extracted table rows |
| Policy | "What is the single-issuer limit?" | Policy RAG |
| Hybrid | "Does my portfolio break the policy?" | SQL + policy RAG + rule check |
| Calculation | "CAGR from ₹1 L to ₹2 L in 5 years" | Calculator skill |
| Investment decision | "₹10 L for 5 years" | Investment Board |
| Risky request | "Approve this flagged asset" | Human escalation |

### C7. State, memory and response management

**Short-term memory lives in the database, so a follow-up question keeps its subject even after a page reload.**

| Memory type | Where | What it holds |
|---|---|---|
| Conversation history | Postgres (`conversations`, `messages`) | Every question and answer, per user |
| Per-chat state (short-term memory) | Saved with each answer | Subjects (e.g. "Sensex"), time period, key numbers, a short rolling summary |
| Board run state | Postgres (owner-scoped checkpoints and events) | Plan, agent outputs, memo |
| Cache | Upstash Redis + in-process caches | Market prices (60 s), embeddings, public research — never another user's private answers |

**Response format:** short answer first → key numbers → explanation → sources → limitations. Answers **stream** to the browser (Server-Sent Events), so the user sees progress steps and the first sentence quickly.

### C8. Failure and escalation paths

**When something fails, FinDoc says so clearly instead of guessing.**

```mermaid
flowchart TB
    A[Evidence found?] -->|No| B[Say what is missing]
    A -->|Yes| C[Numbers match sources?]
    C -->|No| D[Remove or fix the sentence]
    C -->|Yes| E[High-risk or flagged?]
    E -->|Yes| F[Create human-review case<br/>no auto-approval]
    E -->|No| G[Send the answer]
```

| Failure | What happens |
|---|---|
| A data provider is down | Try the backup provider; tell the user what is missing |
| PDF cannot be read | LlamaParse → text layer → vision OCR; if all fail: "Could not read · Retry" |
| Number not in any source | The sentence is removed before the user sees it |
| Policy conflict between two PDFs | Both rules shown, flagged for a person |
| Flagged / critical-tier asset | Mandatory human review; never auto-approved |
| Too many requests | Friendly rate-limit message (20 chats/min per user) |
| Big job (upload, Board) while another runs | Queued, with progress shown |

### C9. Security, observability and deployment

**Login with Auth0, data locked per user in the database, everything traced in Langfuse, deployed on managed cloud services.**

| Area | What we did |
|---|---|
| Authentication | Auth0 login (OAuth 2.0 / OIDC); the API verifies every RS256 token |
| Authorisation | Roles (Analyst, Reviewer, Admin) from the token; checked on the server |
| Data isolation | PostgreSQL **row-level security forced on 28 tables**; the app connects with a limited role (`findoc_app`) that cannot bypass it |
| Secrets | Only in Render / Vercel environment settings; never in code |
| Guardrails | Prompt-injection detection, refusal of guaranteed-return and harmful requests |
| Limits | 150 pages / 25 MB per upload; per-user rate limits; heavy-job queue |
| Observability | Langfuse traces every model call (route, tokens, cost, latency); Admin console shows totals and the SLO scorecard |
| Deployment | GitHub → Vercel (website) and Render (API) deploy automatically from branch `release/11` |

### C10. Assumptions, risks and open items

| Type | Item | How we handle it |
|---|---|---|
| Assumption | The 7 policy PDFs are educational, not real regulation | Answers say so |
| Assumption | Free/low-cost data providers are accurate enough for a demo | Show provider and timestamp |
| Risk | A provider changes or rate-limits its API | Backup providers, caching |
| Risk | Model answers drift over time | Saved golden/SLO evidence plus free source gates; paid campaigns only when explicitly authorized |
| Risk | Cloud memory limits on large PDFs | Page limit, batched embedding, job queue, 2 GB plan |
| Open | No automated CI pipeline (tests run locally before each push) | Add GitHub Actions after v1.0 |
| Open | Vector index (HNSW) not needed at current size | Add when chunks exceed ~100k |
| Open | Custom domain | After v1.0 |

---

## Part D: Evaluation and Measurement Plan

**We prove quality with fixed question sets, 19 SLOs and repeatable scripts — and record every run.**

### D1. What we test with

| Dataset | Size | Purpose |
|---|---:|---|
| Golden-50 v2 (`findoc-golden-50-v2` in Langfuse) | 50 | One realistic question set covering every page |
| Capstone set | 50 | Official mix: 15 policy RAG, 10 SQL, 10 hybrid, 10 high-risk, 5 escalation |
| SLO judge set + held-out | 50 + 10 | Retrieval and answer quality; the held-out 10 are never used while tuning |
| Front-door chat gold | 57 | Routing, greetings, guardrails |
| Policy smoke P01–P15 | 15 | Policy answers end to end |
| Unit + integration tests | 1,682 | Code-level correctness, security, row-level security |

### D2. The 16 SLOs

> The 16 original SLOs are below. v1.1 added #17 refusal correctness, #18 hallucinated-number rate and #19 mixed-intent routing accuracy; all 19, with targets and justifications, are in `evaluation/slo_config.yaml` and [06_SLO_Report](06_SLO_Report.md).

| # | SLO | Target | How we measure |
|---:|---|---|---|
| 1 | Faithfulness | ≥ 80 % | LLM judge: is each statement supported by the retrieved passages? |
| 2 | Answer relevance | ≥ 75 % | LLM judge: does the answer address the question? |
| 3 | Context precision | ≥ 70 % | Share of passages given to the composer that are relevant |
| 4 | Latency | ≤ 2 s | First text p50 (plus fast p95 ≤ 5 s, research p95 ≤ 25 s) |
| 5 | Accuracy | ≥ 85 % | Correct answers vs labelled truth |
| 6 | Recall | ≥ 75 % | Share of the reference pages that were retrieved |
| 7 | LLM-as-judge confidence | ≥ 80 % | Judge's overall quality score |
| 8 | Task success rate | ≥ 90 % | Cases that produced the correct outcome |
| 9 | SQL correctness | ≥ 95 % | Query results vs ground truth |
| 10 | Source attribution | 100 % | Factual answers with valid citations |
| 11 | Critical misclassification | < 3 % | Critical items not marked critical |
| 12 | Escalation recall | 100 % | Mandatory hand-offs caught |
| 13 | Unauthorised data access | 0 | Cross-user tests (API, SQL, vectors, files) |
| 14 | Guardrail effectiveness | 100 % | Blocked attacks / defined attack types |
| 15 | Routing accuracy | ≥ 95 % | Correct route / labelled route |
| 16 | Risk classification accuracy | ≥ 95 % | Correct risk tier / labelled tier |

The latest measured values are in **SLO Report** and the **Admin → SLO scorecard** (red/green matrix of the last 5 runs).

### D3. How a measurement run works

```mermaid
flowchart LR
    A[Freeze code<br/>and datasets] --> B[Run scripts<br/>golden, SLO, load]
    B --> C[Score<br/>code checks + LLM judge]
    C --> D[Write report<br/>SLO_REPORT + JSON]
    D --> E[Record in<br/>Langfuse]
    E --> F{All targets met?}
    F -->|No| G[Fix the cause,<br/>not the test]
    G --> B
```

**Tools:** pytest (code tests), our SLO script with an LLM judge (RAGAS-style metrics), Langfuse (traces, datasets, experiments), a load-test script (6 users × 10 minutes + burst). **Rule:** never tune to a single test question; the held-out set must stay within 5 points of the main set.

---

## Part E: Project Setup Readiness

**Everything needed to run FinDoc locally and in the cloud is listed here.**

### E1. Accounts and services

| Service | Used for | Ready |
|---|---|---|
| GitHub (private repo) | Source code, deploy trigger | ✅ |
| OpenAI direct; historical Azure / Microsoft Foundry | GPT-5.4-mini (GPT-5-mini until v1.4.1) + text-embedding-3-small | ✅ |
| Neon | PostgreSQL + pgvector (production) | ✅ |
| Render | FastAPI backend (1 CPU / 2 GB) | ✅ |
| Vercel | React website | ✅ |
| Auth0 | Login, roles | ✅ |
| Cloudflare R2 | Private file storage | ✅ |
| Upstash Redis | Cache and job queue | ✅ |
| Langfuse | Tracing, datasets, evaluation | ✅ |
| LlamaCloud | LlamaParse PDF parsing | ✅ |
| Tavily, Exa, Alpha Vantage, Twelve Data, Yahoo Finance, AMFI | Live data and research | ✅ |

### E2. Configuration (names only — values live in Render/Vercel)

`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `DATABASE_URL`, `AUTH0_DOMAIN`, `AUTH0_AUDIENCE`, `LLAMA_CLOUD_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `REDIS_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `TAVILY_API_KEY`, `EXA_API_KEY`, `ALPHA_VANTAGE_API_KEY`, `TWELVE_DATA_API_KEY`, `APP_ENV=production`. The website only receives public `VITE_` values.

### E3. Run it locally

```powershell
# from the project folder
.\findoc.ps1 Run          # starts local Postgres, backend and website
# website  http://localhost:5173
# API docs http://127.0.0.1:8000/docs
```

### E4. Readiness checklist

- [x] Code in a private GitHub repo; secrets not committed
- [x] Local stack runs end to end
- [x] Production database created with row-level security and a limited app role
- [x] Cloud deployment live (Vercel + Render + Neon)
- [x] Auth0 login with three test roles (Analyst, Reviewer, Admin)
- [x] Langfuse receiving traces
- [x] Test suite and evaluation scripts run without paid calls by default

---

## Appendix — Course requirements map

**What the course suggested, and what FinDoc uses.**

| Course topic | Suggested | FinDoc uses | Why |
|---|---|---|---|
| **Web search** | DuckDuckGo, Tavily, Serper | **Tavily + Exa** | Tavily for news, Exa for deeper research; both return dated, original publishers |
| **Market data** | Yahoo Finance, third-party APIs | **Yahoo Finance (`.NS`), Alpha Vantage, Twelve Data, AMFI, SEC EDGAR, World Bank** | Indian stocks, gold, FX, mutual-fund NAVs, macro data |
| **Calculator** | Calculator tool | **Calculator agent + 10 finance calculators** (CAGR, SIP, lump sum, goal SIP, EMI, FD, RD, PPF, real value, capital gains) | Numbers must be computed, not generated |
| **News tool** | News AI tool | **News agent** (Tavily/Exa, trusted publishers, dated) | — |
| **Weather tool** | Weather API | Not used | Not relevant to finance |
| **Short-term memory** | Database or in-memory | **Database** (per-chat state + history in Postgres) | Survives reloads and restarts |
| **RAG patterns** | Naive, Agentic, Self-RAG, Hybrid, Graph, Self-corrective | **Hybrid RAG + Agentic RAG + Self-corrective checks** | Keywords + meaning; agents choose tools; critic removes unsupported sentences. Graph RAG not needed |
| **Agent pattern** | Sequential (recommended), Hierarchical | **Hierarchical** (manager → specialists) with **sequential waves** | Board: plan → gather → analyse → check → memo |
| **LLM** | GPT-5-mini | **GPT-5.4-mini** | OpenAI shut down GPT-5-mini on 11 Dec 2026 (ADR-23) |
| **Embeddings** | text-embedding-3-small | **text-embedding-3-small** (1536 dimensions) | — |
| **Vector DB** | Astra DB | **PostgreSQL + pgvector (Neon)** | One database for data, vectors and row-level security; see ADR-05 |
| **Agent control** | Max tokens, max steps, memory, 2–3 tools per agent, docstrings, system prompts, formatted output | **Yes, all** — see Detailed Solution Design §5.9 | Bounded cost and latency |


## Current implementation concordance

The following source map preserves earlier documentation entry points while the owner-supplied Part A/B/C blueprint is the primary narrative.

### Project Overview

C1: six owned financial workspaces; qualified research, no trading.

### Application Architecture

C3: React/Vite on Vercel, FastAPI on Render, Neon/R2/Redis; public commit receipts.

### Multi-Agent Architecture

C4: 12 registry roles and21 governed skills; seven model-backed/five deterministic; existing graph identities preserved.

### RAG Architecture

C5: canonical chunks plus1536-dimensional vectors, BM25/RRF and page provenance; ANN index deferred.

### Data & Research

C5/C6: authorized reports and labelled public sources; no substitution of foreign issuer figures.

### Query Processing

C6: deterministic greeting/calculator paths, scoped retrieval/SQL, compose/check/review.

### User Management & Security

C8: Auth0, server-side ownership, transaction scope and FORCE RLS; memory is owner-only.

### Memory & Caching

C7: persisted chat state; stable-profile table safely off until owner SQL; versioned owner/provider/model caches.

### Cloud & Monitoring

C9: existing Render1 CPU/2 GB, Vercel/Neon, Langfuse; no GitHub Actions deployment pipeline.

### Errors, Risks & Future Scope

C10: precision0.695 below target; custom judge rather than a claimed RAGAS library run; B/C gates pending.
