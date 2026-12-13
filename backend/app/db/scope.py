"""Transaction-local tenant scope; explicit maintenance is not an Admin grant."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from sqlalchemy import event
from sqlalchemy.engine import Engine

PRINCIPAL = ContextVar('findoc_database_principal', default='')
SYSTEM = ContextVar('findoc_database_system', default=False)
# Shared review queue (v1.2): set only inside the review-queue endpoints, after the Auth0 token's role was checked
# server-side. The findoc_handoffs policies honour it for SELECT and UPDATE only (docs/sql/v12_review_queue.sql).
REVIEW = ContextVar('findoc_database_review', default=False)


@contextmanager
def database_scope(subject='', *, system=False):
    a=PRINCIPAL.set(subject or '');b=SYSTEM.set(bool(system))
    try:yield
    finally:SYSTEM.reset(b);PRINCIPAL.reset(a)


@contextmanager
def review_scope():
    token=REVIEW.set(True)
    try:yield
    finally:REVIEW.reset(token)


def maintenance(fn):
    @wraps(fn)
    def wrapped(*args,**kwargs):
        with database_scope(system=True):return fn(*args,**kwargs)
    return wrapped


def owner_task(fn):
    @wraps(fn)
    def wrapped(owner,*args,**kwargs):
        with database_scope(owner):return fn(owner,*args,**kwargs)
    return wrapped


@event.listens_for(Engine,'begin')
def transaction_scope(connection):
    if connection.dialect.name != 'postgresql':return
    # Also covers LlamaIndex's independently constructed pgvector engines.
    from app.core.settings import settings
    if connection.engine.url.database != settings.db_name:return
    connection.exec_driver_sql("SELECT set_config('findoc.subject', %s, true), set_config('findoc.system', %s, true), "
                               "set_config('findoc.review', %s, true)",
                               (PRINCIPAL.get(),'on' if SYSTEM.get() else 'off','on' if REVIEW.get() else 'off'))


class DatabaseScopeMiddleware:
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        # Dependency identity flows into sync endpoints and to_thread; never to
        # the next request. Streaming response lifetime remains inside this scope.
        with database_scope():await self.app(scope,receive,send)
