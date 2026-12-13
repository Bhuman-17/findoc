-- FinDoc admin totals under the production role (run once in the Neon SQL Editor as neondb_owner).
--
-- Why: the Admin console (/api/admin/summary, /api/operations: query counts, latency, routes, model cost per user)
-- reads across all users. The runtime role findoc_app cannot bypass row-level security, so without these functions
-- those pages only show the admin's own rows.
--
-- What it returns: AGGREGATES ONLY. No question text, no answers, no evidence, no single request, and no raw user
-- id: users appear only as a one-way pseudonym ('user-' + first 8 hex of sha256(user id)), with their totals
-- grouped by route and day. findoc_app may execute the functions; nobody else may. They run as the table owner,
-- only read, and switch the owner-only bypass on just for their own transaction.
-- The app uses them automatically once they exist (it falls back to its own-rows query if they do not).
-- Safe to run again. Remove with:
--   DROP FUNCTION public.findoc_admin_counts(), public.findoc_admin_usage(integer, timestamptz), public.findoc_admin_latency(integer);

DROP FUNCTION IF EXISTS public.findoc_admin_audit(integer);   -- earlier draft returned single rows; replaced below

-- 1. Totals: questions answered, open reviews, documents.
CREATE OR REPLACE FUNCTION public.findoc_admin_counts()
RETURNS TABLE (queries bigint, open_handoffs bigint, documents bigint)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    PERFORM set_config('findoc.system', 'on', true);   -- owner-only bypass, local to this transaction
    RETURN QUERY
    SELECT (SELECT count(*) FROM findoc_query_audit),
           (SELECT count(*) FROM findoc_handoffs WHERE status <> 'resolved'),
           (SELECT count(*) FROM findoc_documents);
    PERFORM set_config('findoc.system', 'off', true);
END;
$$;

-- 2. Usage over the latest row_limit answers, grouped by pseudonymous user, route and today (since = start of
--    the India-time day, passed by the app). Model cost is tokens x price, so per-group totals are enough.
CREATE OR REPLACE FUNCTION public.findoc_admin_usage(row_limit integer DEFAULT 500, since timestamptz DEFAULT now())
RETURNS TABLE (user_key text, route varchar, is_today boolean, requests bigint, handoffs bigint,
               numerically_verified bigint, citation_verified bigint, input_tokens bigint, output_tokens bigint,
               total_tokens bigint, llm_calls bigint)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    PERFORM set_config('findoc.system', 'on', true);
    RETURN QUERY
    WITH recent AS (
        SELECT a.user_sub, a.route, a.created_at, a.handoff_triggered, a.numerical_verified, a.citation_verified,
               (a.details -> 'token_usage') AS u
        FROM findoc_query_audit a
        ORDER BY a.created_at DESC
        LIMIT least(greatest(row_limit, 1), 1000))
    SELECT 'user-' || left(encode(sha256(convert_to(coalesce(r.user_sub, ''), 'UTF8')), 'hex'), 8),
           r.route, coalesce(r.created_at >= since, false), count(*),
           count(*) FILTER (WHERE r.handoff_triggered), count(*) FILTER (WHERE r.numerical_verified),
           count(*) FILTER (WHERE r.citation_verified),
           coalesce(sum((r.u ->> 'input_tokens')::bigint), 0)::bigint, coalesce(sum((r.u ->> 'output_tokens')::bigint), 0)::bigint,
           coalesce(sum((r.u ->> 'total_tokens')::bigint), 0)::bigint, coalesce(sum((r.u ->> 'llm_calls')::bigint), 0)::bigint
    FROM recent r
    GROUP BY 1, 2, 3;
    PERFORM set_config('findoc.system', 'off', true);
END;
$$;

-- 3. Latency over the same window: count, average and 95th percentile only.
CREATE OR REPLACE FUNCTION public.findoc_admin_latency(row_limit integer DEFAULT 500)
RETURNS TABLE (requests bigint, avg_latency_ms double precision, p95_latency_ms double precision)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    PERFORM set_config('findoc.system', 'on', true);
    RETURN QUERY
    WITH recent AS (
        SELECT coalesce(a.latency_ms, 0)::double precision AS ms
        FROM findoc_query_audit a
        ORDER BY a.created_at DESC
        LIMIT least(greatest(row_limit, 1), 1000))
    SELECT count(*), avg(ms), percentile_disc(0.95) WITHIN GROUP (ORDER BY ms) FROM recent;
    PERFORM set_config('findoc.system', 'off', true);
END;
$$;

ALTER FUNCTION public.findoc_admin_counts() OWNER TO neondb_owner;
ALTER FUNCTION public.findoc_admin_usage(integer, timestamptz) OWNER TO neondb_owner;
ALTER FUNCTION public.findoc_admin_latency(integer) OWNER TO neondb_owner;
REVOKE ALL ON FUNCTION public.findoc_admin_counts() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.findoc_admin_usage(integer, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.findoc_admin_latency(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.findoc_admin_counts() TO findoc_app;
GRANT EXECUTE ON FUNCTION public.findoc_admin_usage(integer, timestamptz) TO findoc_app;
GRANT EXECUTE ON FUNCTION public.findoc_admin_latency(integer) TO findoc_app;

-- Checks (each returns totals only):
SELECT * FROM public.findoc_admin_counts();
SELECT * FROM public.findoc_admin_latency(500);
SELECT route, sum(requests) AS requests, sum(total_tokens) AS tokens
FROM public.findoc_admin_usage(500, now() - interval '1 day') GROUP BY route;
