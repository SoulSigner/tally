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

# Deterministic downstream stages (Analyst/Verifier) look evidence up by these
# canonical keys, so an LLM-chosen label is normalized instead of trusted.
CANONICAL_KEYS: dict[str, str] = {
    "control_totals": "control_totals",
    "difference_bridge": "bridge",
    "drilldown": "drill_channel",
}

# The compiler's drilldown template only groups by these semantic dimensions.
DRILLDOWN_DIMENSIONS = ("channel", "region", "category", "segment", "period")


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
        normalized = [self._normalize(spec) for spec in specs]
        keys = [spec.query_key for spec in normalized]
        if len(keys) != len(set(keys)):
            raise LLMUnavailable("queryspec agent returned duplicate query keys")
        intents = {spec.intent for spec in normalized}
        if not set(REQUIRED_INTENTS) <= intents:
            raise LLMUnavailable("queryspec agent dropped a required query")
        if any(spec.period != period for spec in normalized):
            raise LLMUnavailable("queryspec agent changed the period")
        if "drill_channel" not in keys and len(normalized) < self.max_queries:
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

    @staticmethod
    def _normalize(spec: QuerySpec) -> QuerySpec:
        """Rewrite LLM-chosen query keys to the canonical keys the graph expects."""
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
