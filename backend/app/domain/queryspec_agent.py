"""QuerySpec Agent: ResolvedPlan -> QuerySpec[] with strict validation.

The LLM may choose which approved query shapes to run, but the spec set must
always contain the control totals and the difference bridge, and it can never
introduce SQL, tables, tenants or unknown enums (Pydantic + enums enforce that).
"""

from __future__ import annotations

from app.core.errors import LLMUnavailable
from app.domain.catalog import get_catalog
from app.domain.plan import QuerySpecList, ResolvedPlan
from app.domain.queryspec import QuerySpec
from app.llm.base import LLMProvider
from app.llm.mock import MockLLMProvider
from app.llm.prompt_loader import load_prompt

REQUIRED_INTENTS = ("control_totals", "difference_bridge")


class QuerySpecAgent:
    def __init__(
        self,
        provider: LLMProvider | None = None,
        *,
        max_queries: int = 5,
    ) -> None:
        self.provider = provider or MockLLMProvider()
        self.max_queries = max_queries
        self.catalog = get_catalog()

    def propose(self, resolved: ResolvedPlan, *, question: str) -> list[QuerySpec]:
        period = resolved.plan.period
        user_prompt = (
            f"PERIOD: {period}\nQUESTION: {question}\n"
            f"PLAN: {resolved.plan.model_dump_json()}\n"
            f"RULES: {resolved.rule_version}\n"
            f"可用查询意图: control_totals, difference_bridge, drilldown, samples\n"
            f"可用维度: bucket, channel, region, category, segment, period\n"
        )
        try:
            result = self.provider.generate_json(
                system=load_prompt("queryspec"),
                user=user_prompt,
                schema=QuerySpecList,
                purpose="queryspec",
            )
            batch = result.payload
            assert isinstance(batch, QuerySpecList)
            return self._validate(batch.specs, period=period)
        except LLMUnavailable:
            return self.fallback_specs(period)

    def _validate(self, specs: list[QuerySpec], *, period: str) -> list[QuerySpec]:
        if len(specs) > self.max_queries:
            raise LLMUnavailable("queryspec agent returned too many queries")
        keys = [spec.query_key for spec in specs]
        if len(keys) != len(set(keys)):
            raise LLMUnavailable("queryspec agent returned duplicate query keys")
        intents = {spec.intent for spec in specs}
        if not set(REQUIRED_INTENTS) <= intents:
            raise LLMUnavailable("queryspec agent dropped a required query")
        if any(spec.period != period for spec in specs):
            raise LLMUnavailable("queryspec agent changed the period")
        return list(specs)

    def fallback_specs(self, period: str) -> list[QuerySpec]:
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
