# Deployment and operations

One document for hosting, identity and go-live operations. It merges the former `DEPLOYMENT.md`, `AUTH0_SETUP.md` and `GO_LIVE_CHECKLIST.md` (20 Nov 2026). Dated sections keep their original dates; current state is summarised first.

## Current production state (20 Nov 2026)

| Layer | Service | Notes |
|---|---|---|
| Web | Vercel (`findoc-sooty.vercel.app`) | auto-deploys from `release/11` |
| API | Render (`findoc-api-vjie.onrender.com`), 1 CPU / 2 GB | auto-deploys from `release/11`; `/api/live` reports the commit (8c0a536 = v1.0.1) |
| Database | Neon PostgreSQL + pgvector | FORCE row-level security on 29 tables; runtime role `findoc_app` (least privilege); schema SQL is owner-run from [sql/neon_setup.sql](sql/neon_setup.sql) |
| Identity | Auth0 (OIDC, Authorization Code + PKCE, RS256 tokens) | roles Analyst / Reviewer / Admin come from a token claim |
| Models | OpenAI API direct: gpt-5.4-mini (since v1.4.2; gpt-5-mini until its 11 Dec 2026 shutdown), text-embedding-3-small (1536-d) | Azure OpenAI / Microsoft Foundry with the same models until the subscription limit (ADR-22) |
| Cache / queue | Upstash Redis | shared cache and heavy-job queue |
| Files | Cloudflare R2 | private PDF originals |
| Observability | Langfuse Cloud (v4) | traces, prompts, datasets, experiments |

Rate limits: chat 20/min, upload 10/min, Board 6/min per user. Production start-up runs `production_guard` and refuses to start if the runtime role has elevated flags, owns tables, can create objects in `public`, or any private table lacks forced RLS (see [10_Incident_Render_Startup_20Nov](reports/10_Incident_Render_Startup_20Nov.md)). Database changes are made only by the owner by running the generated SQL.

## Deploying FinDoc


FinDoc runs as three services:

- **Backend:** Render. Docker, Starter plan with 512 MB, Singapore. The service is `findoc-api` at `https://findoc-api-vjie.onrender.com`. It deploys automatically on every push to `release/11`.
- **Database:** Neon PostgreSQL with pgvector, through the pooled endpoint.
- **Frontend:** Vercel, project root `frontend`.

Auth0 handles sign-in; see `AUTH0_SETUP.md`. Secrets are entered only in the Render, Vercel, Neon and Auth0 dashboards, never in git.

### Current state (14 Nov 2026, MASTER RUN 3)

- **Live:** `release/11` deploys both services. The release workflow is: build and test on the backup branch
  `wip/master-run-3`, verify everything locally, record the live commit as the rollback point, then push to `release/11` once (§7).
- **Heavy jobs run one at a time** (`MAX_HEAVY_JOBS=1`): reading a report, Investment Board runs, company comparisons and
  portfolio check-ups wait in a first-come line with a position and an estimated wait, and can be cancelled while waiting.
  Chat and Markets today never wait in this line.
- **Memory evidence (local, production settings):** idle about 256 MB; 6 users for 10 minutes plus a burst of 10 across
  chat, Markets, Portfolio, Compare and Board peaked at 376.5 MB (+120 MB), with 0 errors and 0 restarts (`SLO_REPORT.md`).
  Render's plan is 512 MB; one 5-minute outage on 13 Nov followed live report reading plus a Board run before the queue existed.
- **Optional, owner only:** `neon_admin_totals.sql` (§2.4) lets the admin pages show totals across all users.

#### Earlier state (13 Nov 2026)

Done by the owner and verified:

| Step | Result |
|---|---|
| Render Docker Command override cleared (§1.2) | The image's own command runs: one uvicorn worker. `/api/live` → `{"status":"live"}`. |
| Policy ingest in the Render Shell (§2.1): `capstone_setup.py --apply --index-vectors` | All 7 policies `vector_indexed: true`. |
| `neon_setup.sql` run in Neon (§2.2) | All role flags false, `runtime_can_create` false, `forced_rls_tables` 25, `owned_by_runtime` 0. |
| Render switched to `DB_USER=findoc_app` and `APP_ENV=production` (§2.3) | Log shows "FinDoc application tables ready"; service Live. |
| Vercel live at `https://findoc-sooty.vercel.app`; `FRONTEND_URL` and Auth0 URLs set | Sign-in works. |

Fixed on release/11 the same day:

- **Langfuse** stayed off at startup with `'pydantic.v1'`: a Python 3.12 import race in the warm-up thread. `/api/health` now shows `langfuse_initialised`; it is `true` on Render.
- **`/api/health` read "degraded"** under `findoc_app`: a check queried an optional demo table that does not exist on Neon, which aborted every later check. Now `ok`.
- **Investment Board v2** is on by default (`BOARD_V2=1`; set `BOARD_V2=0` on Render to start new runs on the old engine).

### 1. Render (backend)

#### 1.1 What the Docker image already sets
`backend/Dockerfile` sets these defaults. You don't need to add them on Render.

| Setting | Value | Why |
|---|---|---|
| `WEB_CONCURRENCY` | `1` | Two workers ran out of memory on 512 MB. |
| `MCP_SERVER_URL` | `inprocess` | The market-data gateway runs inside the API process, so there is no second process or port. |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `3` / `2` | Small connection pool for Neon's pooled endpoint. |
| `MAX_CONCURRENT_CHATS` | `4` | Extra questions wait up to 20 s; after that the app answers "busy, retrying" and the UI retries. |
| `MAX_CONCURRENT_INGESTIONS` | `1` | Further uploads queue with a plain "waiting" message. |
| `MAX_HEAVY_JOBS` | `1` | One heavy job at a time (report reading, Board, Compare, Portfolio); the rest wait in line with position, wait estimate and Cancel. |
| `BOARD_PRELOAD_FILINGS` / `FILINGS_FETCH_WORKERS` | `0` / `1` | No filings download at startup; one filings download at a time. |
| `CHAT_BUSY_WAIT_S` | `20` | How long a question waits for a chat slot before the "busy, retrying" answer. |
| Start command | `sh -c "exec uvicorn … --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-1}"` | Reads the port and worker count from the platform. |

#### 1.2 Clicks, once
1. **Remove the Docker Command override.** Open Render → `findoc-api` → **Settings → Build & Deploy → Docker Command**, clear the field and save. Do this only after the deploy of the commit "Deployment hardening (Render 512 MB)" shows **Live**. That image starts with one worker by itself.
2. **Check `MCP_SERVER_URL`.** Open **Environment**. If `MCP_SERVER_URL` exists, for example copied as `http://127.0.0.1:8010`, delete it or set it to `inprocess`. Otherwise FX, gold and macro answers fail on Render.
3. **Set `FRONTEND_URL`.** In **Environment**, set it to your Vercel URL, e.g. `https://<your-app>.vercel.app`, with no trailing slash. In production, CORS allows exactly this origin.
4. **Health check.** Under **Settings → Health Check Path**, set `/api/live`.
5. Click **Save, rebuild and deploy**.

#### 1.3 Environment values you keep on Render
The names only are listed here; the values stay in the dashboard.

- `APP_ENV`
- `PORT`
- `PGSSLMODE=require`
- `PGCHANNELBINDING=require`
- `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
- `REDIS_URL`, `REDIS_KEY_PREFIX`
- `FRONTEND_URL`
- `AUTH_MODE=auth0`, `AUTH0_DOMAIN`, `API_AUDIENCE`, `AUTH0_ROLE_NAMESPACE`
- the provider keys from `.env.example`: Azure OpenAI, LlamaCloud, Tavily, R2, Langfuse, Twelve Data, Alpha Vantage, SEC user agent

### 2. Neon (database) and the production role
Do these in order: ingest the policy PDFs (2.1), run the SQL (2.2), then switch to production (2.3). The PDFs must be ingested before the switch, because shared documents need the database owner login.

#### 2.1 Ingest the 7 FRIIS policy PDFs (one-off, while still `APP_ENV=staging` as `neondb_owner`)
1. Open Render → `findoc-api` → **Shell**.
2. Run:
   ```
   cd /app && python scripts/maintenance/capstone_setup.py --apply --index-vectors
   ```
3. Expect JSON listing 7 policies with `"indexed": true`. It uses the Azure embedding key already set on Render.
4. Rerunning the command is safe: the files are hash-checked and nothing is duplicated.

#### 2.2 Run the setup SQL (once, and again after each release that adds tables)
1. Open Neon Console → your project → **SQL Editor**. Choose database **neondb**, role **neondb_owner**.
2. Open `docs/sql/neon_setup.sql` from the repository and paste the whole file.
3. Replace `REPLACE_WITH_A_STRONG_PASSWORD` with a new long random password, at least 24 characters, typed only into the editor.
4. Click **Run**. The last result row must show:
   - every role flag `false`;
   - `runtime_can_create = false`;
   - `forced_rls_tables = 25`;
   - `owned_by_runtime = 0`.
5. What the script does:
   - creates the pgvector extension, all 24 application tables and the vector table, using IF NOT EXISTS;
   - turns on forced row-level security with the app's policies;
   - creates the login `findoc_app`, which has no ownership, cannot run DDL and cannot bypass RLS.
6. I tested it twice in a row on a local PostgreSQL. Both runs succeeded, the app's production guard reported **ready**, and the role was refused when it tried to create a table.

#### 2.3 Switch Render to production
1. In Render → **Environment**, change three values:
   - `DB_USER` → `findoc_app`
   - `DB_PASSWORD` → the password from 2.2
   - `APP_ENV` → `production`
2. Click **Save, rebuild and deploy**.
3. In **Logs**, look for `FinDoc application tables ready`.
   - If you see `FinDoc production startup blocked`, the guard found a gap. Rerun 2.2 and check the result row.
4. Rollback: set `DB_USER`/`DB_PASSWORD` back to `neondb_owner` and `APP_ENV` back to `staging`.

To regenerate the SQL after model changes, run `python scripts/maintenance/generate_neon_setup.py`.
MASTER RUN 3 added no tables (page history uses the existing workspace-artifacts table), so 2.2 does not need to be rerun for it.

#### 2.4 Admin totals across users (optional, once)
The Admin console's question counts, latency, routes and model cost read across all users. Under `findoc_app` row-level
security limits them to the admin's own rows. `docs/sql/neon_admin_totals.sql` adds three owner-run functions that
return **aggregates only** (totals grouped by route and day, users only as a one-way pseudonym, never question text or
single requests). The app uses them automatically once they exist and falls back to its own-rows query otherwise.
1. Neon Console → **SQL Editor**, database **neondb**, role **neondb_owner**.
2. Paste the whole file and click **Run**. No password or edits are needed; rerunning is safe.
3. The three check queries at the end return one row of totals, one latency row and per-route sums.
4. Undo: the `DROP FUNCTION` line in the file's header.

### 3. Vercel (frontend)
1. Go to Vercel → **Add New → Project** and import the GitHub repository.
2. Set **Root Directory** to `frontend`. Vercel detects Vite; `frontend/vercel.json` adds SPA rewrites, asset caching and security headers.
3. Under **Environment Variables**, scope **Production**:
   - `VITE_API_BASE_URL` = `https://findoc-api-vjie.onrender.com` (no trailing slash)
   - `VITE_AUTH_MODE` = `auth0`
   - `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID`, `VITE_AUTH0_AUDIENCE`: your existing values.
   These are public browser values, not secrets. Never add API keys to Vercel.
4. Under **Settings → Git → Production Branch**, set `release/11` until the merge, then `master`.
5. Click **Deploy**.
6. Copy the URL, then:
   - set `FRONTEND_URL` on Render (1.2 step 3);
   - add the URL to Auth0 (`AUTH0_SETUP.md` §1).

### 4. Auth0
Follow `AUTH0_SETUP.md`: live URLs, Google sign-in, the invite-only list and the Analyst default role.

### 5. Go-live order
1. Render shows **Live** with the hardening commit, and `/api/live` returns 200.
2. Remove the Docker Command override (1.2 step 1) and confirm the service is still healthy.
3. Ingest the policy PDFs (2.1), run the SQL (2.2), then switch to production (2.3).
4. Deploy Vercel (3), then set `FRONTEND_URL` and the Auth0 URLs.
5. Send me the Vercel URL. I'll run the go-live check (Step 9) on the live site.

### 6. Custom domain (later)
1. **Vercel:** go to **Settings → Domains → Add**, then create the DNS record Vercel shows.
2. **Render (optional, for the API):** go to **Settings → Custom Domains**, e.g. `api.yourdomain`, then update `VITE_API_BASE_URL` on Vercel.
3. Add the new frontend URL to Auth0 (all four URL fields) and to `FRONTEND_URL` on Render.

### 7. Release and rollback
1. Work lands on `wip/master-run-3` first; each task passes the gates there (backend tests, frontend tests, build).
2. Before a release: merge into `release/11` locally and rerun the gates, golden-50, page tests, the queue test, a short
   load test and a memory check against a local backend started with the Dockerfile's settings.
3. Record the live commit (`git rev-parse origin/release/11`) as the rollback point in `docs/QA_STATUS.md`.
4. Push `release/11` once. Watch Render (**Events**, **Logs**: `FinDoc application tables ready`, no restarts) and Vercel
   (**Deployments**: Ready), then smoke-test: `/api/live`, sign-in, one chat question, every page, one queued Board run, and
   3 users x 3 minutes of chat and Markets.
5. If anything fails: on `release/11` run `git revert --no-edit <rollback commit>..HEAD` and push (no force push).
   Both services redeploy code identical to the rollback point; no database change is involved (no tables were added).

## Auth0 setup for the live FinDoc site


This guide covers four things, in order:

1. The live URLs in your Auth0 application.
2. Google sign-in.
3. An invite-only allow-list. Only emails you list can sign in; everyone else sees "Access by invitation only".
4. A default role for new users.

How FinDoc reads roles:

- The backend reads roles from the token claim `<AUTH0_ROLE_NAMESPACE>/roles`.
- The roles it knows are **Admin**, **Reviewer** and **Analyst**. A user with no role is treated as Analyst.
- The default role in this guide is therefore **Analyst**. The app has no "user" role; Analyst is the standard user.

Keep these values identical in Auth0 and Render:

| Setting | Auth0 Action secret | Render env var | Vercel env var |
|---|---|---|---|
| Role namespace, e.g. `https://findoc.example` | `ROLE_NAMESPACE` | `AUTH0_ROLE_NAMESPACE` | `VITE_AUTH0_ROLE_NAMESPACE` (optional) |
| API audience | — | `API_AUDIENCE` | `VITE_AUTH0_AUDIENCE` |
| Tenant domain | `M2M_DOMAIN` | `AUTH0_DOMAIN` | `VITE_AUTH0_DOMAIN` |

### 1. Application URLs
1. Go to Auth0 Dashboard → **Applications → Applications** and open your FinDoc single-page application.
2. On the **Settings** tab, scroll to **Application URIs** and add the Vercel URL to four fields. Keep `http://localhost:5173` while you still test locally:
   - **Allowed Callback URLs:** `https://<your-app>.vercel.app, http://localhost:5173`
   - **Allowed Logout URLs:** the same two URLs.
   - **Allowed Web Origins:** the same two URLs.
   - **Allowed Origins (CORS):** the same two URLs.
3. Click **Save Changes**.
4. If you add a custom domain later, add it to the same four fields.

### 2. Google sign-in
1. Go to **Authentication → Social** and open **google-oauth2**. Create it if it isn't there.
2. Use your own Google OAuth client ID and secret (Google Cloud Console → APIs & Services → Credentials). Auth0's development keys are for testing only.
3. Open the **Applications** tab and switch on your FinDoc application.
4. Click **Save**.

### 3. Create the Analyst role and a Management API client
1. Go to **User Management → Roles** and click **Create Role**. Set Name to `Analyst` and Description to `Standard FinDoc user`, then click **Create**.
2. Copy the **Role ID** from the role's page (it starts with `rol_`).
3. Go to **Applications → Applications**, click **Create Application**, choose **Machine to Machine Applications**, name it `FinDoc role assigner` and click **Create**.
4. When asked for an API, choose **Auth0 Management API** and tick exactly two permissions, then click **Authorize**:
   - `read:users`
   - `create:role_members` (lets it assign a role to a user)
5. On its **Settings** tab, copy the **Domain**, **Client ID** and **Client Secret**. You'll paste them into Action secrets below; never put them anywhere else.

### 4. Action A: invite-only allow-list
1. Go to **Actions → Library → Create Action → Build from scratch**.
2. Name it `FinDoc invite only`, choose trigger **Login / Post Login** and runtime **Node 22** (or the newest offered), then click **Create**.
3. Replace the code with:

```js
/**
 * FinDoc: only invited emails may sign in. Edit the ALLOWED_EMAILS secret to invite people
 * (comma-separated). ALLOWED_DOMAINS (optional) admits a whole domain, e.g. "mycompany.com".
 */
exports.onExecutePostLogin = async (event, api) => {
  const list = (value) => String(value || '').split(',').map(s => s.trim().toLowerCase()).filter(Boolean);
  const emails = list(event.secrets.ALLOWED_EMAILS);
  const domains = list(event.secrets.ALLOWED_DOMAINS);
  const email = String(event.user.email || '').toLowerCase();
  const invited = !!email && (emails.includes(email) || domains.some(d => email.endsWith('@' + d)));
  // Password (database) sign-ups must prove the address first; Google accounts are already verified.
  const requireVerified = String(event.secrets.REQUIRE_VERIFIED_EMAIL || 'true') === 'true';
  const isDatabase = event.connection && event.connection.strategy === 'auth0';
  if (!invited || (requireVerified && isDatabase && !event.user.email_verified)) {
    api.access.deny('Access by invitation only');
  }
};
```

4. In the left panel click the **key icon (Secrets)** and add:
   - `ALLOWED_EMAILS`: e.g. `test@yourdomain.com, user@yourdomain.com, admin@yourdomain.com, new.person@findoc.test`
   - `ALLOWED_DOMAINS`: leave empty unless you want a whole domain.
   - `REQUIRE_VERIFIED_EMAIL`: `true`. Set it to `false` only if your test password accounts are unverified and you accept that risk.
5. Click **Deploy**.

To invite someone later, open this Action, edit `ALLOWED_EMAILS` and click **Deploy** again.

### 5. Action B: default role and role claim
1. Go to **Actions → Library → Create Action → Build from scratch**, name it `FinDoc roles`, trigger **Login / Post Login**, and click **Create**.
2. In the left panel click the **box icon (Dependencies)** → **Add Dependency**: name `auth0`, version `4.10.0` (any 4.x).
3. Replace the code with:

```js
/**
 * FinDoc: give first-time users the Analyst role, then put the user's roles into the tokens
 * under <ROLE_NAMESPACE>/roles (the claim the FinDoc API reads). Existing roles are never changed.
 */
const { ManagementClient } = require('auth0');

exports.onExecutePostLogin = async (event, api) => {
  const ns = String(event.secrets.ROLE_NAMESPACE || '').replace(/\/+$/, '');
  if (!ns) return;                                    // misconfigured: the API treats the user as Analyst
  let roles = (event.authorization && event.authorization.roles) || [];
  if (roles.length === 0 && event.secrets.DEFAULT_ROLE_ID) {
    try {
      const mgmt = new ManagementClient({
        domain: event.secrets.M2M_DOMAIN,
        clientId: event.secrets.M2M_CLIENT_ID,
        clientSecret: event.secrets.M2M_CLIENT_SECRET,
      });
      await mgmt.users.assignRoles({ id: event.user.user_id }, { roles: [event.secrets.DEFAULT_ROLE_ID] });
      roles = [event.secrets.DEFAULT_ROLE_NAME || 'Analyst'];
    } catch (err) {
      console.log('FinDoc default role not assigned:', err && err.message);   // login still works as Analyst
    }
  }
  api.idToken.setCustomClaim(`${ns}/roles`, roles);
  api.accessToken.setCustomClaim(`${ns}/roles`, roles);
};
```

4. Add these **Secrets**:
   - `ROLE_NAMESPACE`: exactly your `AUTH0_ROLE_NAMESPACE` value, with no trailing `/roles`.
   - `DEFAULT_ROLE_ID`: the `rol_...` ID from step 3.
   - `DEFAULT_ROLE_NAME`: `Analyst`.
   - `M2M_DOMAIN`, `M2M_CLIENT_ID`, `M2M_CLIENT_SECRET`: from the `FinDoc role assigner` application.
5. Click **Deploy**.
6. If you already have an older Action that sets role claims, remove it from the flow in the next step so only this one sets them.

### 6. Put both Actions in the Login flow
1. Go to **Actions → Triggers → post-login**.
2. Drag **FinDoc invite only** into the flow first, then **FinDoc roles** after it.
3. Click **Apply**.

### 7. Give Reviewer and Admin roles
1. Go to **User Management → Users**, open the user, and choose **Roles → Assign Roles**.
2. Pick `Reviewer` or `Admin`. Create these roles once, the same way as Analyst, if they don't exist yet.
3. The user signs out and back in so the new role reaches the token.

### 8. Check it works
| Test | Expected |
|---|---|
| Sign in with a new Gmail address that is in `ALLOWED_EMAILS` | Sign-in works; Account shows **Analyst**; Auth0 → Users shows the Analyst role. |
| Sign in with a Gmail address that is not in the list | Auth0 shows **Access by invitation only**. |
| Sign in as `admin@` | The Admin page is visible. |
| Sign in as `user@` | The Review queue is visible. |

Note: role changes reach the app only on the next sign-in, because roles are read from the token.

## FinDoc go-live checklist


Live as of **14 Nov 2026, 02:15 UTC**: commit `afcabbb` on `release/11`, deployed once. Rollback point: `302515b`.
**Feature freeze is in effect.** Only fixes for defects found in the live app are allowed until the owner approves the
merge to `master` and the v1.0 tag. Nothing has been merged to `master`.

### Service

| Check | Result | Evidence |
|---|---|---|
| API live: https://findoc-api-vjie.onrender.com/api/live | ✅ 200; never failed during deploy or smoke (36/36 checks) | QA_STATUS checkpoint 14 Nov |
| API health: database, pgvector, RAG, Auth0, Langfuse | ✅ `status: ok`, `ready: true`, `langfuse_initialised: true` | `/api/health` |
| Frontend: https://findoc-sooty.vercel.app serves the new build | ✅ new bundle (Compare history UI present) | live smoke |
| Runtime role `findoc_app`, forced row-level security | ✅ unchanged (no new tables in this release) | DEPLOYMENT.md §2 |
| Heavy jobs one at a time on 512 MB | ✅ Board run + Portfolio check-up: Portfolio waited "2nd in line", then completed | live smoke, `FinDoc-screens/live-smoke` |
| No restarts during the smoke | ✅ none seen; the HDFC vs ICICI comparison finished across a client connection reset | live smoke, Task 8 |

### Pages (live, test account)

| Page | Result |
|---|---|
| Sign-in (Auth0) | ✅ |
| Ask FinDoc | ✅ opens; "What is USD to INR today?" → ₹94.03 with source, 0.3 s |
| Markets today | ✅ opens with cards; 3 users x 3 min with chat: Markets p95 0.9 s |
| Compare companies | ✅ opens; 3 demo comparisons saved (TCS vs Infosys, HDFC Bank vs ICICI Bank, Maruti Suzuki vs Tata Motors) |
| Portfolio check-up | ✅ opens; 3 sample portfolios saved by name (Beginner 51, IT-heavy 40, Balanced 76) |
| Investment Board | ✅ opens; one queued run completed (`limited`) |
| My reports | ✅ 7 policies + 2 small company reports (Tata Consumer Q1 FY27, Q2 FY26) |

### Quality (local, production settings, final code)

| Gate | Result |
|---|---|
| Backend tests | ✅ 1567 passed |
| Frontend tests and production build | ✅ |
| Golden-50 | ✅ 47/50 (target ≥ 45); fails: M10, F02 latency, Q02 route |
| Page tests | ✅ 11/11 (after fixing Kotak vs Axis naming) |
| SLOs | 11/16 pass; faithfulness, context precision/recall, judge confidence and first-text latency still below target (`SLO_REPORT.md`) |
| Load: 6 users x 10 min + burst of 10 | ✅ 0 errors, 0 restarts, peak +120 MB over idle |

### Owner actions before v1.0

1. Read `SLO_REPORT.md` and the yellow rows in `FinalProgressTracker_revised_updated.xlsx`.
2. Optional: run `neon_admin_totals.sql` in Neon (aggregates only) so the Admin console shows totals across users.
3. Decide the Render plan (512 MB or 2 GB): a long mixed local session reached 435–492 MB (one 621 MB spike before a fix).
4. Rotate the keys that were exposed earlier.
5. After a clean-run period, approve the merge to `master` and the v1.0 tag.
