"""Unit tests for the combined PlanSpec Agent and the catalog resolver."""

from __future__ import annotations

import pytest

from app.core.errors import ClarificationNeeded, LLMUnavailable
from app.domain.plan import AnalysisPlan, PlanWithSpecs
from app.domain.plan_spec_agent import PlanSpecAgent
from app.domain.queryspec import QuerySpec
from app.domain.resolver import CatalogResolver
from app.domain.rules import RULE_VERSION, bucket_order
from app.llm.mock import MockLLMProvider

QUESTION = "2026 年 10 月财务确认收入比订单系统少 372,000，差异在哪里？"


def plan_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "task_type": "reconciliation",
        "period": "2026-10",
        "currency": "CNY",
        "objective": "对账",
        "required_metrics": ["gross_bookings", "recognized_revenue", "difference", "residual"],
        "required_dimensions": ["bucket"],
        "required_buckets": list(bucket_order()),
    }
    payload.update(overrides)
    return payload


def make_plan(**overrides: object) -> AnalysisPlan:
    return AnalysisPlan.model_validate(plan_payload(**overrides))


def spec(
    query_key: str = "control_totals",
    intent: str = "control_totals",
    *,
    period: str = "2026-10",
    group_by: list[str] | None = None,
) -> QuerySpec:
    return QuerySpec(
        query_key=query_key,
        intent=intent,  # type: ignore[arg-type]
        period=period,
        group_by=group_by or [],
        expected_grain="one_row",
    )


def core_specs() -> list[QuerySpec]:
    return [
        spec(),
        spec("bridge", "difference_bridge"),
    ]


def provider_with(*, plan: AnalysisPlan | None = None, specs: list[QuerySpec]) -> MockLLMProvider:
    return MockLLMProvider(
        responses={
            "plan_spec": PlanWithSpecs(plan=plan or make_plan(), specs=specs),
        }
    )


def test_plan_spec_agent_uses_one_llm_call() -> None:
    provider = MockLLMProvider()

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is False
    assert outcome.plan.period == "2026-10"
    assert {item.intent for item in outcome.specs} >= {
        "control_totals",
        "difference_bridge",
    }
    assert len(provider.calls) == 1
    assert provider.calls[0]["purpose"] == "plan_spec"


def test_plan_fallback_persists_the_provider_error_details() -> None:
    class FailingProvider:
        def generate_json(self, **kwargs: object) -> object:
            raise LLMUnavailable(
                "rate limited",
                details={"kind": "rate_limit", "status": 429, "attempts": 2},
            )

    outcome = PlanSpecAgent(FailingProvider()).plan(  # type: ignore[arg-type]
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is True
    assert outcome.llm_error == "LLM_UNAVAILABLE"
    assert outcome.llm_error_kind == "rate_limit"
    assert outcome.llm_error_status == 429
    assert outcome.llm_error_attempts == 2


def test_plan_spec_agent_falls_back_when_the_provider_fails() -> None:
    outcome = PlanSpecAgent(MockLLMProvider(failing_purposes={"plan_spec"})).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is True
    assert outcome.llm_error == "LLM_UNAVAILABLE"
    assert outcome.plan.required_buckets == list(bucket_order())
    assert [item.query_key for item in outcome.specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
    ]


def test_plan_spec_agent_rejects_unknown_buckets_and_falls_back() -> None:
    provider = provider_with(
        plan=make_plan(required_buckets=["mystery"]), specs=core_specs()
    )

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is True
    assert outcome.plan.required_buckets == list(bucket_order())


def test_plan_spec_agent_rejects_period_tampering_and_falls_back() -> None:
    provider = provider_with(plan=make_plan(period="2026-09"), specs=core_specs())

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is True
    assert outcome.plan.period == "2026-10"


def test_plan_spec_agent_can_request_clarification() -> None:
    plan = make_plan(
        clarification_needed=True,
        clarification_question="请确认对账期间是否为 2026-10？",
    )
    provider = provider_with(plan=plan, specs=[])

    outcome = PlanSpecAgent(provider).plan(
        question="帮我看看收入", period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is False
    assert outcome.plan.clarification_needed is True
    assert outcome.specs == ()
    assert "2026-10" in (outcome.plan.clarification_question or "")


def test_plan_spec_agent_keeps_a_valid_plan_when_only_specs_are_invalid() -> None:
    plan = make_plan(objective="LLM 计划")
    provider = provider_with(plan=plan, specs=[spec()])

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.plan == plan
    assert outcome.used_fallback is True
    assert outcome.llm_error == "LLM_UNAVAILABLE"
    assert [item.query_key for item in outcome.specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
    ]


def test_plan_spec_agent_normalizes_llm_query_keys() -> None:
    provider = provider_with(
        specs=[
            spec("control_totals_2026_10", "control_totals"),
            spec("difference_bridge_2026_10", "difference_bridge"),
        ]
    )

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert [item.query_key for item in outcome.specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
    ]


def test_plan_spec_agent_normalizes_unsupported_drilldown_dimensions() -> None:
    provider = provider_with(
        specs=[
            *core_specs(),
            spec("drill_channel", "drilldown", group_by=["bucket"]),
        ]
    )

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    drill = next(item for item in outcome.specs if item.intent == "drilldown")
    assert drill.group_by == ["channel"]


def test_plan_spec_agent_keeps_the_first_of_duplicate_drilldowns() -> None:
    # A real DeepSeek response asked for both channel and category drilldowns;
    # both normalize to `drill_channel`, so the deterministic rule is first-wins
    # instead of failing the whole run.
    provider = provider_with(
        specs=[
            *core_specs(),
            spec("drill_channel", "drilldown", group_by=["channel"]),
            spec("drill_category", "drilldown", group_by=["category"]),
            QuerySpec(
                query_key="samples_timing",
                intent="samples",
                period="2026-10",
                filters={"bucket": "timing"},
                expected_grain="one_row",
            ),
        ]
    )

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is False
    assert [item.query_key for item in outcome.specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
        "samples_timing",
    ]
    drill = next(item for item in outcome.specs if item.intent == "drilldown")
    assert drill.group_by == ["channel"]


def test_plan_spec_agent_dedupes_repeated_core_queries() -> None:
    provider = provider_with(
        specs=[
            spec("control_totals", "control_totals"),
            spec("control_totals_again", "control_totals"),
            spec("bridge", "difference_bridge"),
        ]
    )

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is False
    assert [item.query_key for item in outcome.specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
    ]


def test_plan_spec_agent_rejects_spec_period_changes() -> None:
    changed = [
        spec(period="2026-09"),
        spec("bridge", "difference_bridge", period="2026-09"),
    ]
    provider = provider_with(specs=changed)

    outcome = PlanSpecAgent(provider).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is True
    assert all(item.period == "2026-10" for item in outcome.specs)


def test_resolver_builds_the_resolved_plan() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    assert resolved.rule_version == RULE_VERSION
    assert resolved.metric_ids == ["gross_bookings", "recognized_revenue", "difference", "residual"]
    assert "orders" in resolved.table_ids
    assert "finance_ledger" in resolved.table_ids
    assert [rule.bucket for rule in resolved.rules] == list(bucket_order())
    assert [rule.priority for rule in resolved.rules] == [1, 2, 3, 4, 5]
    assert "dim_customer.email" in resolved.restricted_columns


def test_resolver_rejects_unknown_metrics() -> None:
    with pytest.raises(ClarificationNeeded):
        CatalogResolver().resolve(make_plan(required_metrics=["ebitda"]))


def test_resolver_rejects_unknown_buckets() -> None:
    with pytest.raises(ClarificationNeeded):
        CatalogResolver().resolve(make_plan(required_buckets=["mystery"]))
