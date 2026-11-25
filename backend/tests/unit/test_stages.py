"""Unit tests for stage vocabulary and resume routing."""

from __future__ import annotations

import pytest

from app.domain.stages import (
    EVENT_RUN_QUEUED,
    STAGE_ANALYZE,
    STAGE_COMPILE,
    STAGE_EXECUTE,
    STAGE_GOVERN,
    STAGE_GROUND,
    STAGE_PLAN,
    STAGE_QUERY_PLAN,
    STAGE_REPORT,
    STAGE_SEQUENCE,
    STAGE_TO_STATUS,
    STAGE_VERIFY,
    is_terminal,
    next_stage,
    next_stage_or_end,
)
from app.graph.router import route_after_stage, route_from_resume


def test_stage_sequence_matches_the_state_machine() -> None:
    assert STAGE_SEQUENCE == (
        STAGE_PLAN,
        STAGE_GROUND,
        STAGE_QUERY_PLAN,
        STAGE_COMPILE,
        STAGE_GOVERN,
        STAGE_EXECUTE,
        STAGE_ANALYZE,
        STAGE_VERIFY,
        STAGE_REPORT,
    )
    assert set(STAGE_TO_STATUS) == set(STAGE_SEQUENCE)


def test_next_stage_walks_the_whole_chain() -> None:
    expected = [
        STAGE_PLAN,
        STAGE_GROUND,
        STAGE_QUERY_PLAN,
        STAGE_COMPILE,
        STAGE_GOVERN,
        STAGE_EXECUTE,
        STAGE_ANALYZE,
        STAGE_VERIFY,
        STAGE_REPORT,
    ]
    assert next_stage(None) == STAGE_PLAN
    stage: str | None = None
    visited: list[str] = []
    while (stage := next_stage(stage)) is not None:
        visited.append(stage)
    assert visited == expected


def test_unknown_stage_has_no_successor() -> None:
    assert next_stage("mystery") is None
    assert next_stage_or_end("mystery") == "end"


@pytest.mark.parametrize(
    ("last_completed", "expected"),
    [
        (None, "plan"),
        ("plan", "ground"),
        ("compile", "govern"),
        ("verify", "report"),
        ("report", "end"),
    ],
)
def test_route_from_resume(last_completed: str | None, expected: str) -> None:
    assert route_from_resume({"last_completed_stage": last_completed}) == expected


def test_route_after_stage_advances() -> None:
    assert route_after_stage({"last_completed_stage": "compile"}) == "govern"


def test_route_after_stage_stops_on_error() -> None:
    assert (
        route_after_stage({"last_completed_stage": "compile", "error_code": "QUERY_BLOCKED"})
        == "end"
    )


def test_route_after_report_ends() -> None:
    assert route_after_stage({"last_completed_stage": "report"}) == "end"


def test_terminal_statuses() -> None:
    assert is_terminal("COMPLETED")
    assert is_terminal("BLOCKED")
    assert is_terminal("VERIFICATION_FAILED")
    assert is_terminal("NEEDS_CLARIFICATION")
    assert is_terminal("FAILED")
    assert not is_terminal("PLANNING")
    assert not is_terminal("EXECUTING")


def test_event_names_are_stable() -> None:
    assert EVENT_RUN_QUEUED == "run_queued"
