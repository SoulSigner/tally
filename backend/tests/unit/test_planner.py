"""Unit tests for Planner, Catalog Resolver and QuerySpec Agent."""

from __future__ import annotations

import pytest

from app.core.errors import ClarificationNeeded
from app.domain.plan import AnalysisPlan, QuerySpecList
from app.domain.planner import Planner
from app.domain.queryspec import QuerySpec
from app.domain.queryspec_agent import QuerySpecAgent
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


def test_planner_uses_the_llm_plan() -> None:
    provider = MockLLMProvider()
    outcome = Planner(provider).plan(question=QUESTION, period="2026-10", locale="zh-CN")
    assert outcome.used_fallback is False
    assert outcome.plan.period == "2026-10"
    assert outcome.usage is not None
    assert provider.calls[0]["purpose"] == "planner"


def test_planner_falls_back_when_the_provider_fails() -> None:
    provider = MockLLMProvider(failing_purposes={"planner"})
    outcome = Planner(provider).plan(question=QUESTION, period="2026-10", locale="zh-CN")
    assert outcome.used_fallback is True
    assert outcome.llm_error == "LLM_UNAVAILABLE"
    assert outcome.plan.required_buckets == list(bucket_order())


def test_planner_rejects_unknown_buckets_and_falls_back() -> None:
    provider = MockLLMProvider(
        responses={"planner": plan_payload(required_buckets=["mystery"])}
    )
    outcome = Planner(provider).plan(question=QUESTION, period="2026-10", locale="zh-CN")
    assert outcome.used_fallback is True


def test_planner_rejects_period_tampering_and_falls_back() -> None:
    provider = MockLLMProvider(responses={"planner": plan_payload(period="2026-09")})
    outcome = Planner(provider).plan(question=QUESTION, period="2026-10", locale="zh-CN")
    assert outcome.used_fallback is True
    assert outcome.plan.period == "2026-10"


def test_planner_can_request_clarification() -> None:
    provider = MockLLMProvider(
        responses={
            "planner": plan_payload(
                clarification_needed=True,
                clarification_question="请确认对账期间是否为 2026-10？",
            )
        }
    )
    outcome = Planner(provider).plan(question="帮我看看收入", period="2026-10", locale="zh-CN")
    assert outcome.plan.clarification_needed is True
    assert "2026-10" in (outcome.plan.clarification_question or "")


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


def test_queryspec_agent_accepts_a_valid_batch() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    specs = QuerySpecAgent(MockLLMProvider()).propose(resolved, question=QUESTION)
    assert {spec.intent for spec in specs} >= {"control_totals", "difference_bridge"}
    assert all(spec.period == "2026-10" for spec in specs)


def test_queryspec_agent_falls_back_on_provider_failure() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    specs = QuerySpecAgent(MockLLMProvider(failing_purposes={"queryspec"})).propose(
        resolved, question=QUESTION
    )
    assert [spec.query_key for spec in specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
    ]


def test_queryspec_agent_normalizes_llm_query_keys() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    renamed = QuerySpecList(
        specs=[
            QuerySpec(
                query_key="control_totals_2026_10",
                intent="control_totals",
                period="2026-10",
            ),
            QuerySpec(
                query_key="difference_bridge_2026_10",
                intent="difference_bridge",
                period="2026-10",
            ),
        ]
    )

    specs = QuerySpecAgent(MockLLMProvider(responses={"queryspec": renamed})).propose(
        resolved, question=QUESTION
    )

    assert [spec.query_key for spec in specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
    ]


def test_queryspec_agent_normalizes_unsupported_drilldown_dimensions() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    wrong_dimension = QuerySpecList(
        specs=[
            QuerySpec(
                query_key="control_totals",
                intent="control_totals",
                period="2026-10",
            ),
            QuerySpec(
                query_key="bridge",
                intent="difference_bridge",
                period="2026-10",
            ),
            QuerySpec(
                query_key="drill_channel",
                intent="drilldown",
                period="2026-10",
                group_by=["bucket"],
            ),
        ]
    )

    specs = QuerySpecAgent(
        MockLLMProvider(responses={"queryspec": wrong_dimension})
    ).propose(resolved, question=QUESTION)

    drill = next(spec for spec in specs if spec.intent == "drilldown")
    assert drill.group_by == ["channel"]


def test_queryspec_agent_requires_the_bridge() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    only_control = QuerySpecList(
        specs=[
            QuerySpec(
                query_key="control_totals",
                intent="control_totals",
                period="2026-10",
            )
        ]
    )
    specs = QuerySpecAgent(
        MockLLMProvider(responses={"queryspec": only_control})
    ).propose(resolved, question=QUESTION)
    assert {spec.intent for spec in specs} >= {"control_totals", "difference_bridge"}


def test_queryspec_agent_rejects_duplicate_keys() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    duplicated = QuerySpecList(
        specs=[
            QuerySpec(query_key="a", intent="control_totals", period="2026-10"),
            QuerySpec(query_key="a", intent="difference_bridge", period="2026-10"),
        ]
    )
    specs = QuerySpecAgent(
        MockLLMProvider(responses={"queryspec": duplicated})
    ).propose(resolved, question=QUESTION)
    assert [spec.query_key for spec in specs] == [
        "control_totals",
        "bridge",
        "drill_channel",
    ]


def test_queryspec_agent_rejects_period_changes() -> None:
    resolved = CatalogResolver().resolve(make_plan())
    changed = QuerySpecList(
        specs=[
            QuerySpec(query_key="control_totals", intent="control_totals", period="2026-09"),
            QuerySpec(query_key="bridge", intent="difference_bridge", period="2026-09"),
        ]
    )
    specs = QuerySpecAgent(
        MockLLMProvider(responses={"queryspec": changed})
    ).propose(resolved, question=QUESTION)
    assert all(spec.period == "2026-10" for spec in specs)
