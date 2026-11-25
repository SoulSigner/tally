"""Integration fixtures that need the seeded synthetic dataset."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.scripts.seed import run_seed


@pytest.fixture(scope="session")
def seeded_database(admin_dsn: str) -> Iterator[None]:
    """Load the deterministic dataset once per test session."""
    run_seed(reset=True)
    yield
