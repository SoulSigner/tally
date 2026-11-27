"""PlanSpec Agent: one LLM call -> AnalysisPlan + QuerySpec[].

Merges the former Planner and QuerySpec Agent round trips. The LLM may shape
the plan and choose approved query shapes, but it cannot change the period, the
metric vocabulary, the five buckets, or emit SQL. Everything outside the
catalogue is rejected and replaced by the deterministic fallback.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import LLMUnavailable
from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.plan import AnalysisPlan, PlanWithSpecs
from app.domain.queryspec import QuerySpec
from app.domain.rules import RULE_VERSION, bucket_order
from app.llm.base import LLMProvider, LLMUsage
from app.llm.mock import MockLLMProvider
from app.llm.prompt_loader import load_prompt

DEFAULT_METRICS = ("gross_bookings", "recognized_revenue", "difference", "residual")
DEFAULT_DIMENSIONS = ("bucket",)

REQUIRED_INTENTS = ("control_totals", "difference_bridge")

# Deterministic downstream stages look evidence up by these canonical keys, so
# an LLM-chosen label is normalized instead of trusted.
CANONICAL_KEYS: dict[str, str] = {
    "control_totals": "control_totals",
    "difference_bridge": "bridge",
    "drilldown": "drill_channel",
}

# The compiler's drilldown template only groups by these semantic dimensions.
DRILLDOWN_DIMENSIONS = ("channel", "region", "category", "segment", "period")


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def fallback_specs(period: str) -> list[QuerySpec]:
    """The minimum query set that downstream deterministic stages require."""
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


@dataclass(frozen=True, slots=True)
class PlanSpecOutcome:
    plan: AnalysisPlan
    specs: tuple[QuerySpec, ...] = ()
    used_fallback: bool = False
    llm_error: str | None = None
    llm_error_kind: str | None = None
    llm_error_status: int | None = None
    llm_error_attempts: int | None = None
    usage: LLMUsage | None = None


class PlanSpecAgent:
    def __init__(
        self,
        provider: LLMProvider | None = None,
        catalog: SemanticCatalog | None = None,
        *,
        max_queries: int = 5,
    ) -> None:
        self.provider = provider or MockLLMProvider()
        self.catalog = catalog or get_catalog()
        self.max_queries = max_queries

    def plan(self, *, question: str, period: str, locale: str) -> PlanSpecOutcome:
        user_prompt = (
            f"PERIOD: {period}\nLOCALE: {locale}\nQUESTION: {question}\n"
            f"RULE_VERSION: {RULE_VERSION}\n\n"
            f"可选指标: {', '.join(metric.metric_id for metric in self.catalog.metrics())}\n"
            f"可选 bucket: {', '.join(bucket_order())}\n"
            f"可用维度: {', '.join(DRILLDOWN_DIMENSIONS)}\n"
        )
        try:
            result = self.provider.generate_json(
                system=load_prompt("plan_spec"),
                user=user_prompt,
                schema=PlanWithSpecs,
                purpose="plan_spec",
            )
        except LLMUnavailable as exc:
            return self._fallback(
                question=question, period=period, locale=locale, error=exc
            )

        payload = result.payload
        assert isinstance(payload, PlanWithSpecs)
        try:
            self._validate_plan(payload.plan, period=period)
        except LLMUnavailable as exc:
            return self._fallback(
                question=question, period=period, locale=locale, error=exc
            )

        if payload.plan.clarification_needed:
            # The plan stage stops before any query runs; specs are not needed.
            return PlanSpecOutcome(plan=payload.plan, usage=result.usage)

        try:
            specs = tuple(self.validate_specs(payload.specs, period=period))
        except LLMUnavailable as exc:
            # Keep a valid plan; only the query selection degrades.
            return PlanSpecOutcome(
                plan=payload.plan,
                specs=tuple(fallback_specs(period)),
                used_fallback=True,
                llm_error=exc.code,
                llm_error_kind=str(exc.details.get("kind") or "invalid_specs"),
                llm_error_status=_optional_int(exc.details.get("status")),
                llm_error_attempts=_optional_int(exc.details.get("attempts")),
                usage=result.usage,
            )
        return PlanSpecOutcome(plan=payload.plan, specs=specs, usage=result.usage)

    def validate_specs(self, specs: list[QuerySpec], *, period: str) -> list[QuerySpec]:
        """Normalize keys/dimensions, drop redundant specs, enforce the contract.

        Multiple drilldowns all normalize to `drill_channel`; downstream stages
        consume exactly one, so the first one wins deterministically instead of
        failing the whole run.
        """
        if not specs:
            raise LLMUnavailable("plan spec agent returned no queries")
        normalized: list[QuerySpec] = []
        seen: set[str] = set()
        for raw in specs:
            candidate = self._normalize(raw)
            if candidate.query_key in seen:
                continue
            seen.add(candidate.query_key)
            normalized.append(candidate)
        if len(normalized) > self.max_queries:
            raise LLMUnavailable("plan spec agent returned too many queries")
        intents = {spec.intent for spec in normalized}
        if not set(REQUIRED_INTENTS) <= intents:
            raise LLMUnavailable("plan spec agent dropped a required query")
        if any(spec.period != period for spec in normalized):
            raise LLMUnavailable("plan spec agent changed the period")
        if "drill_channel" not in seen and len(normalized) < self.max_queries:
            normalized.append(
                QuerySpec(
                    query_key="drill_channel",
                    intent="drilldown",
                    period=period,
                    group_by=["channel"],
                    expected_grain="channel",
                    limit=10,
                )
            )
        return normalized

    def _normalize(self, spec: QuerySpec) -> QuerySpec:
        updates: dict[str, object] = {}
        canonical = CANONICAL_KEYS.get(spec.intent)
        if canonical and spec.query_key != canonical:
            updates["query_key"] = canonical
        if spec.intent == "drilldown":
            supported = [
                dimension
                for dimension in (spec.group_by or [])
                if dimension in DRILLDOWN_DIMENSIONS
            ]
            if not supported:
                supported = ["channel"]
            if spec.group_by != supported:
                updates["group_by"] = supported
            if not spec.expected_grain:
                updates["expected_grain"] = "channel"
        return spec.model_copy(update=updates) if updates else spec

    def _validate_plan(self, plan: AnalysisPlan, *, period: str) -> None:
        if plan.period != period:
            raise LLMUnavailable("plan spec agent changed the requested period")
        known_metrics = {metric.metric_id for metric in self.catalog.metrics()}
        if not set(plan.required_metrics) <= known_metrics:
            raise LLMUnavailable("plan spec agent requested unknown metrics")
        if not set(plan.required_buckets) <= set(bucket_order()):
            raise LLMUnavailable("plan spec agent requested unknown buckets")
        if plan.clarification_needed and not plan.clarification_question:
            raise LLMUnavailable("plan spec agent requested clarification without a question")

    def fallback_plan(self, *, question: str, period: str, locale: str) -> AnalysisPlan:
        return AnalysisPlan(
            task_type="reconciliation",
            period=period,
            currency="CNY",
            objective=f"对 {period} 的收入差异进行对账（{locale}）：{question[:200]}",
            required_metrics=list(DEFAULT_METRICS),
            required_dimensions=list(DEFAULT_DIMENSIONS),
            required_buckets=list(bucket_order()),
        )

    def _fallback(
        self, *, question: str, period: str, locale: str, error: LLMUnavailable
    ) -> PlanSpecOutcome:
        return PlanSpecOutcome(
            plan=self.fallback_plan(question=question, period=period, locale=locale),
            specs=tuple(fallback_specs(period)),
            used_fallback=True,
            llm_error=error.code,
            llm_error_kind=str(error.details.get("kind") or "unavailable"),
            llm_error_status=_optional_int(error.details.get("status")),
            llm_error_attempts=_optional_int(error.details.get("attempts")),
        )
