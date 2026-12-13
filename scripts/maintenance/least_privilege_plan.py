"""Print an ownership maintenance plan; never apply it or expose connection secrets.

Run with PYTHONPATH=backend and the existing OLD runtime connection settings.
This always uses a read-only transaction and rolls it back. No apply mode exists.
Only directly owned public ordinary/partitioned tables are listed; other object
types, inherited ownership and ACLs require separate administrator review.
"""
from __future__ import annotations

import sys


OWNED_TABLES_SQL = """
SELECT n.nspname AS schema_name, c.relname AS table_name
FROM pg_catalog.pg_class AS c
JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_roles AS r ON r.oid = c.relowner
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
  AND r.rolname = current_user
ORDER BY n.nspname, c.relname
"""


def quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def ownership_statement(schema: str, table: str) -> str:
    return (
        f"ALTER TABLE {quote_identifier(schema)}.{quote_identifier(table)} "
        'OWNER TO "findoc_migrator";'
    )


def main() -> int:
    if len(sys.argv) != 1:
        print("No arguments supported; this tool only prints a dry-run plan.", file=sys.stderr)
        return 2

    # Lazy imports keep importing this module entirely offline.
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool
    from app.core.settings import settings

    engine = create_engine(settings.sqlalchemy_url, poolclass=NullPool, echo=False)
    try:
        if engine.dialect.name != "postgresql":
            print("Ownership planning requires PostgreSQL.", file=sys.stderr)
            return 2
        with engine.connect() as connection:
            with connection.begin() as transaction:
                connection.execute(text("SET TRANSACTION READ ONLY"))
                rows = connection.execute(text(OWNED_TABLES_SQL)).mappings().all()
                transaction.rollback()
        print("-- DRY RUN: public tables directly owned by the configured runtime user")
        print(f"-- Owned tables: {len(rows)}; administrator review required; nothing executed")
        for row in rows:
            print(ownership_statement(row["schema_name"], row["table_name"]))
        return 0
    except Exception:
        # Driver exception messages can contain connection credentials/hostnames.
        print("Ownership planning failed; check database configuration and access privately.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
