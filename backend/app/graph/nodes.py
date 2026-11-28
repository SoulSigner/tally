"""Stage nodes for the analysis graph.

Three LLM nodes (plan, query_plan, report in P4) and six deterministic stages.
Every stage writes its artefact/event through RunService in one transaction so a
crashed worker can resume from `last_completed_stage` without recomputing the
whole pipeline.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from app.core.errors import (
    ClarificationNeeded,
    CostBudgetExceeded,
    QueryBlocked,
    TallyError,
    UnsupportedPeriod,
    VerificationFailed,
)
from app.db.session import session_scope
from app.domain.analyst import Analyst, AnalystResult, DifferenceBridge
from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.executor import ReaderExecutor
from app.domain.numbers import NumberWhitelist
from app.domain.pii import pii_kinds
from app.domain.plan import AnalysisPlan
from app.domain.plan_spec_agent import PlanSpecAgent, fallback_specs
from app.domain.policy import PolicyGuard
from app.domain.queryspec import QuerySpec
from app.domain.report import ReportWriter
from app.domain.resolver import CatalogResolver
from app.domain.rules import RULE_VERSION
from app.domain.stages import (
    STAGE_ANALYZE,
    STAGE_COMPILE,
    STAGE_EXECUTE,
    STAGE_GOVERN,
    STAGE_GROUND,
    STAGE_PLAN,
    STAGE_QUERY_PLAN,
    STAGE_REPORT,
    STAGE_TO_STATUS,
    STAGE_VERIFY,
)
from app.domain.verifier import ExpectedSnapshot, VerificationReport, Verifier
from app.graph.state import AnalysisState
from app.llm import build_llm_provider
from app.llm.base import LLMProvider
from app.services.audit import record_audit
from app.services.evidence import ClaimService, EvidenceService, ReportService
from app.services.runs import RunService

StageBody = Callable[[AnalysisState, "StageDependencies"], dict[str, Any]]


@dataclass
class StageDependencies:
    runs: RunService
    evidence: EvidenceService = field(default_factory=EvidenceService)
    claims: ClaimService = field(default_factory=ClaimService)
    reports: ReportService = field(default_factory=ReportService)
    settings: Any | None = None
    catalog: SemanticCatalog | None = None
    llm: LLMProvider | None = None
    compiler: SqlCompiler | None = None
    guard: PolicyGuard | None = None
    executor: ReaderExecutor | None = None
    plan_spec_agent: PlanSpecAgent | None = None
    resolver: CatalogResolver | None = None
    analyst: Analyst | None = None
    verifier: Verifier | None = None
    report_writer: ReportWriter | None = None

    def __post_init__(self) -> None:
        from app.config import get_settings

        settings = self.settings or get_settings()
        self.settings = settings
        self.catalog = self.catalog or get_catalog()
        self.llm = self.llm or build_llm_provider(settings)
        self.compiler = self.compiler or SqlCompiler(self.catalog)
        self.guard = self.guard or PolicyGuard(
            self.catalog,
            max_cost_units=settings.max_cost_units,
            max_queries_per_run=settings.max_queries_per_run,
        )
        self.executor = self.executor or ReaderExecutor(
            timeout_ms=settings.query_timeout_ms, max_rows=settings.max_rows
        )
        self.plan_spec_agent = self.plan_spec_agent or PlanSpecAgent(
            self.llm, self.catalog, max_queries=settings.max_queries_per_run
        )
        self.resolver = self.resolver or CatalogResolver(self.catalog)
        self.analyst = self.analyst or Analyst()
        self.verifier = self.verifier or Verifier(
            self.executor,
            PolicyGuard(
                self.catalog,
                max_cost_units=settings.max_cost_units,
                max_queries_per_run=settings.max_queries_per_run,
            ),
        )
        self.report_writer = self.report_writer or ReportWriter(self.llm)


def _context(state: AnalysisState) -> ExecutionContext:
    return ExecutionContext(
        run_id=state["run_id"],
        tenant_id=state["tenant_id"],
        user_id=state["user_id"],
        period=state["period"],
        rule_version=state.get("rule_version") or RULE_VERSION,
        request_id=state.get("request_id") or "req_local",
    )


def _fallback_specs(period: str) -> list[QuerySpec]:
    return fallback_specs(period)


def _plan_from_state(state: AnalysisState, deps: StageDependencies) -> AnalysisPlan:
    plan = state.get("plan")
    if plan:
        return AnalysisPlan.model_validate(plan)
    # A resumed run always has `plan_json`; this branch only guards old state.
    return deps.plan_spec_agent.fallback_plan(  # type: ignore[union-attr]
        question=state["question"], period=state["period"], locale=state["locale"]
    )


def _plan_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    if not deps.catalog.supports_period(state["period"]):
        raise UnsupportedPeriod(f"period {state['period']!r} is outside the MVP scope")
    outcome = deps.plan_spec_agent.plan(  # type: ignore[union-attr]
        question=state["question"], period=state["period"], locale=state["locale"]
    )
    plan = outcome.plan
    deps.runs.store_plan(state["run_id"], plan.model_dump())
    if plan.clarification_needed:
        raise ClarificationNeeded(
            plan.clarification_question or "问题信息不足，请补充对账期间与口径。"
        )
    return {
        "plan": plan.model_dump(),
        "query_specs": [spec.model_dump() for spec in outcome.specs],
        "plan_meta": {
            "used_fallback": outcome.used_fallback,
            "llm_error": outcome.llm_error,
            "llm_error_kind": outcome.llm_error_kind,
            "llm_status": outcome.llm_error_status,
            "llm_attempts": outcome.llm_error_attempts,
            "model": outcome.usage.model if outcome.usage else None,
            "prompt_tokens": outcome.usage.prompt_tokens if outcome.usage else 0,
            "completion_tokens": outcome.usage.completion_tokens if outcome.usage else 0,
            "latency_ms": outcome.usage.latency_ms if outcome.usage else 0,
            "spec_count": len(outcome.specs),
        },
    }


def _ground_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    plan = _plan_from_state(state, deps)
    resolved = deps.resolver.resolve(plan)
    return {"resolved_plan": resolved.model_dump()}


def _query_plan_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    raw = state.get("query_specs") or []
    specs = [QuerySpec(**item) for item in raw] if raw else _fallback_specs(state["period"])
    normalized = deps.plan_spec_agent.validate_specs(  # type: ignore[union-attr]
        specs, period=state["period"]
    )
    return {"query_specs": [spec.model_dump() for spec in normalized]}


def _compiled_from_state(state: AnalysisState, deps: StageDependencies) -> list[CompiledQuery]:
    specs = state.get("query_specs") or [
        spec.model_dump() for spec in _fallback_specs(state["period"])
    ]
    ctx = _context(state)
    return [
        deps.compiler.compile(QuerySpec(**item), ctx)  # type: ignore[union-attr]
        for item in specs
    ]


def _compile_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    compiled = _compiled_from_state(state, deps)
    return {
        "compiled": [
            {
                "query_key": query.query_key,
                "sql": query.sql,
                "params": query.params,
                "purpose": query.purpose,
            }
            for query in compiled
        ]
    }


def _record_guard_denial(
    state: AnalysisState, query_key: str, reason_code: str | None
) -> None:
    """Audit a DENY decision even though the stage only writes `run_events`.

    The audit row is committed before the stage fails, so a blocked query can
    never disappear from the audit trail.
    """
    with session_scope() as session:
        record_audit(
            session,
            tenant_id=state["tenant_id"],
            actor_id=state["user_id"],
            action="query.denied",
            resource=f"run:{state['run_id']}",
            decision="DENY",
            run_id=state["run_id"],
            detail={"query_key": query_key, "reason_code": reason_code},
        )


def _govern_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    ctx = _context(state)
    decisions: list[dict[str, Any]] = []
    for index, query in enumerate(_compiled_from_state(state, deps), start=1):
        decision = deps.guard.evaluate(query, ctx, queries_in_run=index)  # type: ignore[union-attr]
        if not decision.allowed:
            _record_guard_denial(state, query.query_key, decision.reason_code)
            if decision.reason_code == "COST_BUDGET_EXCEEDED":
                raise CostBudgetExceeded(
                    f"{query.query_key} rejected: estimated cost over budget"
                )
            raise QueryBlocked(f"{query.query_key} rejected: {decision.reason_code}")
        decisions.append(
            {
                "query_key": query.query_key,
                "allowed": True,
                "checks": len(decision.checks),
                "reason_code": None,
            }
        )
    return {"policies": decisions}


def _execute_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    ctx = _context(state)
    snapshot_id = state.get("snapshot_id") or f"snap_{state['run_id']}"
    queries = _compiled_from_state(state, deps)
    existing = {item["query_key"]: item for item in deps.evidence.load(state["run_id"])}
    missing = [query for query in queries if query.query_key not in existing]
    if missing:
        # One REPEATABLE READ transaction for the whole execute stage; this
        # session stays open through analyze and verify, then closes before
        # the report LLM call.
        deps.executor.begin(ctx, snapshot_id)  # type: ignore[union-attr]
        results = deps.executor.execute_many(missing, ctx, snapshot_id)  # type: ignore[union-attr]
        for result in results:
            deps.evidence.save(state["run_id"], result)
            existing[result.query_key] = {
                "query_key": result.query_key,
                "purpose": result.purpose,
                "result": result.result,
                "result_hash": result.result_hash,
                "sql_hash": result.sql_hash,
                "snapshot_id": result.snapshot_id,
                "row_count": result.row_count,
                "cost_estimate": None,
                "latency_ms": result.latency_ms,
            }
    return {"evidence": [existing[query.query_key] for query in queries]}


def _first_row(item: Mapping[str, Any]) -> Any:
    result = item["result"]
    return result[0] if isinstance(result, list) else result


def _control_row(evidence: list[dict[str, Any]]) -> dict[str, Any]:
    for item in evidence:
        if item["query_key"] == "control_totals":
            return _first_row(item)
    raise VerificationFailed("control totals evidence is missing")


def _bridge_row(evidence: list[dict[str, Any]]) -> dict[str, Any]:
    for item in evidence:
        if item["query_key"] == "bridge":
            return _first_row(item)
    raise VerificationFailed("difference bridge evidence is missing")


def _analyst_from_evidence(
    state: AnalysisState, deps: StageDependencies
) -> AnalystResult:
    evidence = state.get("evidence") or deps.evidence.load(state["run_id"])
    control = _control_row(evidence)
    bridge = _bridge_row(evidence)
    control_hash = next(
        item["result_hash"] for item in evidence if item["query_key"] == "control_totals"
    )
    bridge_hash = next(
        item["result_hash"] for item in evidence if item["query_key"] == "bridge"
    )
    return deps.analyst.build(  # type: ignore[union-attr]
        control_row=control,
        bridge_row=bridge,
        control_evidence_hash=control_hash,
        bridge_evidence_hash=bridge_hash,
    )


def _analyze_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    result = _analyst_from_evidence(state, deps)
    claims = list(result.claims)
    deps.claims.replace(state["run_id"], claims)
    return {"claims": claims, "bridge": _bridge_payload(result.bridge)}


def _bridge_payload(bridge: DifferenceBridge) -> dict[str, Any]:
    return {
        "gross_bookings_cents": bridge.gross_bookings_cents,
        "recognized_revenue_cents": bridge.recognized_revenue_cents,
        "difference_cents": bridge.difference_cents,
        "bucket_total_cents": bridge.bucket_total_cents,
        "residual_cents": bridge.residual_cents,
        "rows": [
            {
                "bucket": row.bucket,
                "label": row.label,
                "amount_cents": row.amount_cents,
                "count": row.count,
                "owner": row.owner,
                "share_basis_points": row.share_basis_points,
                "share_text": row.share_text,
            }
            for row in bridge.rows
        ],
    }


def _drill_rows(evidence: list[dict[str, Any]], query_key: str) -> list[dict[str, Any]]:
    for item in evidence:
        if item.get("query_key") == query_key and isinstance(item.get("result"), list):
            return list(item["result"])
    return []


def _drilldown_dimension(state: AnalysisState) -> str:
    for spec in state.get("query_specs") or []:
        if str(spec.get("intent")) == "drilldown":
            group_by = spec.get("group_by") or []
            if group_by:
                return str(group_by[0])
    return "channel"


def _verify_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    result = _analyst_from_evidence(state, deps)
    claims = state.get("claims") or deps.claims.load(state["run_id"])
    evidence_rows = state.get("evidence") or deps.evidence.load(state["run_id"])
    channel_amounts = tuple(
        (str(row["dimension_value"]), int(row["gross_bookings_cents"]))
        for row in _drill_rows(evidence_rows, "drill_channel")
        if row.get("dimension_value") is not None
        and row.get("gross_bookings_cents") is not None
    )
    expected = ExpectedSnapshot(
        gross_bookings_cents=result.bridge.gross_bookings_cents,
        recognized_revenue_cents=result.bridge.recognized_revenue_cents,
        bucket_amounts={row.bucket: row.amount_cents for row in result.bridge.rows},
        bucket_counts={row.bucket: row.count for row in result.bridge.rows},
        channel_amounts=channel_amounts,
        drilldown_dimension=_drilldown_dimension(state),
        claim_evidence_hashes=tuple(
            str(claim["evidence_hash"]) for claim in claims if claim.get("evidence_hash")
        ),
        evidence_hashes=tuple(
            str(item["result_hash"])
            for item in (state.get("evidence") or deps.evidence.load(state["run_id"]))
        ),
    )
    report: VerificationReport
    deps.executor.begin(_context(state), state.get("snapshot_id") or f"snap_{state['run_id']}")  # type: ignore[union-attr]
    try:
        report = deps.verifier.verify(  # type: ignore[union-attr]
            _context(state),
            expected,
            snapshot_id=state.get("snapshot_id"),
        )
    finally:
        deps.executor.close(state["run_id"])  # type: ignore[union-attr]
    if not report.passed:
        failed = [check.name for check in report.checks if check.status != "PASSED"]
        raise VerificationFailed(f"verification failed: {', '.join(failed)}")
    deps.claims.mark_verified(
        state["run_id"], [str(claim["claim_key"]) for claim in claims]
    )
    return {
        "verification": {
            "status": report.status,
            "checks": [
                {
                    "name": check.name,
                    "status": check.status,
                    "expected": check.expected,
                    "actual": check.actual,
                    "detail": check.detail,
                }
                for check in report.checks
            ],
            "residual_cents": report.residual_cents,
        }
    }


def _report_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    result = _analyst_from_evidence(state, deps)
    resolved = state.get("resolved_plan") or {}
    rule_version = (
        str(resolved.get("rule_version"))
        if resolved.get("rule_version")
        else (state.get("rule_version") or RULE_VERSION)
    )
    claims = state.get("claims") or deps.claims.load(state["run_id"])
    verification = state.get("verification") or deps.runs.latest_stage_payload(
        state["run_id"], STAGE_VERIFY
    )
    outcome = deps.report_writer.write(  # type: ignore[union-attr]
        period=state["period"],
        question=state["question"],
        bridge=result.bridge,
        claims=list(claims),
        verification=verification,
        rule_version=rule_version,
        snapshot_id=state.get("snapshot_id"),
    )
    markdown = outcome.markdown
    leaked_kinds = pii_kinds(markdown)
    if leaked_kinds:
        # A rejected report is recoverable; a published email/phone/id is not.
        raise VerificationFailed(
            f"report contains PII ({', '.join(leaked_kinds)}); refusing to publish"
        )
    leaked_claim_kinds = pii_kinds(
        "\n".join(str(claim.get("text", "")) for claim in claims)
    )
    if leaked_claim_kinds:
        raise VerificationFailed(
            f"claims contain PII ({', '.join(leaked_claim_kinds)}); refusing to publish"
        )
    whitelist = NumberWhitelist.from_bridge(
        result.bridge, period=state["period"], rule_version=rule_version
    )
    unknown = whitelist.unknown(markdown)
    if unknown:
        raise VerificationFailed(
            f"report contains numbers outside the verified claim whitelist: {unknown[:5]}"
        )
    structured = {
        "period": state["period"],
        "kpis": result.control_totals,
        "bridge": _bridge_payload(result.bridge)["rows"],
        "verification": verification,
        "rule_version": rule_version,
        "snapshot_id": state.get("snapshot_id"),
        "claim_keys": [claim["claim_key"] for claim in claims],
        "report_writer": {
            "used_fallback": outcome.used_fallback,
            "llm_error_kind": outcome.llm_error_kind,
            "llm_status": outcome.llm_error_status,
            "llm_attempts": outcome.llm_error_attempts,
            "model": outcome.usage.model if outcome.usage else None,
            "attempts": outcome.attempts,
            "rejected_numbers": list(outcome.rejected_numbers),
            "llm_error": outcome.llm_error,
        },
    }
    deps.reports.save(state["run_id"], markdown, structured)
    return {
        "report": {"markdown": markdown, "structured": structured},
        "report_meta": {
            "used_fallback": outcome.used_fallback,
            "llm_error_kind": outcome.llm_error_kind,
            "llm_status": outcome.llm_error_status,
            "llm_attempts": outcome.llm_error_attempts,
            "model": outcome.usage.model if outcome.usage else None,
            "completion_tokens": outcome.usage.completion_tokens if outcome.usage else 0,
            "attempts": outcome.attempts,
            "rejected_numbers": list(outcome.rejected_numbers),
        },
    }

_TERMINAL_BY_ERROR: tuple[tuple[type[TallyError], str], ...] = (
    ((QueryBlocked, CostBudgetExceeded), "BLOCKED"),
    ((VerificationFailed,), "VERIFICATION_FAILED"),
    ((UnsupportedPeriod, ClarificationNeeded), "NEEDS_CLARIFICATION"),
)


def _terminal_status(exc: TallyError) -> str:
    for error_types, status in _TERMINAL_BY_ERROR:
        if isinstance(exc, error_types):
            return status
    return "FAILED"


def _summarize(stage: str, partial: Mapping[str, Any]) -> dict[str, Any]:
    if stage == STAGE_PLAN:
        plan = partial.get("plan") or {}
        meta = partial.get("plan_meta") or {}
        specs = partial.get("query_specs") or []
        return {
            "required_buckets": len(plan.get("required_buckets") or []),
            "used_fallback": bool(meta.get("used_fallback")),
            "llm_error": meta.get("llm_error"),
            "llm_error_kind": meta.get("llm_error_kind"),
            "llm_status": meta.get("llm_status"),
            "llm_attempts": meta.get("llm_attempts"),
            "model": meta.get("model"),
            "prompt_tokens": meta.get("prompt_tokens"),
            "completion_tokens": meta.get("completion_tokens"),
            "llm_latency_ms": meta.get("latency_ms"),
            "spec_count": len(specs),
            # A run that crashed after `plan` but before `query_plan` must be
            # able to reload the specs it already paid for.
            "query_specs": list(specs),
        }
    if stage == STAGE_GROUND:
        resolved = partial.get("resolved_plan") or {}
        return {
            "metric_ids": len(resolved.get("metric_ids") or []),
            "rule_version": resolved.get("rule_version"),
        }
    if stage == STAGE_QUERY_PLAN:
        specs = partial.get("query_specs") or []
        return {
            "query_keys": [item["query_key"] for item in specs],
            # The full specs are the resume contract: stage-level recovery only
            # stores stage names, so a run that crashed after this stage must be
            # able to reload the LLM's choices instead of the fallback specs.
            "query_specs": list(specs),
        }
    if stage == STAGE_COMPILE:
        return {"query_keys": [item["query_key"] for item in partial.get("compiled") or []]}
    if stage == STAGE_GOVERN:
        return {"allowed_queries": len(partial.get("policies") or [])}
    if stage == STAGE_EXECUTE:
        return {
            "query_keys": [item["query_key"] for item in partial.get("evidence") or []],
            "rows": sum(int(item.get("row_count") or 0) for item in partial.get("evidence") or []),
        }
    if stage == STAGE_ANALYZE:
        return {"claims": len(partial.get("claims") or [])}
    if stage == STAGE_VERIFY:
        verification = partial.get("verification") or {}
        return {
            "status": verification.get("status"),
            "checks": len(verification.get("checks") or []),
            "residual_cents": verification.get("residual_cents"),
        }
    if stage == STAGE_REPORT:
        report = partial.get("report") or {}
        meta = partial.get("report_meta") or {}
        return {
            "markdown_chars": len(report.get("markdown") or ""),
            "used_fallback": bool(meta.get("used_fallback")),
            "llm_error_kind": meta.get("llm_error_kind"),
            "llm_status": meta.get("llm_status"),
            "llm_attempts": meta.get("llm_attempts"),
            "model": meta.get("model"),
            "completion_tokens": meta.get("completion_tokens"),
            "attempts": meta.get("attempts"),
            "rejected_numbers": len(meta.get("rejected_numbers") or []),
        }
    return {}


def _stage_node(
    stage: str, body: StageBody, deps: StageDependencies
) -> Callable[[AnalysisState], dict[str, Any]]:
    def node(state: AnalysisState) -> dict[str, Any]:
        run_id = state["run_id"]
        started = perf_counter()
        deps.runs.mark_stage_started(run_id, stage)
        try:
            partial = body(state, deps) or {}
        except TallyError as exc:
            status = _terminal_status(exc)
            deps.runs.mark_stage_failed(
                run_id,
                stage,
                code=exc.code,
                message=exc.public_message,
                status=status,
                duration_ms=int((perf_counter() - started) * 1000),
                payload={"reason": exc.public_message[:200]},
            )
            return {
                "error_code": exc.code,
                "error_message": exc.public_message,
                "status": status,
                "last_completed_stage": state.get("last_completed_stage"),
            }
        deps.runs.mark_stage_complete(
            run_id,
            stage,
            duration_ms=int((perf_counter() - started) * 1000),
            payload=_summarize(stage, partial),
        )
        status = (
            "COMPLETED" if stage == STAGE_REPORT else STAGE_TO_STATUS.get(stage, state.get("status"))
        )
        return {
            **partial,
            "last_completed_stage": stage,
            "status": status,
            "error_code": None,
        }

    return node


def build_nodes(deps: StageDependencies) -> dict[str, Callable[[AnalysisState], dict[str, Any]]]:
    return {
        STAGE_PLAN: _stage_node(STAGE_PLAN, _plan_body, deps),
        STAGE_GROUND: _stage_node(STAGE_GROUND, _ground_body, deps),
        STAGE_QUERY_PLAN: _stage_node(STAGE_QUERY_PLAN, _query_plan_body, deps),
        STAGE_COMPILE: _stage_node(STAGE_COMPILE, _compile_body, deps),
        STAGE_GOVERN: _stage_node(STAGE_GOVERN, _govern_body, deps),
        STAGE_EXECUTE: _stage_node(STAGE_EXECUTE, _execute_body, deps),
        STAGE_ANALYZE: _stage_node(STAGE_ANALYZE, _analyze_body, deps),
        STAGE_VERIFY: _stage_node(STAGE_VERIFY, _verify_body, deps),
        STAGE_REPORT: _stage_node(STAGE_REPORT, _report_body, deps),
    }
