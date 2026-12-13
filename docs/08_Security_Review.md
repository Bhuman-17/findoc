# FinDoc security review (Step 6, 2026-11-12)

> Status 20 Nov 2026 (v1.0.1, `8c0a536`): models are served by the OpenAI API directly (same gpt-5-mini / text-embedding-3-small, 1536-d). The saved quality numbers (15/16 SLOs, context precision 0.695 CLOSE, Golden-50 49/50) were measured on Azure/Foundry with the same models on 15 Nov and were not rerun. Dated sections describe their own dates. Current state: [live verification](reports/08_Live_Verification_20Nov.md), QA status.


Scope: the `release/11` backend (FastAPI on Render), the frontend (Vite on Vercel), Neon, Auth0.
Tools: pip-audit 2.10.1 (locked backend dependencies), npm audit (frontend production
dependencies), bandit (backend and MCP gateway code), and the repository's own isolation and
guardrail tests.

## 1. Results

| Check | Before | After | How it was fixed or accepted |
|---|---|---|---|
| **npm audit** (production deps) | 0 | 0 | Nothing to fix. |
| **pip-audit** | 75 known vulnerabilities in 9 packages | See §2 | Upgraded; python-jose replaced by PyJWT. |
| **bandit**, high severity | 1 (B324, SHA-1) | 0 | The SHA-1 builds content IDs, not a security control. Marked `usedforsecurity=False`; identical output. |
| **bandit**, medium severity | 10 (B608) | 10 accepted | See §3: identifier-only SQL, every value bound as a parameter. |

## 2. Dependency upgrades

| Package | From | To | Note |
|---|---|---|---|
| fastapi | 0.121.0 (pinned) | 0.162.5 | Needed to allow the fixed starlette. |
| starlette | 0.49.3 | 1.10.0 | 10 advisories. Major version: the full backend suite passed, and the local smoke test was run (sign-in, chat stream, upload). |
| pillow | 12.3.0 | 13.0.0 | 40 advisories. |
| pypdf | 6.20.1 | 6.21.4 | 14 advisories. Kept on 6.x; 7.0 is a major version. |
| certifi, nltk, setuptools | — | 2026.10.23, 3.10.4, 84.2.1 | Minor updates. |
| python-jose 3.5.0, ecdsa 0.19.2, rsa, pyasn1 | — | **removed** | Replaced by PyJWT (below). |

**python-jose and ecdsa had no fixed release.** FinDoc only verifies RS256 Auth0 tokens, so the vulnerable ECDSA path was never called. python-jose is barely maintained, though, and PyJWT was already installed. Switching took about 15 lines in `app/services/auth_service.py`:

- `jwt.decode` with `PyJWK(key).key`;
- required claims `sub` and `exp`;
- audience, issuer and algorithm all checked.

The two isolation test files that sign test tokens now use PyJWT, with the same checks.

Re-run pip-audit after each `uv lock`:

```
uv export --frozen --no-dev --no-hashes -o req.txt
uvx pip-audit -r req.txt --no-deps
```

## 3. Accepted bandit findings (B608, low confidence)

| Location | Why it is safe |
|---|---|
| `api/routes.py:124` | Count on the vector table. The table name comes from configuration, is checked as alphanumeric, and is quoted. |
| `db/row_security.py:23-43` | RLS policy DDL. Table names come from the code's own fixed list and are double-quoted; no user input. |
| `services/capstone_service.py:64` | Table and columns from the model registry. The sector filter is a bound `:sector` parameter. The query is then checked by `validate_select_sql` against an allow-list. |
| `services/document_delete_service.py:66` | The vector table name is from configuration. Document IDs are bound `:uid_n` parameters. |
| `services/sql_service.py:199` | Wraps SQL that already passed `validate_select_sql` (SELECT-only, allow-listed tables). It runs in a READ ONLY transaction with a 5 s statement timeout and a 500-row limit. |

## 4. Application controls

| Control | Status | Evidence |
|---|---|---|
| **Authentication** | ✅ | Every data route uses `Depends(get_current_user)`, checked against Auth0 JWKS with RS256, audience, issuer, `exp` and `sub`. Live: `/api/market/history` without a token returns **401**. |
| **Authorisation** | ✅ | Roles come from `<namespace>/roles`. The Admin routes `require_role("Admin")`; Review routes `require_permission("review:write")`. |
| **Another user's data** | ✅ | Every query is filtered by owner. Forced row-level security covers 25 tables (`neon_setup.sql`, checked with `production_guard`: ready). Isolation tests pass: two users, signed tokens, another user's document returns 404. Chat memory: another user's conversation ID starts a new chat (`test_chat_memory`). |
| **CORS** | ✅ | Production allows only `FRONTEND_URL`; development adds localhost. Credentials allowed; methods and headers allow-listed. |
| **Security headers** | ✅ | API responses send: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, CSP with `frame-ancestors 'none'`, and HSTS (production/staging). The CSP `connect-src` now lists the Render API instead of `127.0.0.1` in production (`PUBLIC_API_URL` overrides it). Vercel adds `nosniff`, `DENY`, `Referrer-Policy` and `Permissions-Policy` (`frontend/vercel.json`). |
| **API docs** | ⚠️ | FastAPI's default `/docs` is off (`docs_url=None`). The custom Swagger page `/docs` still exists, behind Auth0 PKCE sign-in; the schema itself has no secrets. Remove it in production if you don't need it (not changed here). |
| **Uploads** | ✅ | Extension allow-list plus a magic-byte check (`%PDF`, PNG, JPEG…). Size limit is 100 MB in the UI and enforced by the API. Files stream to R2 under an owner-scoped key. Ingestion runs one job at a time. |
| **SSRF** | ✅ | Web research only fetches public addresses: `ipaddress.is_global` on every resolved address and on the connected peer (`data/open_web.py`; tests `test_connection_to_private_peer_is_refused`). The market gateway calls fixed provider hosts only. |
| **Markdown in answers** | ✅ | Answers render through `react-markdown` + `remark-gfm` without `rehype-raw`, so raw HTML is not executed. react-markdown's default `urlTransform` drops `javascript:`, `vbscript:` and `data:` links. Links open with `rel="noopener noreferrer"`; source cards use `safeLink` (https/http only). No `dangerouslySetInnerHTML` in the frontend. |
| **Prompt injection** | ✅ | Deterministic patterns block instructions to override rules, reveal prompts or secrets, or run destructive commands, before any retrieval. Text in documents is treated as data. Gold cases block-1, block-2, block-sports, block-recipe and block-guarantee pass live. |
| **Rate limits and budget** | ✅ | Per-user per-minute buckets (`core/rate_limit.py`), at most 4 concurrent chats, and `DAILY_TOKEN_BUDGET` per user with a friendly 429 (`cost_ledger.py`, tests). |
| **Secrets in git** | ✅ | `.env` is git-ignored. The repository secret scan finds only the three known test fixtures. Tokens for load tests go to `.findoc/` (git-ignored). |

## 5. Keys to rotate (names only)
These were used in local development and are in the local `.env`. Rotate each one, then set the new value only in the Render, Vercel, Neon or Auth0 dashboard:

| Group | Keys |
|---|---|
| Azure OpenAI and AI services | `AZURE_OPENAI_API_KEY`, `LLAMA_CLOUD_API_KEY`, `ELEVENLABS_API_KEY`, `HF_TOKEN` |
| Research and market data | `TAVILY_API_KEY`, `EXA_API_KEY`, `ALPHA_VANTAGE_API_KEY`, `TWELVE_DATA_API_KEY`, `SIMFIN_API_KEY` |
| Storage and database | `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `DB_PASSWORD` (Neon `neondb_owner` and `findoc_app`), `REDIS_URL` (contains the password) |
| Observability and email | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `SMTP_PASSWORD` |
| Auth0 | The Management API client secret used by the "FinDoc roles" Action (`M2M_CLIENT_SECRET` in the Action's secrets), and the E2E test-account passwords (`E2E_*_PASSWORD`) |

## 6. Base image
The editor flagged 2 high-severity vulnerabilities in `python:3.12-slim` (operating-system packages).

- Render rebuilds pull the latest slim tag, so rebuild regularly.
- For a pinned, scanned base, use `python:3.12-slim-bookworm@sha256:<digest>` and update the digest monthly.
