"""Build the LangGraph StateGraph for one analysis run.

No checkpointer is attached: recovery happens through Postgres
(`last_completed_stage` + artefacts), and the graph is rebuilt on every claim.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.graph import END, StateGraph

from app.domain.stages import STAGE_SEQUENCE
from app.graph.router import route_after_stage, route_from_resume
from app.graph.state import AnalysisState

StageNode = Callable[[AnalysisState], dict[str, Any]]


def _passthrough(state: AnalysisState) -> dict[str, Any]:  # noqa: ARG001
    return {}


def build_analysis_graph(nodes: dict[str, StageNode]) -> Any:
    builder: StateGraph = StateGraph(AnalysisState)
    builder.add_node("resume_router", _passthrough)
    for stage in STAGE_SEQUENCE:
        builder.add_node(stage, nodes[stage])

    path_map: dict[str, Any] = {stage: stage for stage in STAGE_SEQUENCE}
    path_map["end"] = END

    builder.set_entry_point("resume_router")
    builder.add_conditional_edges("resume_router", route_from_resume, path_map)
    for stage in STAGE_SEQUENCE:
        builder.add_conditional_edges(stage, route_after_stage, path_map)
    return builder.compile()
