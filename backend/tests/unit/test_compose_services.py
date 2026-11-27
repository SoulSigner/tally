"""Deployment contract for docker-compose.

OPT-23: a worker can die between claims (OOM, SIGKILL, drain timeout) and leave
a run in a non-terminal state with an expired heartbeat. Only the reaper moves
such a run back to QUEUED, so the shipped stack has to run one next to the
worker. This test pins that wiring; the recovery logic itself is covered by the
PostgreSQL integration tests.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
COMPOSE_PATH = ROOT / "docker-compose.yml"


def compose_services() -> dict[str, Any]:
    document = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
    return document["services"]


def command_text(service: dict[str, Any]) -> str:
    command = service["command"]
    if isinstance(command, list):
        return " ".join(str(part) for part in command)
    return str(command)


def test_compose_runs_a_reaper_next_to_the_worker() -> None:
    services = compose_services()

    reaper = services["reaper"]

    assert reaper["image"] == services["worker"]["image"]
    assert "app.workers.reaper" in command_text(reaper)
    assert "profiles" not in reaper
    assert "ports" not in reaper
    assert reaper["restart"] == "unless-stopped"


def test_the_reaper_waits_for_database_and_migrations() -> None:
    reaper = compose_services()["reaper"]

    assert reaper["depends_on"]["db"]["condition"] == "service_healthy"
    assert reaper["depends_on"]["api"]["condition"] == "service_healthy"


def test_the_reaper_receives_the_shared_application_environment() -> None:
    reaper = compose_services()["reaper"]

    environment = reaper["environment"]
    assert environment["DATABASE_URL"].endswith("/tally")
    assert "JWT_SECRET" in environment


def test_the_database_port_is_bound_to_loopback_only() -> None:
    """The local stack must not expose PostgreSQL on every host interface."""
    assert compose_services()["db"]["ports"] == ["127.0.0.1:5432:5432"]


def test_the_reaper_has_a_liveness_healthcheck() -> None:
    reaper = compose_services()["reaper"]

    assert "app.workers.reaper_healthcheck" in " ".join(reaper["healthcheck"]["test"])
