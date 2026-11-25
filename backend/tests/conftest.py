"""Shared test fixtures.

Integration and security tests run against a real PostgreSQL 16 instance
(Docker Compose `db`). When the database is not reachable those tests are
skipped with an explicit reason instead of silently falling back to SQLite:
RLS, roles and `SKIP LOCKED` cannot be validated on SQLite.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from app.config import Settings, get_settings


def to_dsn(url: str) -> str:
    """Convert a SQLAlchemy URL into a plain libpq DSN for psycopg."""
    return url.replace("postgresql+psycopg://", "postgresql://")


def _check_connection(dsn: str) -> None:
    with psycopg.connect(dsn, connect_timeout=3) as conn:
        conn.execute("SELECT 1")


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session")
def admin_dsn(settings: Settings) -> str:
    dsn = to_dsn(settings.admin_database_url)
    try:
        _check_connection(dsn)
    except psycopg.OperationalError as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"PostgreSQL is not reachable ({exc.__class__.__name__}); run `docker compose up -d db`")
    return dsn


@pytest.fixture(scope="session")
def reader_dsn(settings: Settings) -> str:
    return to_dsn(settings.reader_database_url)


@pytest.fixture(scope="session")
def app_dsn(settings: Settings) -> str:
    return to_dsn(settings.database_url)


@pytest.fixture
def admin_conn(admin_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        yield conn


@pytest.fixture
def reader_conn(reader_dsn: str, admin_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    try:
        conn = psycopg.connect(reader_dsn, autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"tally_reader cannot connect ({exc.__class__.__name__})")
    with conn:
        yield conn


@pytest.fixture
def app_conn(app_dsn: str, admin_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    try:
        conn = psycopg.connect(app_dsn, autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"tally_app cannot connect ({exc.__class__.__name__})")
    with conn:
        yield conn
