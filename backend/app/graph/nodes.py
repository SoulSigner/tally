"""Stage nodes for the analysis graph.

P2 wires the deterministic pipeline (catalog, compiler, guard, executor,
analyst, verifier, report) and leaves the three LLM nodes as deterministic
fallbacks. P3 replaces `plan` and `query_plan` with the DeepSeek/Mock providers
and hardens the verifier without changing the stage contract.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from app.core.errors import (
    CostBudgetExceeded,
    QueryBlocked,
    TallyError,
    UnsupportedPeriod,
    VerificationFailed,
)
from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.executor import QueryEvidence, ReaderExecutor
from app.domain.policy import PolicyGuard
from app.domain.queryspec import QuerySpec
from app.domain.rules import BUCKET_LABELS, RULE_VERSION, bucket_order, rule_by_bucket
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
from app.graph.state import AnalysisState
from app.services.evidence import ClaimService, EvidenceService, ReportService
from app.services.runs import RunService

StageBody = Callable[[AnalysisState, "StageDependencies"], dict[str, Any]]


@dataclass
class StageDependencies:
    runs: RunService
    evidence: EvidenceService = field(default_factory=EvidenceService)
    claims: ClaimService = field(default_factory=ClaimService)
    reports: ReportService = field(default_factory=ReportService)
    compiler: SqlCompiler | None = None
    guard: PolicyGuard | None = None
    executor: ReaderExecutor | None = None
    catalog: SemanticCatalog | None = None

    def __post_init__(self) -> None:
        self.catalog = self.catalog or get_catalog()
        self.compiler = self.compiler or SqlCompiler(self.catalog)
        self.guard = self.guard or PolicyGuard(self.catalog)
        self.executor = self.executor or ReaderExecutor()


def _context(state: AnalysisState) -> ExecutionContext:
    return ExecutionContext(
        run_id=state["run_id"],
        tenant_id=state["tenant_id"],
        user_id=state["user_id"],
        period=state["period"],
        rule_version=state.get("rule_version") or RULE_VERSION,
        request_id=state.get("request_id") or "req_local",
    )


def _default_specs(period: str) -> list[QuerySpec]:
    return [
        QuerySpec(
            query_key="control_totals",
            intent="control_totals",
            period=period,
            expected_grain="one_row",
        ),
        QuerySpec(
            query_key="bridge",
            intent="difference_bridge",
            period=period,
            expected_grain="bucket",
        ),
        QuerySpec(
            query_key="drill_channel",
            intent="drilldown",
            period=period,
            group_by=["channel"],
            expected_grain="channel",
            limit=10,
        ),
    ]


def _plan_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    period = state["period"]
    if not deps.catalog.supports_period(period):
        raise UnsupportedPeriod(f"period {period!r} is outside the MVP scope")
    plan = {
        "task_type": "reconciliation",
        "period": period,
        "currency": deps.catalog.currency,
        "objective": state["question"][:500],
        "required_metrics": [
            "gross_bookings",
            "recognized_revenue",
            "difference",
            "residual",
        ],
        "required_dimensions": ["bucket"],
        "required_buckets": list(bucket_order()),
        "clarification_needed": False,
        "clarification_question": None,
    }
    deps.runs.store_plan(state["run_id"], plan)
    return {"plan": plan}


def _ground_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    plan = state.get("plan") or _plan_body(state, deps)["plan"]
    resolved = {
        "period": plan["period"],
        "metric_ids": list(plan["required_metrics"]),
        "table_ids": ["orders", "finance_ledger", "dim_calendar"],
        "rule_version": state.get("rule_version") or RULE_VERSION,
        "rules": [
            {
                "bucket": rule.bucket,
                "priority": rule.priority,
                "owner": rule.owner,
                "sign_rule": rule.sign_rule,
            }
            for rule in rule_by_bucket().values()
        ],
        "restricted_columns": [
            f"{table}.{column}" for table, column in sorted(deps.catalog.pii_columns())
        ],
    }
    return {"resolved_plan": resolved}


def _query_plan_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    specs = [spec.model_dump() for spec in _default_specs(state["period"])]
    return {"query_specs": specs}


def _compiled_from_state(state: AnalysisState, deps: StageDependencies) -> list[CompiledQuery]:
    specs = state.get("query_specs") or [
        spec.model_dump() for spec in _default_specs(state["period"])
    ]
    ctx = _context(state)
    compiled: list[CompiledQuery] = []
    for item in specs:
        spec = QuerySpec(**item)
        compiled.append(deps.compiler.compile(spec, ctx))  # type: ignore[union-attr]
    return compiled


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


def _govern_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    ctx = _context(state)
    decisions: list[dict[str, Any]] = []
    for index, query in enumerate(_compiled_from_state(state, deps), start=1):
        decision = deps.guard.evaluate(query, ctx, queries_in_run=index)  # type: ignore[union-attr]
        if not decision.allowed:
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
    existing = {item["query_key"]: item for item in deps.evidence.load(state["run_id"])}
    evidence: list[dict[str, Any]] = []
    for query in _compiled_from_state(state, deps):
        if query.query_key in existing:
            evidence.append(existing[query.query_key])
            continue
        result: QueryEvidence = deps.executor.execute(query, ctx, snapshot_id)  # type: ignore[union-attr]
        deps.evidence.save(state["run_id"], result)
        evidence.append(
            {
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
        )
    return {"evidence": evidence}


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


def _bucket_rows(bridge: Mapping[str, Any]) -> list[dict[str, Any]]:
    rules = rule_by_bucket()
    return [
        {
            "bucket": bucket,
            "amount_cents": int(bridge[f"{bucket}_cents"]),
            "count": int(bridge[f"{bucket}_count"]),
            "owner": rules[bucket].owner,
            "label": BUCKET_LABELS[bucket],
        }
        for bucket in bucket_order()
    ]


def _analyze_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    evidence = state.get("evidence") or deps.evidence.load(state["run_id"])
    control = _control_row(evidence)
    bridge = _bridge_row(evidence)
    gross = int(control["gross_bookings_cents"])
    recognized = int(control["recognized_revenue_cents"])
    difference = recognized - gross
    control_evidence = next(
        item for item in evidence if item["query_key"] == "control_totals"
    )
    bridge_evidence = next(item for item in evidence if item["query_key"] == "bridge")

    claims: list[dict[str, Any]] = [
        {
            "claim_key": "C0",
            "text": (
                f"2026-10 订单系统成交额 {gross} 分，财务确认收入 {recognized} 分，"
                f"总差额 {difference} 分。"
            ),
            "value_cents": difference,
            "unit": "cents",
            "bucket": None,
            "query_id": "control_totals",
            "evidence_hash": control_evidence["result_hash"],
            "verified": False,
        }
    ]
    for index, row in enumerate(_bucket_rows(bridge), start=1):
        claims.append(
            {
                "claim_key": f"C{index}",
                "text": (
                    f"{row['label']}（{row['owner']}）影响 {row['amount_cents']} 分，"
                    f"涉及 {row['count']} 条记录。"
                ),
                "value_cents": row["amount_cents"],
                "unit": "cents",
                "bucket": row["bucket"],
                "query_id": "bridge",
                "evidence_hash": bridge_evidence["result_hash"],
                "verified": False,
            }
        )
    deps.claims.replace(state["run_id"], claims)
    return {"claims": claims}


def _verify_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    evidence = state.get("evidence") or deps.evidence.load(state["run_id"])
    control = _control_row(evidence)
    bridge = _bridge_row(evidence)
    gross = int(control["gross_bookings_cents"])
    recognized = int(control["recognized_revenue_cents"])
    difference = recognized - gross
    buckets = _bucket_rows(bridge)
    bucket_total = sum(row["amount_cents"] for row in buckets)
    residual = difference - bucket_total
    checks = [
        {
            "name": "control_totals",
            "status": "PASSED" if gross > 0 and recognized > 0 else "FAILED",
            "expected": "positive control totals",
            "actual": f"gross={gross} recognized={recognized}",
        },
        {
            "name": "bucket_sum",
            "status": "PASSED" if bucket_total == difference else "FAILED",
            "expected": str(difference),
            "actual": str(bucket_total),
        },
        {
            "name": "residual",
            "status": "PASSED" if residual == 0 else "FAILED",
            "expected": "0",
            "actual": str(residual),
        },
    ]
    if any(check["status"] == "FAILED" for check in checks):
        raise VerificationFailed(
            f"verification failed: residual={residual} cents"
        )
    return {
        "verification": {
            "status": "PASSED",
            "checks": checks,
            "residual_cents": residual,
        }
    }


def _format_yuan(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}¥{cents // 100:,}.{cents % 100:02d}"


def _report_body(state: AnalysisState, deps: StageDependencies) -> dict[str, Any]:
    evidence = state.get("evidence") or deps.evidence.load(state["run_id"])
    control = _control_row(evidence)
    bridge = _bridge_row(evidence)
    buckets = _bucket_rows(bridge)
    gross = int(control["gross_bookings_cents"])
    recognized = int(control["recognized_revenue_cents"])
    difference = recognized - gross
    bucket_total = sum(row["amount_cents"] for row in buckets)
    residual = difference - bucket_total
    resolved = state.get("resolved_plan") or {}
    rule_version = resolved.get("rule_version") or state.get("rule_version") or RULE_VERSION

    lines = [
        "# 2026-10 收入对账报告",
        "",
        f"- 订单系统成交额：{_format_yuan(gross)}",
        f"- 财务确认收入：{_format_yuan(recognized)}",
        f"- 总差额：{_format_yuan(difference)}",
        f"- 规则版本：{rule_version}",
        f"- 快照：{state.get('snapshot_id')}",
        "",
        "## 差异桥",
        "",
        "| 差异类型 | 金额 | 记录数 | 责任方 |",
        "|---|---:|---:|---|",
    ]
    for row in buckets:
        lines.append(
            f"| {row['label']} | {_format_yuan(row['amount_cents'])} | {row['count']} | {row['owner']} |"
        )
    lines.extend(
        [
            "",
            "## 结论",
            "",
            "五类差异按规则优先级顺序计算，互斥且可加和；"
            f"残差为 {residual} 分（本报告由确定性 Verifier 复核）。",
            "",
            "> 本报告数字全部来自已验证的查询证据，不含手工输入。",
        ]
    )
    markdown = "\n".join(lines)
    structured = {
        "period": state["period"],
        "kpis": {
            "gross_bookings_cents": gross,
            "recognized_revenue_cents": recognized,
            "difference_cents": difference,
        },
        "bridge": buckets,
        "rule_version": rule_version,
        "snapshot_id": state.get("snapshot_id"),
        "claim_keys": [claim["claim_key"] for claim in state.get("claims") or []],
    }
    deps.reports.save(state["run_id"], markdown, structured)
    return {"report": {"markdown": markdown, "structured": structured}}


_TERMINAL_BY_ERROR: tuple[tuple[type[TallyError], str], ...] = (
    ((QueryBlocked, CostBudgetExceeded), "BLOCKED"),
    ((VerificationFailed,), "VERIFICATION_FAILED"),
    ((UnsupportedPeriod,), "NEEDS_CLARIFICATION"),
)


def _terminal_status(exc: TallyError) -> str:
    for error_types, status in _TERMINAL_BY_ERROR:
        if isinstance(exc, error_types):
            return status
    return "FAILED"


def _summarize(stage: str, partial: Mapping[str, Any]) -> dict[str, Any]:
    if stage == STAGE_PLAN:
        plan = partial.get("plan") or {}
        return {"required_buckets": len(plan.get("required_buckets") or [])}
    if stage == STAGE_GROUND:
        resolved = partial.get("resolved_plan") or {}
        return {"metric_ids": len(resolved.get("metric_ids") or [])}
    if stage == STAGE_QUERY_PLAN:
        return {"query_keys": [item["query_key"] for item in partial.get("query_specs") or []]}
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
            "residual_cents": verification.get("residual_cents"),
        }
    if stage == STAGE_REPORT:
        report = partial.get("report") or {}
        return {"markdown_chars": len(report.get("markdown") or "")}
    return {}


def _stage_node(stage: str, body: StageBody, deps: StageDependencies) -> Callable[[AnalysisState], dict[str, Any]]:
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
        status = "COMPLETED" if stage == STAGE_REPORT else STAGE_TO_STATUS.get(stage, state.get("status"))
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
