"""Routing for the stage-level recovery graph."""

from __future__ import annotations

from app.domain.stages import next_stage, next_stage_or_end
from app.graph.state import AnalysisState


def route_from_resume(state: AnalysisState) -> str:
    """Entry router: continue after the last committed stage."""
    return next_stage_or_end(state.get("last_completed_stage"))


def route_after_stage(state: AnalysisState) -> str:
    """Stop on a terminal error, otherwise advance to the next stage."""
    if state.get("error_code"):
        return "end"
    stage = state.get("last_completed_stage")
    following = next_stage(stage)
    return following if following is not None else "end"
