"""Planner: user question -> AnalysisPlan, with a deterministic fallback.

The LLM is allowed to shape the plan, but not to change the period, the metric
vocabulary or the five buckets. Anything outside the catalogue is rejected and
turns into the deterministic plan (or a clarification request).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import LLMUnavailable
from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.plan import AnalysisPlan
from app.domain.rules import bucket_order
from app.llm.base import LLMProvider, LLMUsage
from app.llm.mock import MockLLMProvider
from app.llm.prompt_loader import load_prompt

DEFAULT_METRICS = ("gross_bookings", "recognized_revenue", "difference", "residual")
DEFAULT_DIMENSIONS = ("bucket",)


@dataclass(frozen=True, slots=True)
class PlanningOutcome:
    plan: AnalysisPlan
    used_fallback: bool = False
    llm_error: str | None = None
    usage: LLMUsage | None = None


class Planner:
    def __init__(
        self,
        provider: LLMProvider | None = None,
        catalog: SemanticCatalog | None = None,
    ) -> None:
        self.provider = provider or MockLLMProvider()
        self.catalog = catalog or get_catalog()

    def plan(self, *, question: str, period: str, locale: str) -> PlanningOutcome:
        user_prompt = (
            f"PERIOD: {period}\nLOCALE: {locale}\nQUESTION: {question}\n\n"
            f"可选指标: {', '.join(metric.metric_id for metric in self.catalog.metrics())}\n"
            f"可选 bucket: {', '.join(bucket_order())}\n"
        )
        try:
            result = self.provider.generate_json(
                system=load_prompt("planner"),
                user=user_prompt,
                schema=AnalysisPlan,
                purpose="planner",
            )
            plan = result.payload
            assert isinstance(plan, AnalysisPlan)
            self._validate(plan, period=period)
            return PlanningOutcome(plan=plan, usage=result.usage)
        except LLMUnavailable as exc:
            return PlanningOutcome(
                plan=self.fallback_plan(question=question, period=period, locale=locale),
                used_fallback=True,
                llm_error=exc.code,
            )

    def _validate(self, plan: AnalysisPlan, *, period: str) -> None:
        if plan.period != period:
            raise LLMUnavailable("planner changed the requested period")
        known_metrics = {metric.metric_id for metric in self.catalog.metrics()}
        if not set(plan.required_metrics) <= known_metrics:
            raise LLMUnavailable("planner requested unknown metrics")
        if not set(plan.required_buckets) <= set(bucket_order()):
            raise LLMUnavailable("planner requested unknown buckets")
        if plan.clarification_needed and not plan.clarification_question:
            raise LLMUnavailable("planner requested clarification without a question")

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
