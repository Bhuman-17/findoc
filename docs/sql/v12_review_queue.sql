-- v1.2 shared review queue (28 Nov 2026). Run once on Neon as the table OWNER (the role that ran neon_setup.sql).
-- Effect: Reviewer/Admin requests may SELECT and UPDATE every row of findoc_handoffs; nothing else changes.
--   * The API sets findoc.review = 'on' only inside GET/PATCH /api/handoffs, after checking the Auth0 token's
--     review:write permission (Reviewer or Admin role) server-side. Every other request sends 'off'.
--   * INSERT and DELETE stay owner-only (two restrictive policies below), so the flag cannot create or remove cases.
--   * All other tables are untouched. The fence keeps its pg_has_role maintenance gate (production guard stays ready).
-- Safe order: the API code works before and after this SQL (before it, reviewers see only their own cases).
-- Note: re-running neon_setup.sql later restores the owner-only fence; run this file again afterwards.

BEGIN;

DROP POLICY IF EXISTS findoc_fence ON "public"."findoc_handoffs";
CREATE POLICY findoc_fence ON "public"."findoc_handoffs" AS RESTRICTIVE
  USING (
    (COALESCE(current_setting('findoc.system',true),'off')='on' AND pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid='"public"."findoc_handoffs"'::regclass), 'USAGE'))
    OR (user_sub=NULLIF(current_setting('findoc.subject',true),''))
    OR (COALESCE(current_setting('findoc.review',true),'off')='on'))
  WITH CHECK (
    (COALESCE(current_setting('findoc.system',true),'off')='on' AND pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid='"public"."findoc_handoffs"'::regclass), 'USAGE'))
    OR (user_sub=NULLIF(current_setting('findoc.subject',true),''))
    OR (COALESCE(current_setting('findoc.review',true),'off')='on'));

-- The review flag never allows INSERT or DELETE of another user's case.
DROP POLICY IF EXISTS findoc_review_no_insert ON "public"."findoc_handoffs";
CREATE POLICY findoc_review_no_insert ON "public"."findoc_handoffs" AS RESTRICTIVE FOR INSERT
  WITH CHECK (
    (COALESCE(current_setting('findoc.system',true),'off')='on' AND pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid='"public"."findoc_handoffs"'::regclass), 'USAGE'))
    OR (user_sub=NULLIF(current_setting('findoc.subject',true),'')));
DROP POLICY IF EXISTS findoc_review_no_delete ON "public"."findoc_handoffs";
CREATE POLICY findoc_review_no_delete ON "public"."findoc_handoffs" AS RESTRICTIVE FOR DELETE
  USING (
    (COALESCE(current_setting('findoc.system',true),'off')='on' AND pg_has_role(current_user, (SELECT relowner FROM pg_class WHERE oid='"public"."findoc_handoffs"'::regclass), 'USAGE'))
    OR (user_sub=NULLIF(current_setting('findoc.subject',true),'')));

-- Grants: read and update only, only with the review flag.
DROP POLICY IF EXISTS findoc_review_read ON "public"."findoc_handoffs";
CREATE POLICY findoc_review_read ON "public"."findoc_handoffs" FOR SELECT
  USING (COALESCE(current_setting('findoc.review',true),'off')='on');
DROP POLICY IF EXISTS findoc_review_update ON "public"."findoc_handoffs";
CREATE POLICY findoc_review_update ON "public"."findoc_handoffs" FOR UPDATE
  USING (COALESCE(current_setting('findoc.review',true),'off')='on')
  WITH CHECK (COALESCE(current_setting('findoc.review',true),'off')='on');

COMMIT;

-- Verification: expect 7 rows (findoc_fence, findoc_read, findoc_review_no_delete, findoc_review_no_insert,
-- findoc_review_read, findoc_review_update, findoc_write) and t | t (RLS enabled and forced):
SELECT policyname, permissive, cmd FROM pg_policies WHERE schemaname='public' AND tablename='findoc_handoffs' ORDER BY policyname;
SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='"public"."findoc_handoffs"'::regclass;

-- Rollback (owner-only again): re-run the findoc_handoffs block of neon_setup.sql, then
--   DROP POLICY IF EXISTS findoc_review_read ON "public"."findoc_handoffs";
--   DROP POLICY IF EXISTS findoc_review_update ON "public"."findoc_handoffs";
--   DROP POLICY IF EXISTS findoc_review_no_insert ON "public"."findoc_handoffs";
--   DROP POLICY IF EXISTS findoc_review_no_delete ON "public"."findoc_handoffs";
