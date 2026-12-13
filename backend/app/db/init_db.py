from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.db.base import Base
from app.db.session import engine
from app.db import models  # noqa: F401
from app.db import identities,capstone_models  # noqa: F401
from app.db.scope import maintenance


# Tables added after the last neon_setup.sql run (MASTER RUN 4). Production starts without them; their features report
# "setup needed" until the owner reruns the generated docs/sql/neon_setup.sql.
OPTIONAL_TABLES = frozenset({"findoc_document_table_rows", "findoc_pinned_charts", "findoc_metric_choices", "findoc_user_memory",
                             "findoc_chat_checkpoints"})   # v1.1 memory checkpoints: safe-off until the owner SQL runs


def missing_app_tables(connection) -> list[str]:
    """Read-only catalog check; no DDL, no rows. Optional (newer) tables do not block start-up."""
    from sqlalchemy import inspect
    return sorted(set(Base.metadata.tables) - set(inspect(connection).get_table_names()) - OPTIONAL_TABLES)


_TABLE_CACHE: dict[str, bool] = {}


def table_available(name: str) -> bool:
    """True when the table exists (cached once found). Lets optional features degrade instead of failing."""
    if _TABLE_CACHE.get(name):
        return True
    try:
        from sqlalchemy import inspect
        with engine.connect() as connection:
            ok = name in inspect(connection).get_table_names()
    except Exception:
        ok = False
    if ok:
        _TABLE_CACHE[name] = True
    return ok


def prepare_schema(app_env: str) -> None:
    """Production runtime performs no DDL: a least-privilege runtime role cannot
    ALTER tables it does not own, even with IF NOT EXISTS. Schema changes are
    applied separately by the privileged migration identity."""
    if app_env.strip().lower() == 'production':
        with engine.connect() as connection:
            missing = missing_app_tables(connection)
        if missing:
            raise RuntimeError(f'{len(missing)} application table(s) missing; apply migrations with the privileged migration identity before starting production')
        return
    create_app_tables()


_SCHEMA_LOCK_ID = 7_310_442_118   # any constant: one schema writer at a time across processes


def _create_all_serialized() -> None:
    """create_all under a PostgreSQL advisory lock, retried once. Two workers (or an old and a new
    Render instance) creating the same tables at once raised IntegrityError on pg_type on the first
    Neon deploy (2026-11-12); with the lock the second process sees the tables and does nothing."""
    from sqlalchemy.exc import IntegrityError
    for attempt in (1, 2):
        try:
            with engine.begin() as conn:
                if conn.dialect.name == "postgresql":
                    conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _SCHEMA_LOCK_ID})
                Base.metadata.create_all(bind=conn)
            return
        except IntegrityError:
            if attempt == 2:
                raise


@maintenance
def create_app_tables() -> None:
    _create_all_serialized()
    # Lightweight forward-compatible migrations for existing local FinDoc databases.
    # create_all() creates new tables but intentionally does not add columns to old ones.
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE findoc_documents ADD COLUMN IF NOT EXISTS owner_sub VARCHAR(255)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_findoc_documents_owner_sub ON findoc_documents(owner_sub)"))
            conn.execute(text("ALTER TABLE findoc_document_segments ADD COLUMN IF NOT EXISTS period VARCHAR(80)"))
            conn.execute(text("ALTER TABLE findoc_document_segments ADD COLUMN IF NOT EXISTS currency VARCHAR(20) DEFAULT 'other'"))
            conn.execute(text("ALTER TABLE findoc_document_segments ADD COLUMN IF NOT EXISTS metadata_json JSON"))
    except ProgrammingError as exc:
        message = str(exc).lower()
        if "must be owner of table" in message or "insufficientprivilege" in message:
            raise RuntimeError(
                "Legacy FinDoc table ownership does not match DB_USER. Run SETUP_AND_RUN.bat again with "
                "Enterprise v5.2+; bootstrap will transfer only FinDoc-owned tables/sequences to the configured "
                "application role before applying migrations."
            ) from exc
        raise
