# Incident: Render API did not deploy (20 November 2026)

| | |
|---|---|
| Impact | Six pushes to `release/11` after `e857c2a` (v1.0) never reached the API. Vercel deployed the new web build each time; the API stayed on v1.0. Users saw no outage (the new web only called endpoints that exist in v1.0), but every backend fix was offline-only until the incident was fixed. |
| Duration | roughly 08:30 → 11:18 IST |
| Severity | P1 (release blocked) |
| Fix | commit `6a61324`, deployed with `8c0a536` (tag v1.0.1) |

## What happened

1. Earlier that morning the owner ran the generated SQL (`sql/neon_setup.sql`) on Neon. It created the new long-term memory table `findoc_user_memory` with its row-level security policy `findoc_fence`.
2. On every start, the production API runs `production_guard.report` (`backend/app/db/production_guard.py`). It refuses to start unless the runtime role is least-privileged, every private table has FORCE RLS, and each table's fence only allows the maintenance escape (`findoc.system` setting) together with real owner privileges (`pg_has_role(...)`).
3. The memory table's fence is deliberately stricter: private memory has **no maintenance escape at all** (its system clause is `FALSE`, added in `8f2e909`). The guard only recognised fences containing `pg_has_role`, so it counted the memory table as "not gated" and raised
   `RuntimeError('Production database privileges are not ready: maintenance_scope_requires_database_owner_privileges')`.
4. Render showed "Exited with status 3" for each deploy and kept serving the previous container, so `/api/live` kept reporting `e857c2a`.

## How it was found

- `/api/live` still reported `e857c2a` two hours after the pushes, while Vercel had updated; nothing on Render's status page.
- Build inputs (Dockerfile, `pyproject.toml`, `uv.lock`) had not changed and the import/ASGI start-up gates passed locally, so the build was not the cause.
- The owner shared the Render start-up log with the exact `RuntimeError`. The cause was then **reproduced offline** with a test connection shaped like production (29 tables, the memory fence with `FALSE`): the guard failed before the fix and passes after it (`backend/tests/unit/test_production_database_guard.py`).

## The fix (strict guard kept)

A fence is now "maintenance-safe" if its maintenance escape requires owner privileges **or if it has no maintenance escape at all**:

```python
def _maintenance_safe(expr):
    expr = str(expr or '')
    return 'pg_has_role' in expr or 'findoc.system' not in expr
```

Still blocked at start-up: a fence that honours `findoc.system` without `pg_has_role`, elevated role flags, owner privileges on tables, CREATE on `public`, or any private table without FORCE RLS. No Render, Neon or Auth0 setting was changed; no environment variable was involved.

## Lessons

- **Check the deployed commit after every push** (`/api/live` → `commit`), not just the Vercel build. This is now a step in the release checklist.
- A security guard needs a regression test for **every new policy shape** the owner's SQL can create; the production-shaped test now covers the memory table.
- A stricter-than-expected policy must not be treated like a weaker one. The guard's job is "no ungated escape", which is what it now checks.
- v1.1: tighten the condition further by parsing the policy expression instead of substring checks (see [11_Known_Limitations_and_Roadmap](../11_Known_Limitations_and_Roadmap.md)).
