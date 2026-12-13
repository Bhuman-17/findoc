-- Run as a PostgreSQL superuser/privileged administrator in the existing FinDoc
-- database, using psql with ON_ERROR_STOP enabled. Review public-schema contents
-- first: this script assumes public contains only FinDoc application objects.
-- Schedule maintenance: revoking PUBLIC CREATE affects other database users too.
-- Existing runtime memberships must be removed by a separately reviewed admin
-- action; this script fails closed if any exist. No data or ownership is changed.
-- Ownership transfer is a separate, reviewed maintenance step: run the read-only
-- scripts/maintenance/least_privilege_plan.py under the OLD runtime settings,
-- review its output and dependencies (sequences, views, functions and extensions
-- can require separate ownership/ACL review), then have an admin apply the plan.
-- Configure the migration administrator to SET ROLE findoc_migrator before DDL;
-- never grant that role, directly or indirectly, to findoc_runtime. Existing
-- schema ownership and third-party grants also require administrator review.
-- After committing this provisioning, set the login secret interactively with
-- psql \password findoc_runtime (never put credentials in this file or argv).
-- Change only the backend runtime connection settings to that login, retain a
-- separate privileged migration connection, and verify production_guard.report.
-- This script alone does not resolve existing ownership or certify readiness.

BEGIN;

DO $roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'findoc_migrator') THEN
        CREATE ROLE findoc_migrator NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'findoc_runtime') THEN
        CREATE ROLE findoc_runtime LOGIN;
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_auth_members m
        JOIN pg_roles r ON r.oid = m.member
        WHERE r.rolname = 'findoc_runtime'
    ) THEN
        RAISE EXCEPTION 'Review and remove runtime role memberships before provisioning';
    END IF;
END;
$roles$;

ALTER ROLE findoc_migrator NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE findoc_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

REVOKE CREATE ON SCHEMA public FROM PUBLIC, findoc_runtime;
GRANT USAGE, CREATE ON SCHEMA public TO findoc_migrator;
GRANT USAGE ON SCHEMA public TO findoc_runtime;

-- Reset direct ACLs so a rerun also removes accidentally added privileges/options.
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM findoc_runtime;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM findoc_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO findoc_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO findoc_runtime;

-- Only objects created while SET ROLE findoc_migrator receive these defaults.
ALTER DEFAULT PRIVILEGES FOR ROLE findoc_migrator IN SCHEMA public
    REVOKE ALL PRIVILEGES ON TABLES FROM findoc_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE findoc_migrator IN SCHEMA public
    REVOKE ALL PRIVILEGES ON SEQUENCES FROM findoc_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE findoc_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO findoc_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE findoc_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO findoc_runtime;

-- Grants through PUBLIC and existing ownership cannot be removed by resetting
-- direct ACLs. Refuse success until an administrator resolves those separately.
DO $verify$
BEGIN
    IF has_schema_privilege('findoc_runtime', 'public', 'CREATE') OR EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
          AND pg_has_role('findoc_runtime', c.relowner, 'USAGE')
    ) THEN
        RAISE EXCEPTION 'Runtime retains schema CREATE or object ownership; separate admin review required';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
          AND has_table_privilege('findoc_runtime', c.oid, 'TRUNCATE,REFERENCES,TRIGGER')
    ) THEN
        RAISE EXCEPTION 'Runtime retains extra table privileges through shared ACLs; separate admin review required';
    END IF;
END;
$verify$;

COMMIT;
