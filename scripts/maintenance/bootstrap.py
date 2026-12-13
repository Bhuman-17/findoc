from __future__ import annotations

import argparse
import getpass
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import psycopg
from psycopg import sql

from app.core.settings import settings
from app.db.init_db import create_app_tables
from app.services.ingestion_service import persist_chunks
from app.db.scope import maintenance

STRUCTURED_TABLES = [
    "risk_disclosures",
    "quarterly_revenue_breakdown",
    "financial_ratios",
    "balance_sheet_items",
    "income_statement_line_items",
    "financial_statements",
]


def _admin_candidates() -> list[str]:
    """Return likely local PostgreSQL superuser roles without duplicating names."""
    values = [
        settings.db_user,
        os.getenv("PGUSER", ""),
        os.getenv("USERNAME", ""),
        os.getenv("USER", ""),
        getpass.getuser(),
    ]
    out: list[str] = []
    for value in values:
        value = str(value or "").strip()
        if value and value not in out:
            out.append(value)
    return out


def _connect_admin():
    """Connect with the most privileged usable local PostgreSQL role.

    Older FinDoc builds sometimes created application tables while connected as the
    Windows/Conda ``initdb`` owner and later switched DB_USER to ``postgres``.  Merely
    connecting successfully as DB_USER is therefore not enough: PostgreSQL requires the
    *table owner* (or a superuser) for ALTER TABLE migrations.

    v5.2 probes every likely local login and prefers a real superuser.  This lets setup
    repair legacy object ownership automatically before SQLAlchemy applies migrations.
    """
    errors: list[str] = []
    fallback = None

    for user in _admin_candidates():
        for dbname in ("postgres", "template1", settings.db_name):
            try:
                conn = psycopg.connect(
                    host=settings.db_host,
                    port=settings.db_port,
                    user=user,
                    password=settings.db_password if user == settings.db_user else os.getenv("PGPASSWORD", ""),
                    dbname=dbname,
                    autocommit=True,
                )
                caps = conn.execute(
                    "SELECT rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname=current_user"
                ).fetchone()
                is_super = bool(caps and caps[0])
                can_create_role = bool(caps and caps[1])
                can_create_db = bool(caps and caps[2])

                if is_super:
                    if fallback is not None:
                        fallback[0].close()
                    print(f"[FinDoc] PostgreSQL admin connection established with local superuser role: {user}")
                    return conn, user

                if fallback is None:
                    fallback = (conn, user, can_create_role, can_create_db)
                else:
                    conn.close()
                break
            except Exception as exc:
                errors.append(f"{user}@{dbname}: {str(exc).splitlines()[0]}")

    if fallback is not None:
        conn, user, can_create_role, can_create_db = fallback
        print(
            f"[FinDoc] PostgreSQL privileged fallback connection established with local role: {user} "
            f"(createrole={can_create_role}, createdb={can_create_db})"
        )
        return conn, user

    raise RuntimeError(
        "Could not connect to the local PostgreSQL cluster with DB_USER or the Windows/Conda initdb role. "
        "The server is reachable, but no usable login role was found. Tried: " + "; ".join(errors[-8:])
    )


def _ensure_app_role(conn, admin_user: str) -> None:
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (settings.db_user,)).fetchone()
    if exists:
        return
    if admin_user == settings.db_user:
        return
    # The role that ran initdb is normally a local superuser. Create a dedicated app
    # login instead of rewriting the user's .env behind their back.
    stmt = sql.SQL("CREATE ROLE {} LOGIN CREATEDB").format(sql.Identifier(settings.db_user))
    conn.execute(stmt)
    if settings.db_password:
        conn.execute(
            sql.SQL("ALTER ROLE {} PASSWORD %s").format(sql.Identifier(settings.db_user)),
            (settings.db_password,),
        )
    print(f"[FinDoc] Created configured application role {settings.db_user!r} using local admin role {admin_user!r}")


def _repair_app_object_ownership(admin_user: str) -> None:
    """Repair legacy FinDoc ownership without fighting PostgreSQL-owned sequences.

    Older releases could leave a mixed-owner database: FinDoc tables owned by one
    role and their SERIAL/IDENTITY sequences owned by another.  PostgreSQL may reject
    ``ALTER SEQUENCE .. OWNER TO`` for a sequence that is internally linked to a
    table/identity column.  The correct recovery is therefore:

    1. transfer FinDoc tables/views first;
    2. re-read sequence ownership after the table transfer;
    3. transfer only standalone sequences;
    4. grant the application role USAGE/SELECT/UPDATE on linked sequences.

    This is intentionally scoped to FinDoc objects only.  No cluster-wide
    cluster-wide ownership reassignment or blanket privileges are used.
    """
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", settings.vector_table):
        raise RuntimeError(f"Unsafe DB_TABLE_NAME value: {settings.vector_table!r}")

    password = settings.db_password if admin_user == settings.db_user else os.getenv("PGPASSWORD", "")
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=admin_user,
        password=password,
        dbname=settings.db_name,
        autocommit=True,
    ) as conn:
        caps = conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()
        is_super = bool(caps and caps[0])

        try:
            conn.execute(
                sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(settings.db_user))
            )
        except Exception as exc:
            print(f"[FinDoc] WARNING: could not grant public schema privileges to {settings.db_user}: {exc}")

        # IMPORTANT: repair table/view ownership before touching sequences.  For
        # SERIAL/IDENTITY sequences PostgreSQL may update the linked sequence owner
        # automatically when the owning table is transferred.
        objects = conn.execute(
            """
            SELECT c.relname, c.relkind, pg_get_userbyid(c.relowner) AS owner
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind IN ('r','p','v','m')
              AND (
                    c.relname LIKE %s
                 OR c.relname = %s
                 OR c.relname = %s
              )
            ORDER BY CASE c.relkind WHEN 'r' THEN 1 WHEN 'p' THEN 1 WHEN 'v' THEN 2 WHEN 'm' THEN 3 ELSE 9 END,
                     c.relname
            """,
            ("findoc_%", settings.vector_table, f"data_{settings.vector_table}"),
        ).fetchall()

        repaired = 0
        hard_failures: list[str] = []
        for relname, relkind, owner in objects:
            if owner == settings.db_user:
                continue
            kind_sql = {
                'r': 'TABLE',
                'p': 'TABLE',
                'v': 'VIEW',
                'm': 'MATERIALIZED VIEW',
            }.get(relkind, 'TABLE')
            try:
                conn.execute(
                    sql.SQL("ALTER {} {} OWNER TO {}").format(
                        sql.SQL(kind_sql),
                        sql.Identifier(relname),
                        sql.Identifier(settings.db_user),
                    )
                )
                repaired += 1
                print(f"[FinDoc] Repaired ownership: {relname} ({owner} -> {settings.db_user})")
            except Exception as exc:
                hard_failures.append(f"{relname} owned by {owner}: {str(exc).splitlines()[0]}")

        # Re-query sequences only after table ownership has been repaired.  The
        # dependency query identifies SERIAL/IDENTITY sequences linked to a column.
        sequences = conn.execute(
            """
            SELECT s.relname,
                   pg_get_userbyid(s.relowner) AS owner,
                   EXISTS (
                       SELECT 1
                       FROM pg_depend d
                       JOIN pg_class t ON t.oid = d.refobjid
                       JOIN pg_namespace tn ON tn.oid = t.relnamespace
                       WHERE d.objid = s.oid
                         AND d.classid = 'pg_class'::regclass
                         AND d.refclassid = 'pg_class'::regclass
                         AND d.deptype IN ('a','i')
                         AND tn.nspname = 'public'
                   ) AS linked_to_table
            FROM pg_class s
            JOIN pg_namespace n ON n.oid = s.relnamespace
            WHERE n.nspname = 'public'
              AND s.relkind = 'S'
              AND (
                    s.relname LIKE %s
                 OR s.relname = %s
                 OR s.relname = %s
              )
            ORDER BY s.relname
            """,
            ("findoc_%", settings.vector_table, f"data_{settings.vector_table}"),
        ).fetchall()

        sequence_grants = 0
        for seqname, owner, linked_to_table in sequences:
            # Linked identity/serial sequences can reject ALTER SEQUENCE OWNER TO.
            # Granting usage is sufficient for INSERT/nextval and avoids breaking
            # the table<->sequence dependency.  Standalone sequences can be moved.
            if owner != settings.db_user and not linked_to_table:
                try:
                    conn.execute(
                        sql.SQL("ALTER SEQUENCE {} OWNER TO {}").format(
                            sql.Identifier(seqname), sql.Identifier(settings.db_user)
                        )
                    )
                    repaired += 1
                    owner = settings.db_user
                    print(f"[FinDoc] Repaired sequence ownership: {seqname} -> {settings.db_user}")
                except Exception as exc:
                    # Do not fail merely because ownership cannot move.  The grant
                    # below is the capability the application actually requires.
                    print(f"[FinDoc] Sequence ownership retained for {seqname}: {str(exc).splitlines()[0]}")

            try:
                conn.execute(
                    sql.SQL("GRANT USAGE, SELECT, UPDATE ON SEQUENCE {} TO {}").format(
                        sql.Identifier(seqname), sql.Identifier(settings.db_user)
                    )
                )
                sequence_grants += 1
                if linked_to_table and owner != settings.db_user:
                    print(
                        f"[FinDoc] Linked sequence {seqname} remains owned by {owner}; "
                        f"runtime privileges granted to {settings.db_user}"
                    )
            except Exception as exc:
                hard_failures.append(f"sequence {seqname}: {str(exc).splitlines()[0]}")

        # Make future FinDoc objects usable by the configured application role even
        # when they are created by the local PostgreSQL admin during maintenance.
        try:
            conn.execute(
                sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {}")
                .format(sql.Identifier(settings.db_user))
            )
        except Exception as exc:
            print(f"[FinDoc] WARNING: default sequence privileges were not changed: {exc}")

        if repaired:
            print(f"[FinDoc] Legacy ownership repair complete: {repaired} FinDoc object(s) transferred")
        if sequence_grants:
            print(f"[FinDoc] Sequence runtime access verified/granted for {sequence_grants} FinDoc sequence(s)")

        if hard_failures:
            detail = "; ".join(hard_failures[:8])
            if not is_super:
                raise RuntimeError(
                    "FinDoc found legacy database objects owned by another PostgreSQL role, but the selected "
                    f"local role {admin_user!r} is not a superuser and cannot repair them. "
                    "Run setup using the PostgreSQL initdb owner or set PGUSER to that local role. "
                    f"Objects: {detail}"
                )
            raise RuntimeError("FinDoc could not repair required table/sequence access for: " + detail)


def ensure_database() -> None:
    """Create/check the dedicated UTF-8 database and repair local-role mismatch automatically."""
    print(f"[FinDoc] Checking PostgreSQL {settings.db_host}:{settings.db_port} ...")
    conn, admin_user = _connect_admin()
    try:
        _ensure_app_role(conn, admin_user)
        row = conn.execute(
            "SELECT pg_encoding_to_char(encoding), pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s",
            (settings.db_name,),
        ).fetchone()
        if not row:
            conn.execute(
                sql.SQL(
                    "CREATE DATABASE {} WITH OWNER {} TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C'"
                ).format(sql.Identifier(settings.db_name), sql.Identifier(settings.db_user))
            )
            print(f"[FinDoc] Created UTF-8 database {settings.db_name} owned by {settings.db_user}")
        else:
            encoding, owner = str(row[0]).upper(), str(row[1])
            if encoding != "UTF8":
                raise RuntimeError(
                    f"Database {settings.db_name!r} uses {encoding} encoding. FinDoc requires UTF8. "
                    "Rename/remove that development database or set DB_NAME=findoc_db and rerun setup."
                )
            if owner != settings.db_user:
                try:
                    conn.execute(
                        sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                            sql.Identifier(settings.db_name), sql.Identifier(settings.db_user)
                        )
                    )
                    owner = settings.db_user
                    print(f"[FinDoc] Database ownership aligned to configured DB_USER: {settings.db_user}")
                except Exception as exc:
                    # Object-level repair below is enough for runtime even if a local
                    # policy prevents changing database ownership.
                    print(f"[FinDoc] WARNING: could not transfer database ownership to {settings.db_user}: {exc}")
            print(f"[FinDoc] Database {settings.db_name} encoding: UTF8 (owner: {owner})")

        # Repair tables/sequences left behind by older FinDoc roles before any
        # SQLAlchemy ALTER TABLE migration executes later in bootstrap.
        _repair_app_object_ownership(admin_user)

        # Enable pgvector while we are still connected with the local initdb/admin role.
        # A freshly created application login may not have CREATE EXTENSION privileges.
        try:
            with psycopg.connect(
                host=settings.db_host,
                port=settings.db_port,
                user=admin_user,
                password=settings.db_password if admin_user == settings.db_user else os.getenv("PGPASSWORD", ""),
                dbname=settings.db_name,
                autocommit=True,
            ) as ext_conn:
                ext_conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                print("[FinDoc] pgvector extension ready")
        except Exception as exc:
            print(f"[FinDoc] WARNING: admin pgvector enablement failed; setup will retry with the app role: {exc}")
    finally:
        conn.close()

    # Verify the configured application login now works. This is the exact connection
    # the backend will use later, so fail here with a targeted message instead of deep
    # inside bootstrap/backfill.
    try:
        with psycopg.connect(
            host=settings.db_host,
            port=settings.db_port,
            user=settings.db_user,
            password=settings.db_password,
            dbname=settings.db_name,
            autocommit=True,
        ) as app_conn:
            app_conn.execute("SELECT 1")
    except Exception as exc:
        raise RuntimeError(
            f"PostgreSQL is running, but configured DB_USER={settings.db_user!r} still cannot connect to {settings.db_name!r}: {exc}"
        ) from exc


def seed_structured_data(reset_vector: bool = True) -> None:
    """Load the exact SQL file supplied with the capstone.

    The PDF is the RAG source; this SQL file is the structured source used by NL2SQL.
    Existing tables and shared vectors are preserved. The supplied SQL executes
    only when every sample table is absent; partial schemas require safe repair.
    """
    sql_path = ROOT / "database" / "techvision_financial_data.sql"
    supplied_sql = sql_path.read_text(encoding="utf-8")

    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname=settings.db_name,
        autocommit=True,
        client_encoding="UTF8",
    ) as conn:
        try:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            print("[FinDoc] pgvector extension ready")
        except Exception as exc:
            print(f"[FinDoc] WARNING: pgvector extension could not be enabled: {exc}")

        existing=[bool(conn.execute('SELECT to_regclass(%s)',('public.'+table,)).fetchone()[0]) for table in STRUCTURED_TABLES]
        if all(existing):
            print('[FinDoc] Existing structured dataset and all vectors preserved; no reseeding')
            return
        if any(existing):
            raise RuntimeError('Partial structured schema detected; preserving existing tables. Non-destructive repair is required.')
        # Compatibility argument retained. Shared vectors must never be dropped
        # by demo setup: they also contain private uploads and RLS policies.

        conn.execute(supplied_sql, prepare=False)
    print("[FinDoc] Supplied TechVision structured SQL dataset loaded unchanged")


@maintenance
def ingest_sample_pdf(vector: bool = True) -> dict:
    path = ROOT / "data" / "reports" / "TechVision_Annual_Report_2024.pdf"
    print(f"[FinDoc] Ingesting supplied RAG document: {path.name} ...")
    result = persist_chunks(path, path.name, attempt_vector=vector)
    print(f"[FinDoc]   chunks={result['chunk_count']} vector_indexed={result['vector_indexed']}")
    if not result["vector_indexed"]:
        raise RuntimeError("Azure embedding / pgvector indexing did not complete. FinDoc will not start in lexical-only mode.")
    return result


def verify_bootstrap(document_uid: str) -> None:
    """Fail closed unless SQL, LlamaParse chunks, and pgvector are all genuinely ready."""
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname=settings.db_name,
        autocommit=True,
        client_encoding="UTF8",
    ) as conn:
        conn.execute("SELECT set_config('findoc.system','on',false)")
        revenue_rows = conn.execute(
            """
            SELECT fs.fiscal_year, i.amount_usd
            FROM income_statement_line_items i
            JOIN financial_statements fs ON fs.statement_id=i.statement_id
            WHERE fs.company_name=%s AND fs.statement_type='Income Statement'
              AND fs.fiscal_quarter IS NULL AND i.line_item_name='Total Revenue'
              AND fs.fiscal_year IN (2023, 2024)
            ORDER BY fs.fiscal_year
            """,
            ("TechVision Corporation",),
        ).fetchall()
        if len(revenue_rows) != 2:
            raise RuntimeError("NL2SQL source smoke test failed: expected FY2023/FY2024 revenue rows.")

        # IMPORTANT: psycopg uses percent-style placeholders. Keeping a literal
        # ``%`` in the same parameterized query is parsed as a placeholder and
        # raises: only %s, %b, %t are allowed. Pass the LIKE pattern as data.
        chunk_row = conn.execute(
            """
            SELECT COUNT(*), COUNT(*) FILTER (
                WHERE content_type LIKE %s
                   OR COALESCE(metadata_json ->> 'parser', '') LIKE %s
            )
            FROM findoc_document_chunks WHERE document_uid=%s
            """,
            ("llamaparse_%", "llamaparse_%", document_uid),
        ).fetchone()
        total_chunks, llama_chunks = int(chunk_row[0]), int(chunk_row[1])
        if total_chunks <= 0 or llama_chunks <= 0:
            raise RuntimeError("LlamaParse smoke test failed: no LlamaParse chunks were persisted.")

        vector_count = 0
        vector_table = None
        for candidate in (f"data_{settings.vector_table}", settings.vector_table):
            exists = conn.execute("SELECT to_regclass(%s)", (f"public.{candidate}",)).fetchone()[0]
            if exists:
                vector_table = candidate
                vector_count = int(
                    conn.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(candidate))).fetchone()[0]
                )
                break
        if vector_count <= 0:
            raise RuntimeError(
                f"pgvector smoke test failed: no vectors found for DB_TABLE_NAME={settings.vector_table}."
            )

        y2023, y2024 = float(revenue_rows[0][1]), float(revenue_rows[1][1])
        growth = ((y2024 - y2023) / y2023 * 100.0) if y2023 else 0.0
        print(f"[FinDoc] SQL smoke test: FY2023={y2023:,.0f}, FY2024={y2024:,.0f}, growth={growth:.2f}%")
        print(f"[FinDoc] LlamaParse smoke test: {llama_chunks}/{total_chunks} persisted chunks")
        print(f"[FinDoc] pgvector smoke test: {vector_count} vectors in {vector_table}")



def _demo_bootstrap_ready() -> bool:
    """Return True when the bundled demo is already fully usable.

    Setup is intentionally idempotent: once SQL + LlamaParse + pgvector are present,
    extracting a new FinDoc release beside the old one should not spend several more
    minutes re-parsing the same TechVision sample.
    """
    try:
        with psycopg.connect(
            host=settings.db_host,
            port=settings.db_port,
            user=settings.db_user,
            password=settings.db_password,
            dbname=settings.db_name,
            autocommit=True,
            client_encoding="UTF8",
        ) as conn:
            conn.execute("SELECT set_config('findoc.system','on',false)")
            structured = conn.execute(
                "SELECT to_regclass('public.financial_statements'), to_regclass('public.income_statement_line_items')"
            ).fetchone()
            if not structured or not all(structured):
                return False
            revenue = conn.execute(
                """
                SELECT 1
                FROM income_statement_line_items i
                JOIN financial_statements fs ON fs.statement_id=i.statement_id
                WHERE fs.company_name=%s AND fs.fiscal_year=2024
                  AND i.line_item_name='Total Revenue' LIMIT 1
                """,
                ("TechVision Corporation",),
            ).fetchone()
            if not revenue:
                return False
            doc = conn.execute(
                """
                SELECT document_uid, vector_indexed
                FROM findoc_documents
                WHERE filename='TechVision_Annual_Report_2024.pdf'
                ORDER BY created_at DESC LIMIT 1
                """
            ).fetchone()
            if not doc or not bool(doc[1]):
                return False
            llama = conn.execute(
                """
                SELECT 1 FROM findoc_document_chunks
                WHERE document_uid=%s
                  AND (content_type LIKE %s OR COALESCE(metadata_json ->> 'parser','') LIKE %s)
                LIMIT 1
                """,
                (doc[0], "llamaparse_%", "llamaparse_%"),
            ).fetchone()
            if not llama:
                return False
            for candidate in (f"data_{settings.vector_table}", settings.vector_table):
                exists = conn.execute("SELECT to_regclass(%s)", (f"public.{candidate}",)).fetchone()[0]
                if exists:
                    count = int(conn.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(candidate))).fetchone()[0])
                    if count > 0:
                        return True
    except Exception:
        return False
    return False

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-vector", action="store_true", help="Build BM25/document index only")
    parser.add_argument("--prepare-only", action="store_true", help="Repair DB + create/migrate FinDoc app tables and exit")
    parser.add_argument("--refresh-demo", action="store_true", help="Force rebuilding the bundled TechVision demo data")
    args = parser.parse_args()

    ensure_database()

    # Create/migrate the application persistence layer during prepare-only too.
    # This means the FastAPI/UI can boot even before optional demo ingestion runs.
    create_app_tables()
    print("[FinDoc] Application persistence tables ready")

    if args.prepare_only:
        print("[FinDoc] Database preparation complete")
        return

    if not args.refresh_demo and _demo_bootstrap_ready():
        print("[FinDoc] Existing SQL + LlamaParse + pgvector demo is already healthy; skipping redundant re-ingestion")
        return

    seed_structured_data(reset_vector=not args.skip_vector)
    result = ingest_sample_pdf(vector=not args.skip_vector)
    if not args.skip_vector:
        verify_bootstrap(result["document_uid"])
    print("[FinDoc] Bootstrap complete - SQL + LlamaParse + pgvector verified")


if __name__ == "__main__":
    main()
