# FinDoc — Architecture Decision Records (ADR)

> **Implementation and evidence: 20 November 2026.** Production uses OpenAI direct with `gpt-5.4-mini` (since v1.4.2; `gpt-5-mini` until its 11 Dec 2026 shutdown) and `text-embedding-3-small` (1536 dimensions). Saved quality campaigns were measured through Azure OpenAI/Foundry: **15/16 SLOs**, precision **0.695**, target **0.70**, **CLOSE (below target)** (the 16 SLOs of 15 Nov; since v1.1 there are **19 SLOs** and the current scorecard shows **15/19 met**, see [06](06_SLO_Report.md)); faithfulness **0.830**, relevance **0.953**, recall **0.850**, judge **0.891**, first-text p50 **0.09 s**, golden **49/50**, policy **15/15**, front-door **56/57**, attribution **100%**. They were not rerun on OpenAI direct. Current source: **1,983 backend tests / zero failures**, QA **10/10**, frontend **35/35** and build; current live smoke is separate evidence. Memory source extensions pass; long-term memory awaits owner-run SQL, and C acceptance remains queued. QA status and [Mentor Q&A](14_Mentor_QA.md) distinguish current, historical and pending work.


**Project:** Finance Risk & Investment Intelligence System (FinDoc) · **Version:** v1.0 · 15 November 2026
**Tracker:** Sprint 2 · Task 7

> **What is an ADR?** A short record of an important design choice: **what we chose, why, what else we considered, and what it costs us.** The blueprint explains *how* FinDoc works; this file explains *why*.

**Status key:** ✅ Accepted (in production) · 🔁 Superseded · ⏳ Open (decided later)

## Summary

| ID | Decision | Status |
|---|---|---|
| ADR-01 | Historical Azure OpenAI GPT-5-mini; superseded by ADR-22 | Historical |
| ADR-23 | GPT-5-mini to GPT-5.4-mini (OpenAI shutdown, 11 Dec 2026) | Accepted |
| ADR-02 | text-embedding-3-small (1536 dimensions) for embeddings | ✅ |
| ADR-03 | LangGraph for agents: planner → specialists → critic, and a 3-wave Investment Board | ✅ |
| ADR-04 | LangChain Core for tool-calling and tracing hooks (not full LCEL chains) | ✅ |
| ADR-05 | PostgreSQL + pgvector on Neon (instead of Astra DB) | ✅ |
| ADR-06 | Hybrid retrieval: BM25 + vector + Reciprocal Rank Fusion | ✅ |
| ADR-07 | LlamaParse first, then text layer, then vision OCR | ✅ |
| ADR-08 | Report tables stored as rows; guarded NL2SQL over them | ✅ |
| ADR-09 | Numbers and policy rules computed in code, not by the model | ✅ |
| ADR-10 | Auth0 login + role-based access | ✅ |
| ADR-11 | Forced row-level security + least-privilege database role | ✅ |
| ADR-12 | Hosting: Vercel + Render + Neon + R2 + Upstash | ✅ |
| ADR-13 | Redis cache and a heavy-job queue (one job at a time) | ✅ |
| ADR-14 | Langfuse for observability; own LLM judge for SLO scoring | ✅ |
| ADR-15 | Streaming answers; latency SLO measured as time to first text | ✅ |
| ADR-16 | Tavily + Exa for web research | ✅ |
| ADR-17 | Short-term memory stored in the database | ✅ |
| ADR-18 | Upload limit 150 pages / 25 MB | ✅ |
| ADR-19 | LLM reranker evaluated and switched off | ✅ |
| ADR-20 | CI/CD: auto-deploy from `release/11`, tests run before push | ✅ / ⏳ CI |
| ADR-21 | Vector index (HNSW) deferred until data grows | ⏳ |

---

### ADR-01 · Historical Azure OpenAI GPT-5-mini (superseded by ADR-22)
- **Context:** We need one model for routing, writing answers, agent notes and judging.
- **Decision:** Use GPT-5-mini through Azure OpenAI (Microsoft Foundry), with `reasoning_effort=low` for chat and capped output (e.g. 3,000 tokens for Board agents).
- **Alternatives:** GPT-4o (slower, costlier), open-source models (hosting effort, weaker tool-calling).
- **Consequences:** Low cost (≈ $0.25 / $2 per million input/output tokens; ₹19 for the first 226 answers). GPT-5 models don't accept `temperature`, so determinism comes from code (ADR-09), not sampling settings.

### ADR-02 · text-embedding-3-small for embeddings
- **Decision:** 1536-dimension embeddings from Azure, cached so unchanged text is never embedded twice.
- **Alternatives:** text-embedding-3-large (3072-d: more storage and cost for little gain on short financial passages).
- **Consequences:** Small vectors, fast search, cheap ingestion; embeddings are inserted in batches of 64 to keep memory low.

### ADR-03 · LangGraph for agents
- **Context:** Some questions need one tool; investment decisions need many specialists working in the right order.
- **Decision:** Two LangGraph graphs:
  - **Ask FinDoc research graph:** `dispatch` (supervisor) → specialist agents in parallel (LangGraph `Send`) → `collect` → `compose` → `critic` → optional single `revise`.
  - **Investment Board v2:** `plan` → `gather` (wave 1) → `analyse` (wave 2) → `check` (wave 3) → `memo`, with a `stopped` exit for limits.
- **Pattern:** **Hierarchical** (a manager/supervisor delegates to specialists) with **sequential waves** and a **self-correcting critic loop** (Plan → Act → Check → Revise once).
- **Alternatives:** CrewAI (role-based crews, less control over state and checkpoints), AutoGen, plain Python.
- **Consequences:** Clear, testable steps; agents only run when needed; one revision maximum keeps cost and latency bounded.

### ADR-04 · LangChain Core for tool-calling
- **Decision:** Use LangChain's `AzureChatOpenAI` + `bind_tools` for the front-door router (Pydantic tool schemas whose docstrings are the tool descriptions) and the Langfuse LangChain callback for tracing.
- **Alternatives:** Full LCEL chains everywhere.
- **Consequences:** We use LangChain where it reduces code (tool-calling, tracing) and plain Python where a chain adds nothing. Application code validates every tool call the model makes.

### ADR-05 · PostgreSQL + pgvector on Neon (not Astra DB)
- **Context:** The course suggested Astra DB. FinDoc also needs relational data (portfolios, chats, users) and strict per-user isolation.
- **Decision:** One Neon PostgreSQL database with the pgvector extension for vectors.
- **Alternatives:** Astra DB (a second database to secure and sync), Pinecone, Chroma.
- **Consequences:** Vectors, documents and portfolio rows live together, so **one row-level security policy protects everything**; SQL joins between vectors and documents are possible; one backup.

### ADR-06 · Hybrid retrieval (BM25 + vector + RRF)
- **Context:** Financial questions mix exact terms ("CET1", "Rs 5,000 crore") and meaning ("how much cash must we keep?").
- **Decision:** Run BM25 keyword search and pgvector cosine search, merge with **Reciprocal Rank Fusion** (score = Σ weight / (60 + rank)), expand the query with financial synonyms, remove near-duplicates, keep the top 6 passages plus their neighbours.
- **Alternatives:** Vector-only (misses exact terms), keyword-only (misses meaning).
- **Consequences:** Recall rose to 83–88 % and precision to above 70 % in the SLO runs.

### ADR-07 · LlamaParse first, then fallbacks
- **Decision:** LlamaParse (agentic mode) turns PDFs into Markdown with tables; pages it misses come from the PDF text layer; scanned pages go to vision OCR (Tesseract as a second choice); chart images are read by the vision model and marked "read from image". Every document records which parser was used.
- **Consequences:** Tables stay intact; nothing fails silently; the admin can see if a fallback happened.

### ADR-08 · Report tables stored as rows
- **Context:** "Rank the segments by revenue" needs exact numbers, not similar text.
- **Decision:** Tables extracted from uploaded reports are also saved as rows (`findoc_document_table_rows`) and queried by a **guarded NL2SQL** service: read-only, parameterised, allow-listed columns, row limit, statement timeout, row-level security.
- **Consequences:** Ranking, totals and growth answers are exact and marked "EXACT · calculated from table rows" with the page number.

### ADR-09 · Numbers and rules in code
- **Decision:** All arithmetic (CAGR, SIP, ratios, risk scores, concentration) runs in Python skills; policy limits are configured values that a resolver verifies against the policy text at run time (pages found by content, conflicts flagged). The critic removes any sentence whose number is not in a source.
- **Consequences:** Repeatable answers (determinism) and no invented figures.

### ADR-10 · Auth0 + role-based access
- **Decision:** Auth0 Universal Login (OAuth 2.0 / OpenID Connect, PKCE in the browser). The API verifies the RS256 token on every request and reads roles (Analyst, Reviewer, Admin) from a namespaced claim.
- **Alternatives:** Own user database (password storage and security burden).
- **Consequences:** No passwords in our system; roles are enforced on the server, not just hidden in the UI.

### ADR-11 · Forced row-level security + least-privilege role
- **Decision:** `FORCE ROW LEVEL SECURITY` on 28 tables; each request sets the user's identity inside its transaction; the app connects as `findoc_app`, which owns nothing and cannot bypass policies. Admin totals come from aggregate-only `SECURITY DEFINER` functions.
- **Consequences:** Even a bug in application code cannot return another user's rows. Tested: 0 unauthorised access.

### ADR-12 · Hosting
- **Decision:** Vercel (website), Render (FastAPI, 1 CPU / 2 GB), Neon (Postgres + pgvector), Cloudflare R2 (files), Upstash Redis, Azure OpenAI, Langfuse Cloud.
- **Alternatives:** Azure Container Apps (more setup), GitHub Pages (static only and needs a public repo or paid plan — cannot run the API).
- **Consequences:** Managed services, automatic HTTPS, push-to-deploy. Render's 512 MB plan was too small for large PDFs, so we moved to 2 GB.

### ADR-13 · Redis cache and heavy-job queue
- **Decision:** Upstash Redis (TLS) caches public data and owner-scoped results; heavy jobs (report reading, Board, Compare, Portfolio) run through a queue one at a time.
- **Consequences:** No memory crashes under load (load test: 0 errors, +84 MB peak); users see "queued" instead of a failure.

### ADR-14 · Langfuse + own LLM judge
- **Decision:** Langfuse records every model call (prompt, route, tokens, cost, latency), stores datasets (`findoc-golden-50-v2`) and experiment runs. SLO quality metrics (faithfulness, relevance, precision, recall, judge confidence) are scored by our own script with an LLM judge on the configured chat model (GPT-5-mini until v1.4.1, GPT-5.4-mini from v1.4.2), using RAGAS-style definitions.
- **Alternatives:** RAGAS library at run time (installed for offline experiments only), Promptfoo (used earlier for prompt regression).
- **Consequences:** Every number in the SLO report traces back to a dataset, a run id and a cost.

### ADR-15 · Streaming and the latency SLO
- **Context:** The brief says latency ≤ 2 s, but a sourced research answer with live data cannot finish in 2 s.
- **Decision:** Stream answers with Server-Sent Events. SLO 4 is measured as **time to first text ≤ 2 s (p50)**, plus fast answers ≤ 5 s (p95) and research answers ≤ 25 s (p95).
- **Consequences:** Users see progress immediately; the three numbers are reported honestly.

### ADR-16 · Tavily + Exa for research
- **Decision:** Tavily for news and current events, Exa for deeper company research; results keep the original publisher and date.
- **Consequences:** Two providers give a fallback; news answers are always dated.

### ADR-17 · Short-term memory in the database
- **Decision:** Each answer saves a small chat state (subjects, period, key numbers, rolling summary ≤ 600 characters) with the message in Postgres.
- **Alternatives:** In-memory only (lost on restart or on a second server).
- **Consequences:** Follow-ups like "and over 6 months?" work after a reload; the state is protected by row-level security.

### ADR-18 · Upload limit
- **Decision:** PDFs up to 150 pages / 25 MB.
- **Consequences:** A 384-page report once crashed the server; the limit plus batched embedding prevents this.

### ADR-19 · LLM reranker switched off
- **Decision:** A GPT reranker was built and measured; precision fell and judge latency doubled, so it stays off. Precision was improved instead with a relevance cutoff, de-duplication and a smaller top-k.

### ADR-20 · CI/CD
- **Decision:** Pushing to `release/11` triggers automatic builds on Vercel and Render. Before each push, all gates run locally: unit/integration tests, row-level-security probe, golden-50, policy smoke, load test.
- **Open:** A GitHub Actions pipeline to run the free tests on every push (after v1.0).

### ADR-21 · Vector index deferred
- **Context:** pgvector supports **HNSW** and **IVFFlat** indexes for approximate search.
- **Decision:** At today's size (a few thousand chunks) an exact scan is fast and 100 % accurate, so no vector index yet. Add an **HNSW index with `vector_cosine_ops`** when chunks pass about 100,000.


## Architecture Decisions: current provider and hosting

### ADR-22 · Azure to OpenAI direct

- **Status:** accepted, 20 November 2026; owner-reported institute Azure subscription limit exhausted.
- **Decision:** production `LLM_PROVIDER=openai`; retain `gpt-5-mini`, `text-embedding-3-small` and1536 dimensions. No existing-document re-embedding. Azure constructors remain behind the shared compatibility factory.
- **Control:** `OPENAI_LLM_MODEL` is the direct LLM model setting. Current provider clients, SDK/LangChain/LlamaIndex adapters and provider/model cache namespaces use the same settings. GPT-5 request options omit unsupported sampling and legacy token fields.
- **Evidence:** one authorized repaired SIP follow-up, existing-document page citation and Board memo succeeded through the direct provider; zero-generation Render model-list check passed. Saved SLO/golden metrics remain Azure measurements; no fresh paid campaign is implied.
- **Operations:** greetings are a zero-model route. Paid background judging/health probes stay off; news explanations stay ON with a900-second cap/cache. Keys remain host secrets; diagnostics expose environment names/classes only.
- **Next:** evaluate GPT-5.4 mini in v1.1 with a separately approved quality/cost campaign; no model change now.

### ADR-23 · GPT-5-mini to GPT-5.4-mini

- **Status:** accepted, 13 December 2026 (v1.4.2). OpenAI shut down `gpt-5-mini` on 11 Dec 2026.
- **Decision:** chat, Board, judge and extraction use `gpt-5.4-mini` (`OPENAI_LLM_MODEL`; code default and `.env.example` updated). Embeddings stay `text-embedding-3-small`/1536, so no document is re-embedded.
- **Parameters:** gpt-5.4-mini accepts `reasoning_effort` none/low/medium/high/xhigh (not `minimal`), `max_completion_tokens`, streaming with usage, tool calling and JSON output. OpenAI mode sends `reasoning_effort=low` on every call without tools (`none` with tools, below) and never sends `temperature`/`top_p`/`max_tokens` (`normalize_chat_options`); regression test `test_v142_model_migration.py`.
- **Found in the paid check:** gpt-5.4-mini rejects function tools combined with `reasoning_effort` on Chat Completions unless the effort is `none` (HTTP 400, `param: reasoning_effort`); gpt-5-mini accepted `low`. The front-door router (LangChain `bind_tools`) therefore sends `reasoning_effort=none` (`model_provider.tool_call_options`); all other calls keep `low`. Without this, every planned question failed as `invalid_request` once the model variable was switched.
- **Cost:** list price USD 0.75 input / 4.50 output per 1M tokens (gpt-5-mini: 0.25 / 2.00), the new cost-ledger defaults. Per-question cost rises about 2.3-3x; token counts, not cost, drive the daily budget.
- **Evidence:** SLO re-run on gpt-5.4-mini recorded in [07_Evaluation_and_Langfuse.md](07_Evaluation_and_Langfuse.md); prompts and thresholds unchanged.

### ADR-12 implementation note · Vercel chosen

The live SPA runs on Vercel. GitHub Pages is not used. Render hosts FastAPI, Neon hosts PostgreSQL/pgvector, and existing branch integrations deploy `release/11`; there is no GitHub Actions CI pipeline. This hosting choice is distinct from the historical Azure/Foundry model integration.

## Decisions Still Open

- Owner-run memory setup and B live acceptance; spreadsheet/image provenance and C acceptance.
- HNSW/IVFFlat migration: deferred; no ANN DDL is configured in the committed schema.
- Fresh paid load/golden/RAGAS/judge campaigns: skipped for this USD1-limited task, not falsely marked rerun.
- Current coverage percentage and Ruff/Pylint gates: not measured/configured; do not invent results.
