"""SQLAlchemy engines and sessions for the platform database.

Three runtime roles are kept apart:

* ``tally_app``   - API request sessions, RLS enforced; the request tenant is
                    injected as the transaction-local ``app.tenant_id``.
* ``tally_worker``- queue/worker sessions, BYPASSRLS for cross-tenant claiming.
* ``tally_admin`` - auth lookup and migrations only.

``session_scope`` selects the role dynamically so existing service code keeps
working: a worker wraps its run in ``worker_scope()``, while API middleware sets
the tenant context and leaves the mode as ``app``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from functools import lru_cache

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.config import get_settings

_WORKER_MODE: ContextVar[bool] = ContextVar("tally_worker_mode", default=False)
_TENANT_ID: ContextVar[str | None] = ContextVar("tally_tenant_id", default=None)


class SessionFactory:
    """Callable session factory that chooses the role per call."""

    def __init__(self, *, role: str = "app") -> None:
        self.role = role

    def __call__(self) -> Session:
        if self.role == "worker":
            engine = get_worker_engine()
        elif self.role == "admin":
            engine = get_admin_engine()
        else:
            engine = get_worker_engine() if _WORKER_MODE.get() else get_engine()
        return Session(bind=engine, expire_on_commit=False)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        future=True,
    )


@lru_cache(maxsize=1)
def get_worker_engine() -> Engine:
    return create_engine(
        get_settings().worker_database_url,
        pool_pre_ping=True,
        pool_size=3,
        max_overflow=3,
        future=True,
    )


@lru_cache(maxsize=1)
def get_admin_engine() -> Engine:
    return create_engine(
        get_settings().admin_database_url,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=2,
        future=True,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> SessionFactory:
    return SessionFactory()


@lru_cache(maxsize=1)
def get_worker_session_factory() -> SessionFactory:
    return SessionFactory(role="worker")


@lru_cache(maxsize=1)
def get_admin_session_factory() -> SessionFactory:
    return SessionFactory(role="admin")


def set_tenant_id(tenant_id: str | None) -> Token[str | None]:
    return _TENANT_ID.set(tenant_id)


def reset_tenant_id(token: Token[str | None]) -> None:
    _TENANT_ID.reset(token)


def current_tenant_id() -> str | None:
    return _TENANT_ID.get()


@contextmanager
def worker_scope() -> Iterator[None]:
    """Run a block as the trusted cross-tenant worker role."""
    token = _WORKER_MODE.set(True)
    try:
        yield
    finally:
        _WORKER_MODE.reset(token)


@event.listens_for(Session, "after_begin")
def _set_tenant_on_transaction(
    session: Session, transaction: object, connection: Connection
) -> None:  # noqa: ARG001
    tenant = _TENANT_ID.get()
    if tenant is None or _WORKER_MODE.get():
        return
    connection.execute(
        text("SELECT set_config('app.tenant_id', :tenant, true)"),
        {"tenant": tenant},
    )


@contextmanager
def session_scope() -> Iterator[Session]:
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def reset_engine_cache() -> None:
    """Test helper: drop cached engines/factories (e.g. after settings change)."""
    get_engine.cache_clear()
    get_worker_engine.cache_clear()
    get_admin_engine.cache_clear()
    get_session_factory.cache_clear()
    get_worker_session_factory.cache_clear()
    get_admin_session_factory.cache_clear()
