"""Integration: worker liveness marker and healthcheck.

`docker compose ps` must be able to tell a stuck worker from a busy one: a fresh
poll marker or a run that is actually executing (fresh heartbeat) both count as
healthy.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from app.config import Settings
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService, AuthUser
from app.services.runs import RunService
from app.workers import health as health_module
from app.workers.analysis_worker import AnalysisWorker
from app.workers.health import check, main, record_worker_poll

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


@pytest.fixture(scope="module")
def analyst(seeded_database: None) -> AuthUser:
    return AuthService().login("analyst@acme.test", DEMO_PASSWORD).user


@pytest.fixture(autouse=True)
def isolated_marker_key(
    monkeypatch: pytest.MonkeyPatch, admin_conn: Any
) -> Iterator[None]:
    """Each test owns a private marker key.

    A developer may have a real worker running locally (it writes the production
    `worker_last_poll` key every second). Sharing that key made the "unreadable
    marker" assertion race an external writer, so the test suite must not depend
    on the global key's contents.
    """
    key = f"worker_last_poll_test_{uuid4().hex[:8]}"
    monkeypatch.setattr(health_module, "WORKER_POLL_KEY", key)
    yield
    admin_conn.execute(
        "DELETE FROM platform.app_meta WHERE key = %s OR key LIKE %s",
        (key, f"{key}:%"),
    )


def clear_marker(admin_conn: Any) -> None:
    admin_conn.execute(
        "DELETE FROM platform.app_meta WHERE key = %s OR key LIKE %s",
        (
            health_module.WORKER_POLL_KEY,
            f"{health_module.WORKER_POLL_KEY}:%",
        ),
    )


def clear_locks(admin_conn: Any) -> None:
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET locked_by = NULL, heartbeat_at = NULL"
        " WHERE locked_by IS NOT NULL"
    )


def test_a_fresh_poll_marker_is_healthy(admin_conn: Any) -> None:
    clear_locks(admin_conn)
    record_worker_poll("worker_health_ok")

    health = check()

    assert health.ok is True
    assert "last poll" in health.detail


def test_a_missing_marker_without_active_runs_is_unhealthy(admin_conn: Any) -> None:
    clear_marker(admin_conn)
    clear_locks(admin_conn)

    health = check()

    assert health.ok is False
    assert "has not polled" in health.detail


def test_an_old_marker_is_unhealthy_after_the_limit(admin_conn: Any) -> None:
    clear_locks(admin_conn)
    record_worker_poll(
        "worker_health_old", now=datetime.now(UTC) - timedelta(minutes=5)
    )

    health = check(max_age_seconds=60)

    assert health.ok is False
    assert "last poll" in health.detail


def test_an_executing_run_counts_as_healthy_without_a_fresh_poll(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    clear_marker(admin_conn)
    clear_locks(admin_conn)
    run = runs.create_run(
        user=analyst,
        question="健康检查进行中",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=uuid4().hex,
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'EXECUTING', locked_by = 'worker_busy',"
        " heartbeat_at = now() WHERE id = %s",
        (run.id,),
    )

    health = check(max_age_seconds=1)

    assert health.ok is True
    assert "executing" in health.detail
    clear_locks(admin_conn)


def test_the_cli_exits_zero_when_healthy_and_prints_the_detail(
    admin_conn: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    clear_locks(admin_conn)
    record_worker_poll("worker_health_cli")

    assert main() == 0

    output = capsys.readouterr().out
    assert "healthy=True" in output


def test_the_cli_exits_non_zero_when_unhealthy(
    admin_conn: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    clear_marker(admin_conn)
    clear_locks(admin_conn)

    assert main() == 1

    assert "healthy=False" in capsys.readouterr().out


def test_the_idle_worker_loop_keeps_the_poll_marker_fresh(admin_conn: Any) -> None:
    clear_locks(admin_conn)
    clear_marker(admin_conn)

    class FakeRuns:
        def claim_next(self, worker_id: str) -> None:
            del worker_id
            return None

    settings = Settings(_env_file=None, worker_poll_seconds=0.01)
    worker = AnalysisWorker(runs=FakeRuns(), settings=settings, worker_id="worker_health_loop")  # type: ignore[arg-type]
    stop = threading.Event()
    thread = threading.Thread(target=worker.run_forever, args=(stop,))
    thread.start()
    time.sleep(0.1)
    stop.set()
    thread.join(timeout=3)

    assert not thread.is_alive()
    health = check()
    assert health.ok is True


def test_a_database_error_is_reported_as_unhealthy(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.workers import health as health_module

    def boom() -> None:
        raise RuntimeError("database is down")

    monkeypatch.setattr(health_module, "_read_worker_markers", boom)

    health = health_module.check()

    assert health.ok is False
    assert "database unreachable" in health.detail


def test_an_unreadable_marker_is_unhealthy(admin_conn: Any) -> None:
    admin_conn.execute(
        "INSERT INTO platform.app_meta (key, value) VALUES (%s, '{\"at\": \"nope\"}')"
        " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (health_module.WORKER_POLL_KEY,),
    )
    clear_locks(admin_conn)

    health = check()

    assert health.ok is False
    assert "unreadable" in health.detail


def test_each_worker_keeps_its_own_marker(admin_conn: Any) -> None:
    clear_marker(admin_conn)
    clear_locks(admin_conn)
    record_worker_poll("worker_a")
    record_worker_poll("worker_b")

    rows = admin_conn.execute(
        "SELECT key FROM platform.app_meta WHERE key LIKE %s ORDER BY key",
        (f"{health_module.WORKER_POLL_KEY}:%",),
    ).fetchall()

    assert [row[0] for row in rows] == [
        f"{health_module.WORKER_POLL_KEY}:worker_a",
        f"{health_module.WORKER_POLL_KEY}:worker_b",
    ]
    assert check().ok is True


def test_one_dead_worker_does_not_poison_a_live_one(admin_conn: Any) -> None:
    clear_marker(admin_conn)
    clear_locks(admin_conn)
    record_worker_poll("worker_dead", now=datetime.now(UTC) - timedelta(minutes=5))
    record_worker_poll("worker_live")

    assert check().ok is True

    # Kill the live worker: only the stale marker remains.
    admin_conn.execute(
        "DELETE FROM platform.app_meta WHERE key = %s",
        (f"{health_module.WORKER_POLL_KEY}:worker_live",),
    )
    health = check()

    assert health.ok is False
    assert "last poll" in health.detail


def test_an_old_marker_is_healthy_while_a_run_executes(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    clear_locks(admin_conn)
    record_worker_poll(
        "worker_health_busy", now=datetime.now(UTC) - timedelta(minutes=5)
    )
    run = runs.create_run(
        user=analyst,
        question="健康检查长阶段",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=uuid4().hex,
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'EXECUTING', locked_by = 'worker_busy',"
        " heartbeat_at = now() WHERE id = %s",
        (run.id,),
    )

    health = check(max_age_seconds=60)

    assert health.ok is True
    assert "still executing" in health.detail
    clear_locks(admin_conn)


def test_the_cli_honours_the_max_age_environment(
    admin_conn: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clear_locks(admin_conn)
    record_worker_poll(
        "worker_health_env", now=datetime.now(UTC) - timedelta(minutes=5)
    )
    monkeypatch.setenv("WORKER_HEALTH_MAX_AGE_SECONDS", "1")

    assert main() == 1


def test_the_worker_logs_that_it_is_draining(caplog: pytest.LogCaptureFixture) -> None:
    class FakeRuns:
        def claim_next(self, worker_id: str) -> None:
            del worker_id
            return None

    settings = Settings(_env_file=None, worker_poll_seconds=0.01)
    worker = AnalysisWorker(runs=FakeRuns(), settings=settings, worker_id="worker_health_drain")
    stop = threading.Event()
    with caplog.at_level(logging.INFO, logger="tally.worker"):
        thread = threading.Thread(target=worker.run_forever, args=(stop,))
        thread.start()
        time.sleep(0.05)
        stop.set()
        thread.join(timeout=3)

    assert any("draining" in record.getMessage() for record in caplog.records)
