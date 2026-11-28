"""Execute one claimed run through the graph, rebuilding state from Postgres."""

from __future__ import annotations

from typing import Any

from app.db.session import worker_scope
from app.domain.stages import STAGE_PLAN, STAGE_QUERY_PLAN
from app.graph.build import build_analysis_graph
from app.graph.nodes import StageDependencies, build_nodes
from app.graph.state import AnalysisState
from app.services.evidence import ClaimService, EvidenceService, ReportService
from app.services.runs import RunRecord, RunService


def build_dependencies(
    runs: RunService,
    *,
    evidence: EvidenceService | None = None,
    claims: ClaimService | None = None,
    reports: ReportService | None = None,
    settings: Any | None = None,
) -> StageDependencies:
    return StageDependencies(
        runs=runs,
        evidence=evidence or EvidenceService(),
        claims=claims or ClaimService(),
        reports=reports or ReportService(),
        settings=settings,
    )


def build_state(
    run: RunRecord, deps: StageDependencies, runs: RunService | None = None
) -> AnalysisState:
    service = runs or deps.runs
    evidence = deps.evidence.load(run.id)
    claims = deps.claims.load(run.id)
    report = deps.reports.load(run.id)
    # The LLM-produced specs are persisted by `plan` and re-emitted by
    # `query_plan`; load the later stage first so a resume never re-calls the
    # LLM for work it already paid for.
    query_plan_payload = service.latest_stage_payload(run.id, STAGE_QUERY_PLAN) or {}
    query_specs = query_plan_payload.get("query_specs")
    if not isinstance(query_specs, list) or not query_specs:
        plan_payload = service.latest_stage_payload(run.id, STAGE_PLAN) or {}
        query_specs = plan_payload.get("query_specs")
    if not isinstance(query_specs, list):
        query_specs = []
    return AnalysisState(
        run_id=run.id,
        tenant_id=run.tenant_id,
        user_id=run.user_id,
        question=run.question,
        period=run.period or "2026-10",
        locale=run.locale,
        rule_version=run.rule_version,
        snapshot_id=run.snapshot_id,
        request_id=None,
        status=run.status,
        last_completed_stage=run.last_completed_stage,
        plan=run.plan_json,
        resolved_plan=None,
        query_specs=query_specs,
        compiled=[],
        policies=[],
        evidence=evidence,
        claims=claims,
        verification=service.latest_stage_payload(run.id, "verify"),
        report=report,
        error_code=run.error_code,
        error_message=run.error_message,
    )


def execute_run(
    run: RunRecord,
    deps: StageDependencies,
    *,
    graph: Any | None = None,
) -> AnalysisState:
    compiled_graph = graph or build_analysis_graph(build_nodes(deps))
    with worker_scope():
        state = build_state(run, deps, deps.runs)
        try:
            final: AnalysisState = compiled_graph.invoke(
                state, config={"configurable": {"run_id": run.id}}
            )
            return final
        finally:
            # A failed stage between execute and verify must not leak a reader
            # transaction into the next run handled by this worker.
            deps.executor.close(run.id)  # type: ignore[union-attr]
