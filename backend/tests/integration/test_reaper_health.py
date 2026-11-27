"""Reaper liveness: the new marker and its healthcheck CLI."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from app.workers import health as health_module
from app.workers.health import check_reaper, record_reaper_poll
from app.workers.reaper import Reaper

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolated_reaper_key(
    monkeypatch: pytest.MonkeyPatch, admin_conn: Any
) -> Iterator[None]:
    key = f"reaper_last_poll_test_{uuid4().hex[:8]}"
    monkeypatch.setattr(health_module, "REAPER_POLL_KEY", key)
    admin_conn.execute("DELETE FROM platform.app_meta WHERE key = %s", (key,))
    yield
    admin_conn.execute("DELETE FROM platform.app_meta WHERE key = %s", (key,))


def test_a_missing_reaper_marker_is_unhealthy() -> None:
    health = check_reaper()

    assert health.ok is False
    assert "has not polled" in health.detail


def test_a_fresh_reaper_marker_is_healthy() -> None:
    record_reaper_poll()

    health = check_reaper()

    assert health.ok is True
    assert "last poll" in health.detail


def test_an_old_reaper_marker_is_unhealthy() -> None:
    record_reaper_poll(now=datetime.now(UTC) - timedelta(minutes=5))

    health = check_reaper(max_age_seconds=60)

    assert health.ok is False
    assert "last poll" in health.detail


def test_an_unreadable_reaper_marker_is_unhealthy(admin_conn: Any) -> None:
    admin_conn.execute(
        "INSERT INTO platform.app_meta (key, value) VALUES (%s, %s)"
        " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (health_module.REAPER_POLL_KEY, '{"at": "nope"}'),
    )

    health = check_reaper()

    assert health.ok is False
    assert "unreadable" in health.detail


def test_the_reaper_loop_records_a_marker() -> None:
    class FakeRuns:
        def recover_stale(self) -> int:
            return 0

    Reaper(runs=FakeRuns()).run_once()  # type: ignore[arg-type]

    assert check_reaper().ok is True


def test_the_reaper_cli_exits_zero_for_a_fresh_marker(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.workers.reaper_healthcheck import main

    record_reaper_poll()

    assert main() == 0

    output = capsys.readouterr().out
    assert "reaper healthy=True" in output


def test_the_reaper_cli_exits_non_zero_without_a_marker(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.workers.reaper_healthcheck import main

    assert main() == 1

    assert "reaper healthy=False" in capsys.readouterr().out
