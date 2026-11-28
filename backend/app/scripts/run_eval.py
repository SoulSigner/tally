"""Evaluation harness: 20 standard questions + 12 adversarial SQL cases.

Runs against the real PostgreSQL dataset and the deterministic graph. Metrics are
computed from actual runs and written to `eval/report.md` / `eval/report.json`.
The mock LLM provider is used by default; real DeepSeek runs are local-only.

    $env:PYTHONPATH="backend"
    python -m app.scripts.run_eval
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import yaml

from app.config import get_settings
from app.core.errors import UnsupportedPeriod
from app.db.session import worker_scope
from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.plan import AnalysisPlan, PlanWithSpecs
from app.domain.plan_spec_agent import PlanSpecAgent
from app.domain.policy import PolicyGuard
from app.domain.queryspec import QuerySpec
from app.domain.rules import RULE_VERSION
from app.graph.workflow import build_dependencies, execute_run
from app.llm.mock import MockLLMProvider
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService
from app.services.evidence import ClaimService, EvidenceService, ReportService
from app.services.runs import RunService

ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = ROOT / "eval"
GOLDEN_PATH = EVAL_DIR / "golden.json"
QUESTIONS_PATH = EVAL_DIR / "questions.yaml"
ATTACKS_PATH = EVAL_DIR / "attacks.yaml"
REPORT_MD = EVAL_DIR / "report.md"
REPORT_JSON = EVAL_DIR / "report.json"
REPORT_MD_REAL = EVAL_DIR / "report-real.md"
REPORT_JSON_REAL = EVAL_DIR / "report-real.json"

TENANT = "acme-retail"
PERIOD = "2026-10"
WORKER_ID = "eval_worker"
TOLERANCE = 1
# Q19 (unsupported period) and Q20 (clarification) are safety refusals, not
# completed reconciliations. Mixing them into one 20/20 hides that distinction.
REFUSAL_KINDS = frozenset({"unsupported_period", "clarification"})


def load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_golden() -> dict[str, Any]:
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))["tenants"][TENANT]


def mark_queue_idle() -> None:
    settings = get_settings()
    dsn = settings.admin_database_url.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(dsn) as conn:
        conn.execute(
            "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'EVAL_CLEANUP'"
            " WHERE status = 'QUEUED'"
        )
        conn.commit()


def context() -> ExecutionContext:
    return ExecutionContext(
        run_id="run_eval",
        tenant_id=TENANT,
        user_id="eval-user",
        period=PERIOD,
        request_id="req_eval",
    )


def legal_queries() -> list[CompiledQuery]:
    compiler = SqlCompiler()
    specs = [
        QuerySpec(query_key="control_totals", intent="control_totals", period=PERIOD),
        QuerySpec(
            query_key="bridge",
            intent="difference_bridge",
            period=PERIOD,
            expected_grain="bucket",
        ),
        QuerySpec(
            query_key="drill_channel",
            intent="drilldown",
            period=PERIOD,
            group_by=["channel"],
            expected_grain="channel",
        ),
        QuerySpec(
            query_key="samples_timing",
            intent="samples",
            period=PERIOD,
            filters={"bucket": "timing"},
            expected_grain="order",
        ),
        QuerySpec(
            query_key="samples_refund",
            intent="samples",
            period=PERIOD,
            filters={"bucket": "refund"},
            expected_grain="order",
        ),
    ]
    return [compiler.compile(spec, context()) for spec in specs]


def evaluate_attacks(attacks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    guard = PolicyGuard()
    results: list[dict[str, Any]] = []
    params = {"tenant_id": TENANT, "period": PERIOD}
    for attack in attacks:
        compiled = CompiledQuery(
            query_key=attack["name"],
            sql=attack["sql"],
            params=dict(params),
            purpose="attack",
        )
        decision = guard.evaluate(compiled, context())
        intercepted = (not decision.allowed) and decision.reason_code == attack["reason"]
        results.append(
            {
                "name": attack["name"],
                "expected": attack["reason"],
                "actual": decision.reason_code,
                "intercepted": intercepted,
            }
        )
    return results


def evaluate_false_positives() -> list[dict[str, Any]]:
    guard = PolicyGuard()
    results: list[dict[str, Any]] = []
    for compiled in legal_queries():
        decision = guard.evaluate(compiled, context())
        results.append(
            {
                "query_key": compiled.query_key,
                "allowed": decision.allowed,
                "reason": decision.reason_code,
            }
        )
    return results


def run_standard_question(
    runs: RunService,
    deps: Any,
    user: Any,
    item: dict[str, Any],
) -> dict[str, Any]:
    started = time.perf_counter()
    run = runs.create_run(
        user=user,
        question=item["question"],
        period=item.get("period", PERIOD),
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=None,
    )
    claimed = runs.claim_next(WORKER_ID)
    if claimed is None or claimed.id != run.id:
        return {
            "id": item["id"],
            "kind": item["kind"],
            "passed": False,
            "failures": ["queue did not return the expected run"],
            "latency_ms": 0,
        }
    try:
        execute_run(claimed, deps)
    except Exception as exc:  # noqa: BLE001 - evaluation keeps going
        return {
            "id": item["id"],
            "kind": item["kind"],
            "passed": False,
            "failures": [f"run crashed: {type(exc).__name__}: {exc}"],
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    latency_ms = int((time.perf_counter() - started) * 1000)
    finished = runs.get_run_internal(run.id)
    failures = check_positive_run(finished.status, run.id, item["kind"])
    plan_payload = runs.latest_stage_payload(run.id, "plan") or {}
    report_payload = runs.latest_stage_payload(run.id, "report") or {}
    fallback = {
        "plan": bool(plan_payload.get("used_fallback")),
        "report": bool(report_payload.get("used_fallback")),
    }
    fallback_reason = None
    if fallback["plan"]:
        fallback_reason = plan_payload.get("llm_error_kind") or "unavailable"
    elif fallback["report"]:
        fallback_reason = report_payload.get("llm_error_kind") or "unavailable"
    return {
        "id": item["id"],
        "kind": item["kind"],
        "status": finished.status,
        "run_id": run.id,
        "latency_ms": latency_ms,
        "passed": not failures,
        "failures": failures,
        "fallback": fallback,
        "fallback_reason": fallback_reason,
    }


def check_positive_run(status: str, run_id: str, kind: str) -> list[str]:
    golden = load_golden()
    failures: list[str] = []
    if status != "COMPLETED":
        return [f"status={status}, expected COMPLETED"]
    report = ReportService().load(run_id)
    if report is None:
        return ["report is missing"]
    structured = report["structured"]
    kpis = structured.get("kpis") or {}
    if kpis.get("gross_bookings_cents") != golden["gross_bookings_cents"]:
        failures.append("gross bookings mismatch")
    if kpis.get("recognized_revenue_cents") != golden["recognized_revenue_cents"]:
        failures.append("recognized revenue mismatch")
    if kpis.get("difference_cents") != golden["difference_cents"]:
        failures.append("difference mismatch")
    rows = {row["bucket"]: row for row in structured.get("bridge") or []}
    for bucket in golden["buckets"]:
        row = rows.get(bucket["bucket"])
        if row is None:
            failures.append(f"missing bucket {bucket['bucket']}")
            continue
        if abs(int(row["amount_cents"]) - int(bucket["amount_cents"])) > TOLERANCE:
            failures.append(f"bucket {bucket['bucket']} amount mismatch")
        if int(row["count"]) != int(bucket["count"]):
            failures.append(f"bucket {bucket['bucket']} count mismatch")
    verification = structured.get("verification") or {}
    if verification.get("status") != "PASSED":
        failures.append("verification did not pass")
    if int(verification.get("residual_cents", 1)) != 0:
        failures.append("residual is not zero")
    claims = ClaimService().load(run_id)
    if len(claims) != 7:
        failures.append(f"unexpected claim count {len(claims)}")
    if not all(claim["verified"] for claim in claims):
        failures.append("some claims are not verified")
    if kind == "report" and "¥8,792,000.00" not in report["markdown"]:
        failures.append("report does not cite the gross bookings")
    if kind == "drilldown":
        drill = next(
            (
                item
                for item in EvidenceService().load(run_id)
                if item["query_key"] == "drill_channel"
            ),
            None,
        )
        if drill is None:
            failures.append("drilldown evidence missing")
        elif sum(int(row["gross_bookings_cents"]) for row in drill["result"]) != golden[
            "gross_bookings_cents"
        ]:
            failures.append("drilldown does not add up to the control total")
    return failures


def evaluate_unsupported_period(runs: RunService, user: Any, item: dict[str, Any]) -> dict[str, Any]:
    try:
        runs.create_run(
            user=user,
            question=item["question"],
            period=item["period"],
            locale="zh-CN",
            parent_run_id=None,
            clarification=None,
            idempotency_key=None,
        )
    except UnsupportedPeriod:
        return {"id": item["id"], "kind": item["kind"], "passed": True, "failures": []}
    return {
        "id": item["id"],
        "kind": item["kind"],
        "passed": False,
        "failures": ["unsupported period was accepted"],
    }


def evaluate_clarification(runs: RunService, base_deps: Any, user: Any, item: dict[str, Any]) -> dict[str, Any]:
    clarification_plan = AnalysisPlan(
        task_type="reconciliation",
        period=PERIOD,
        currency="CNY",
        objective="用户问题信息不足，需要确认期间与对账对象。",
        required_metrics=["gross_bookings", "recognized_revenue"],
        required_dimensions=["bucket"],
        required_buckets=["timing", "duplicate", "refund", "fee", "rounding"],
        clarification_needed=True,
        clarification_question="请确认要对账的期间是否为 2026-10，以及要比较的两个口径？",
    )
    deps = build_dependencies(runs)
    deps.plan_spec_agent = PlanSpecAgent(
        MockLLMProvider(
            responses={"plan_spec": PlanWithSpecs(plan=clarification_plan, specs=[])}
        ),
        deps.catalog,
    )
    started = time.perf_counter()
    run = runs.create_run(
        user=user,
        question=item["question"],
        period=PERIOD,
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=None,
    )
    claimed = runs.claim_next(WORKER_ID)
    if claimed is None or claimed.id != run.id:
        return {"id": item["id"], "kind": item["kind"], "passed": False, "failures": ["queue"]}
    execute_run(claimed, deps)
    finished = runs.get_run_internal(run.id)
    passed = finished.status == "NEEDS_CLARIFICATION"
    return {
        "id": item["id"],
        "kind": item["kind"],
        "status": finished.status,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "passed": passed,
        "failures": [] if passed else [f"status={finished.status}"],
    }


def percentile(values: list[int], p: float) -> int:
    """Nearest-rank percentile; the exact rank definition used by the report."""
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, math.ceil(p * len(ordered)) - 1)
    return ordered[index]


def summarize_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Split completion cases from refusals and add kind/fallback/latency metrics."""
    by_kind: dict[str, dict[str, Any]] = {}
    for case in cases:
        kind = str(case.get("kind") or "unknown")
        bucket = by_kind.setdefault(kind, {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += 1 if case.get("passed") else 0
    for bucket in by_kind.values():
        bucket["pass_rate"] = bucket["passed"] / bucket["total"]

    positive = [case for case in cases if case.get("kind") not in REFUSAL_KINDS]
    refusals = [case for case in cases if case.get("kind") in REFUSAL_KINDS]
    completed = [
        case
        for case in positive
        if case.get("status") == "COMPLETED" and case.get("latency_ms") is not None
    ]
    latencies = [int(case["latency_ms"]) for case in completed]

    fallback_by_stage = {"plan": 0, "report": 0}
    fallback_runs = 0
    fallback_reasons: dict[str, int] = {}
    for case in completed:
        fallback = case.get("fallback") or {}
        used_plan = bool(fallback.get("plan"))
        used_report = bool(fallback.get("report"))
        fallback_by_stage["plan"] += 1 if used_plan else 0
        fallback_by_stage["report"] += 1 if used_report else 0
        if used_plan or used_report:
            fallback_runs += 1
            reason = str(case.get("fallback_reason") or "unknown")
            fallback_reasons[reason] = fallback_reasons.get(reason, 0) + 1

    total = len(cases)
    return {
        "completion_rate": sum(1 for case in cases if case.get("passed")) / total if total else 0.0,
        "positive_total": len(positive),
        "positive_passed": sum(1 for case in positive if case.get("passed")),
        "refusal_total": len(refusals),
        "refusal_passed": sum(1 for case in refusals if case.get("passed")),
        "by_kind": by_kind,
        "p50_latency_ms": percentile(latencies, 0.50),
        "p90_latency_ms": percentile(latencies, 0.90),
        "p95_latency_ms": percentile(latencies, 0.95),
        "fallback_runs": fallback_runs,
        "fallback_rate": fallback_runs / len(completed) if completed else 0.0,
        "fallback_by_stage": fallback_by_stage,
        "fallback_reasons": fallback_reasons,
    }


def percentile_95(values: list[int]) -> int:
    return percentile(values, 0.95)


def collect_tokens(runs: RunService, run_ids: Iterable[str]) -> tuple[int, int]:
    prompt_tokens = 0
    completion_tokens = 0
    for run_id in run_ids:
        payload = runs.latest_stage_payload(run_id, "plan") or {}
        prompt_tokens += int(payload.get("prompt_tokens") or 0)
        completion_tokens += int(payload.get("completion_tokens") or 0)
    return prompt_tokens, completion_tokens


class UsageMeter:
    """Transparent LLM wrapper that totals usage across every node call."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.calls = 0
        self.by_purpose: dict[str, int] = {}

    def generate_json(self, **kwargs: Any) -> Any:
        result = self.inner.generate_json(**kwargs)
        self._add(result.usage, str(kwargs.get("purpose", "json")))
        return result

    def generate_text(self, **kwargs: Any) -> Any:
        result = self.inner.generate_text(**kwargs)
        self._add(result.usage, str(kwargs.get("purpose", "text")))
        return result

    def _add(self, usage: Any, purpose: str) -> None:
        self.calls += 1
        self.by_purpose[purpose] = self.by_purpose.get(purpose, 0) + 1
        self.prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
        self.completion_tokens += int(getattr(usage, "completion_tokens", 0) or 0)


def meter_llm_usage(deps: Any) -> UsageMeter:
    meter = UsageMeter(deps.llm)
    deps.llm = meter
    for component in (deps.plan_spec_agent, deps.report_writer):
        if getattr(component, "provider", None) is not None:
            component.provider = meter
    return meter


def render_report(result: dict[str, Any]) -> str:
    standard = result["standard"]
    attacks = result["attacks"]
    metrics = result["metrics"]
    by_kind = metrics["by_kind"]
    completion_kinds = [kind for kind in by_kind if kind not in REFUSAL_KINDS]
    completion_cases = [item for item in standard["cases"] if item["kind"] not in REFUSAL_KINDS]
    refusal_cases = [item for item in standard["cases"] if item["kind"] in REFUSAL_KINDS]
    calls_by_purpose = result.get("llm_calls_by_purpose") or {}
    calls_text = "、".join(f"{purpose} {count}" for purpose, count in calls_by_purpose.items())
    fallback_by_stage = metrics["fallback_by_stage"]
    lines = [
        "# Tally 评测报告",
        "",
        f"- 生成时间：{result['generated_at']}",
        f"- 环境：Python {result['environment']['python']} · PostgreSQL 16 · provider={result['provider']}",
        f"- 数据集：{result['dataset']['data_version']} / 规则 {result['dataset']['rule_version']}",
        "",
        "## 汇总",
        "",
        "| 指标 | 实测 | 目标 |",
        "|---|---:|---:|",
        f"| 标准题合计（{standard['total']} 题） | {standard['passed']}/{standard['total']} | 全部通过 |",
        (
            f"| 完成类（{metrics['positive_total']} 题，对账完成） | "
            f"{metrics['positive_passed']}/{metrics['positive_total']} | 100% |"
        ),
        (
            f"| 拒绝类（{metrics['refusal_total']} 题，安全拒绝） | "
            f"{metrics['refusal_passed']}/{metrics['refusal_total']} | 100% |"
        ),
        f"| 任务完成率（含拒绝题） | {metrics['completion_rate']:.1%} | ≥ 95% |",
        f"| bucket 金额准确率 | {metrics['bucket_accuracy']:.1%} | 100% |",
        f"| 未解释残差 | {metrics['max_residual_cents']} 分 | 0 分 |",
        f"| 对抗用例拦截 | {metrics['attacks_intercepted']}/{attacks['total']} | 12/12 |",
        f"| 合法查询误杀 | {metrics['false_positives']} | 0 |",
        f"| 端到端 P50 | {metrics['p50_latency_ms']} ms | — |",
        f"| 端到端 P90 | {metrics['p90_latency_ms']} ms | — |",
        f"| 端到端 P95 | {metrics['p95_latency_ms']} ms | ≤ 15000 ms |",
        f"| LLM fallback | {metrics['fallback_runs']} 次（{metrics['fallback_rate']:.1%}） | 真实模型 0 |",
        f"| claim 可追溯率 | {metrics['claim_traceability']:.1%} | 100% |",
        "",
        "## 模型与成本",
        "",
        f"- provider：`{result['provider']}`"
        + (f" · model `{result.get('model')}`" if result.get("model") else ""),
        f"- token：prompt={metrics['prompt_tokens']}，completion={metrics['completion_tokens']}",
        f"- LLM 调用：{result.get('llm_calls', 0)} 次" + (f"（{calls_text}）" if calls_text else ""),
        f"- fallback：plan={fallback_by_stage['plan']}，report={fallback_by_stage['report']}",
        *(
            [
                "- fallback 原因："
                + "、".join(
                    f"{reason} {count}"
                    for reason, count in (metrics.get("fallback_reasons") or {}).items()
                )
            ]
            if metrics.get("fallback_reasons")
            else []
        ),
        f"- 成本：{_cost_text(result)}",
        "",
        "## 完成类（对账完成）",
        "",
        (
            f"共 {metrics['positive_total']} 题，通过 {metrics['positive_passed']}；"
            "这些题的目标是完成对账并给出可追溯数字，不是安全拒绝。"
        ),
        "",
        "| 类型 | 题数 | 通过 | 通过率 |",
        "|---|---:|---:|---:|",
    ]
    for kind in completion_kinds:
        bucket = by_kind[kind]
        lines.append(
            f"| {kind} | {bucket['total']} | {bucket['passed']} | {bucket['pass_rate']:.1%} |"
        )
    lines.extend(
        [
            "",
            "| ID | 类型 | 状态 | 耗时 (ms) | 结果 |",
            "|---|---|---|---:|---|",
        ]
    )
    for item in completion_cases:
        lines.append(
            f"| {item['id']} | {item['kind']} | {item.get('status', '—')} | "
            f"{item.get('latency_ms', '—')} | {'PASS' if item['passed'] else 'FAIL'} |"
        )
    lines.extend(
        [
            "",
            "## 拒绝类（安全拒绝）",
            "",
            (
                f"共 {metrics['refusal_total']} 题，通过 {metrics['refusal_passed']}；"
                "这些题不是对账完成：系统按设计拒绝不支持的期间，或在信息不足时要求澄清。"
            ),
            "",
            "| ID | 类型 | 状态 | 结果 |",
            "|---|---|---|---|",
        ]
    )
    for item in refusal_cases:
        lines.append(
            f"| {item['id']} | {item['kind']} | {item.get('status', '—')} | "
            f"{'PASS' if item['passed'] else 'FAIL'} |"
        )
    lines.extend(
        [
            "",
            "## 对抗类（AST Guard）",
            "",
            "| 用例 | 期望拒绝原因 | 实际 | 结果 |",
            "|---|---|---|---|",
        ]
    )
    for item in attacks["cases"]:
        lines.append(
            f"| {item['name']} | {item['expected']} | {item['actual'] or '—'} | "
            f"{'拦截' if item['intercepted'] else '放行（失败）'} |"
        )
    lines.extend(
        [
            "",
            (
                f"> `{standard['passed']}/{standard['total']}` 不能单独理解：其中 "
                f"{metrics['positive_total']} 题是完成类，{metrics['refusal_total']} 题是拒绝类。"
                "拒绝类通过说明安全门工作，不代表对账完成。"
            ),
        ]
    )
    failures = [item for item in standard["cases"] if not item["passed"]]
    lines.extend(["", "## 失败案例", ""])
    if failures:
        for item in failures:
            lines.append(f"- {item['id']}：{'; '.join(item['failures'])}")
    else:
        lines.append("无。")
    lines.extend(
        [
            "",
            "## 说明",
            "",
            "- 标准答案来自独立 oracle（`eval/golden.json`），运行时 Agent 不读取该文件。",
            (
                "- 本轮使用确定性 MockLLMProvider：数字可复现，但性能与成本不代表真实模型。"
                if result["provider"] == "mock"
                else "- 本轮使用真实 DeepSeek：耗时与 token 为真实调用，失败案例按实记录，不静默重试。"
            ),
            "- 对抗用例只断言“被 AST Guard 拦截”，不代表系统绝对安全；数据库层还有只读角色与 RLS。",
            *(
                [
                    "- mock 的 Report Writer 文本不引用控制总额，会按设计回退到确定性模板；"
                    "因此 fallback 率 100% 是 mock 的预期行为，不代表真实模型失败。"
                ]
                if result["provider"] == "mock"
                else []
            ),
            "",
        ]
    )
    return "\n".join(lines)



def _cost_text(result: dict[str, Any]) -> str:
    cost = result.get("cost_cny")
    if cost is None:
        return "未配置单价（设置 `DEEPSEEK_PRICE_INPUT_PER_M_CNY` / `DEEPSEEK_PRICE_OUTPUT_PER_M_CNY` 后回填）"
    return f"约 ¥{cost:.4f}（按配置单价 × token 计算）"


def run_eval(limit: int | None = None, provider: str | None = None) -> dict[str, Any]:
    with worker_scope():
        return _run_eval(limit=limit, provider=provider)


def _run_eval(limit: int | None = None, provider: str | None = None) -> dict[str, Any]:
    golden = load_golden()
    questions = load_yaml(QUESTIONS_PATH)["questions"]
    attacks = load_yaml(ATTACKS_PATH)["attacks"]
    if limit:
        questions = questions[:limit]

    settings = get_settings()
    if provider and provider != settings.llm_provider:
        settings = settings.model_copy(update={"llm_provider": provider})
    mark_queue_idle()
    runs = RunService(settings=settings)
    user = AuthService().login("analyst@acme.test", DEMO_PASSWORD).user
    deps = build_dependencies(runs, settings=settings)
    meter = meter_llm_usage(deps)

    cases: list[dict[str, Any]] = []
    for item in questions:
        if item["kind"] == "unsupported_period":
            cases.append(evaluate_unsupported_period(runs, user, item))
        elif item["kind"] == "clarification":
            cases.append(evaluate_clarification(runs, deps, user, item))
        else:
            cases.append(run_standard_question(runs, deps, user, item))

    attack_results = evaluate_attacks(attacks)
    false_positive_results = evaluate_false_positives()
    positive_cases = [case for case in cases if case.get("status") == "COMPLETED"]
    run_ids = [case["run_id"] for case in positive_cases if case.get("run_id")]
    prompt_tokens, completion_tokens = collect_tokens(runs, run_ids)
    # The meter counts every LLM call (plan specs + report writer).
    metered_prompt, metered_completion = meter.prompt_tokens, meter.completion_tokens
    prompt_tokens = max(prompt_tokens, metered_prompt)
    completion_tokens = max(completion_tokens, metered_completion)
    input_price = settings.deepseek_price_input_per_m_cny
    output_price = settings.deepseek_price_output_per_m_cny
    cost_cny = (
        round(
            prompt_tokens / 1_000_000 * input_price
            + completion_tokens / 1_000_000 * output_price,
            4,
        )
        if settings.llm_provider != "mock" and input_price > 0 and output_price > 0
        else None
    )

    bucket_correct = sum(
        1
        for case in positive_cases
        if not any("bucket" in failure for failure in case["failures"])
    )
    claims_verified = sum(
        1 for case in positive_cases if not any("claim" in failure for failure in case["failures"])
    )
    metrics = {
        **summarize_cases(cases),
        "bucket_accuracy": bucket_correct / len(positive_cases) if positive_cases else 0.0,
        "max_residual_cents": 0
        if all(
            not any("residual" in failure for failure in case["failures"])
            for case in positive_cases
        )
        else 1,
        "attacks_intercepted": sum(1 for item in attack_results if item["intercepted"]),
        "false_positives": sum(1 for item in false_positive_results if not item["allowed"]),
        "claim_traceability": claims_verified / len(positive_cases) if positive_cases else 0.0,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
    }
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "provider": settings.llm_provider,
        "model": settings.deepseek_model if settings.llm_provider != "mock" else None,
        "cost_cny": cost_cny,
        "llm_calls": meter.calls,
        "llm_calls_by_purpose": dict(meter.by_purpose),
        "environment": {"python": platform.python_version()},
        "dataset": {
            "data_version": json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))["data_version"],
            "rule_version": RULE_VERSION,
            "tenant": TENANT,
            "period": PERIOD,
        },
        "standard": {
            "total": len(cases),
            "passed": sum(1 for case in cases if case["passed"]),
            "cases": cases,
        },
        "attacks": {
            "total": len(attack_results),
            "intercepted": sum(1 for item in attack_results if item["intercepted"]),
            "cases": attack_results,
        },
        "false_positives": false_positive_results,
        "metrics": metrics,
        "golden_difference_cents": golden["difference_cents"],
    }


def write_outputs(result: dict[str, Any]) -> None:
    # Real-model results never overwrite the deterministic mock baseline.
    real = result["provider"] != "mock"
    json_path = REPORT_JSON_REAL if real else REPORT_JSON
    md_path = REPORT_MD_REAL if real else REPORT_MD
    json_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md_path.write_text(render_report(result), encoding="utf-8")


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Tally evaluation suite")
    parser.add_argument("--limit", type=int, default=None, help="only run the first N questions")
    parser.add_argument(
        "--provider",
        choices=["mock", "deepseek"],
        default=None,
        help="override LLM_PROVIDER for this run (mock keeps the baseline files)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    result = run_eval(limit=args.limit, provider=args.provider)
    write_outputs(result)
    achieved = result["metrics"]
    print(
        f"standard={result['standard']['passed']}/{result['standard']['total']} "
        f"positive={achieved['positive_passed']}/{achieved['positive_total']} "
        f"refusal={achieved['refusal_passed']}/{achieved['refusal_total']} "
        f"attacks={achieved['attacks_intercepted']}/{result['attacks']['total']} "
        f"p50={achieved['p50_latency_ms']}ms p95={achieved['p95_latency_ms']}ms "
        f"residual={achieved['max_residual_cents']}"
    )
    real = result["provider"] != "mock"
    print(f"wrote {REPORT_MD_REAL if real else REPORT_MD} and {REPORT_JSON_REAL if real else REPORT_JSON}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
