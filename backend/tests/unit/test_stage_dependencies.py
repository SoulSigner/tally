"""Unit tests for wiring Settings into the graph stage dependencies."""

from __future__ import annotations

from app.config import Settings
from app.graph.nodes import StageDependencies
from app.graph.workflow import build_dependencies
from app.services.runs import RunService


def custom_settings() -> Settings:
    return Settings(
        _env_file=None,
        max_cost_units=7.5,
        max_queries_per_run=4,
        query_timeout_ms=2500,
        max_rows=25,
    )


def test_stage_dependencies_use_configured_budgets() -> None:
    settings = custom_settings()
    deps = StageDependencies(runs=RunService(settings=settings), settings=settings)
    assert deps.guard.max_cost_units == 7.5
    assert deps.guard.max_queries_per_run == 4
    assert deps.executor.timeout_ms == 2500
    assert deps.executor.max_rows == 25
    assert deps.plan_spec_agent.max_queries == 4
    assert deps.verifier.guard.max_cost_units == 7.5
    assert deps.verifier.guard.max_queries_per_run == 4


def test_build_dependencies_forwards_settings() -> None:
    settings = custom_settings()
    deps = build_dependencies(RunService(settings=settings), settings=settings)
    assert deps.settings is settings
    assert deps.guard.max_queries_per_run == 4


def test_agent_dependencies_default_to_application_settings() -> None:
    deps = build_dependencies(RunService())
    from app.config import get_settings

    defaults = get_settings()
    assert deps.guard.max_queries_per_run == defaults.max_queries_per_run
    assert deps.executor.max_rows == defaults.max_rows
