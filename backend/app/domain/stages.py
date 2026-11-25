"""Stage vocabulary for the analysis pipeline.

Postgres is the source of truth: the status column is only a projection of the
current/last completed stage. LangGraph routes on `last_completed_stage`.
"""

from __future__ import annotations

STAGE_PLAN = "plan"
STAGE_GROUND = "ground"
STAGE_QUERY_PLAN = "query_plan"
STAGE_COMPILE = "compile"
STAGE_GOVERN = "govern"
STAGE_EXECUTE = "execute"
STAGE_ANALYZE = "analyze"
STAGE_VERIFY = "verify"
STAGE_REPORT = "report"

STAGE_SEQUENCE: tuple[str, ...] = (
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

STAGE_TO_STATUS: dict[str, str] = {
    STAGE_PLAN: "PLANNING",
    STAGE_GROUND: "GROUNDING",
    STAGE_QUERY_PLAN: "QUERY_PLANNING",
    STAGE_COMPILE: "COMPILING",
    STAGE_GOVERN: "GOVERNING",
    STAGE_EXECUTE: "EXECUTING",
    STAGE_ANALYZE: "ANALYZING",
    STAGE_VERIFY: "VERIFYING",
    STAGE_REPORT: "REPORTING",
}

NEXT_STAGE: dict[str | None, str | None] = {
    None: STAGE_PLAN,
    STAGE_PLAN: STAGE_GROUND,
    STAGE_GROUND: STAGE_QUERY_PLAN,
    STAGE_QUERY_PLAN: STAGE_COMPILE,
    STAGE_COMPILE: STAGE_GOVERN,
    STAGE_GOVERN: STAGE_EXECUTE,
    STAGE_EXECUTE: STAGE_ANALYZE,
    STAGE_ANALYZE: STAGE_VERIFY,
    STAGE_VERIFY: STAGE_REPORT,
    STAGE_REPORT: None,
}

EVENT_STAGE_STARTED = "stage_started"
EVENT_STAGE_COMPLETED = "stage_completed"
EVENT_STAGE_FAILED = "stage_failed"
EVENT_RUN_QUEUED = "run_queued"
EVENT_RUN_CLAIMED = "run_claimed"
EVENT_RUN_REQUEUED = "run_requeued"

TERMINAL_STATUSES: frozenset[str] = frozenset(
    {
        "COMPLETED",
        "NEEDS_CLARIFICATION",
        "BLOCKED",
        "FAILED",
        "VERIFICATION_FAILED",
    }
)


def next_stage(last_completed_stage: str | None) -> str | None:
    """Return the node to run after `last_completed_stage` (None means finished)."""
    if last_completed_stage is None:
        return STAGE_PLAN
    return NEXT_STAGE.get(last_completed_stage)


def next_stage_or_end(last_completed_stage: str | None) -> str:
    """Return the next node, or ``END`` for LangGraph routing."""
    stage = next_stage(last_completed_stage)
    return stage if stage is not None else "end"


def is_terminal(status: str) -> bool:
    return status in TERMINAL_STATUSES
