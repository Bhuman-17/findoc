from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.settings import settings
from app.db import scope as _database_scope

# The React workspace loads several independent panels at once.  Use a pool sized
# for that workload and fail fast rather than letting one slow connection make the
# whole UI appear disconnected.  pool_pre_ping also removes stale sockets after a
# PostgreSQL restart.
engine = create_engine(
    settings.sqlalchemy_url,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,          # 3 + 2 on the 512 MB plan (Neon pooled endpoint)
    max_overflow=settings.db_max_overflow,
    pool_timeout=8,
    pool_recycle=300,
    future=True,
    # Exceptions must not carry bound parameters (uploaded document text,
    # financial values, owner identifiers) into logs or error trackers.
    hide_parameters=True,
    connect_args={
        "client_encoding": "UTF8",
        "connect_timeout": 5,
        "application_name": "findoc_backend",
    },
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False, future=True)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
