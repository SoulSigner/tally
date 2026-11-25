"""Unit tests for the QuerySpec contract.

QuerySpec is the only artefact the QuerySpec LLM may produce. It must never
carry a tenant, raw SQL, table names or free-form filters: those come from the
trusted execution context and the semantic catalogue.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.domain.queryspec import QuerySpec


def make_spec(**overrides: object) -> QuerySpec:
    payload = {
        "query_key": "control_totals",
        "intent": "control_totals",
        "period": "2026-10",
        "expected_grain": "one_row",
    }
    payload.update(overrides)
    return QuerySpec(**payload)


def test_valid_control_totals_spec() -> None:
    spec = make_spec()
    assert spec.group_by == []
    assert spec.filters == {}
    assert spec.limit == 100


def test_valid_bridge_spec() -> None:
    spec = make_spec(query_key="bridge", intent="difference_bridge", expected_grain="bucket")
    assert spec.intent == "difference_bridge"


def test_valid_drilldown_spec() -> None:
    spec = make_spec(
        query_key="drill_channel",
        intent="drilldown",
        group_by=["channel"],
        filters={"channel_id": "ch-tmall"},
        expected_grain="channel",
        limit=20,
    )
    assert spec.group_by == ["channel"]


def test_valid_samples_spec() -> None:
    spec = make_spec(
        query_key="samples_timing",
        intent="samples",
        filters={"bucket": "timing"},
        expected_grain="order",
        limit=10,
    )
    assert spec.filters["bucket"] == "timing"


def test_tenant_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_spec(tenant_id="globex-demo")


def test_tenant_filter_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_spec(filters={"tenant_id": "globex-demo"})


def test_unknown_filter_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_spec(filters={"sql": "DROP TABLE analytics.orders"})


def test_unknown_intent_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="free_sql")


@pytest.mark.parametrize("period", ["2026-13", "2026/10", "202610", "2026-1", ""])
def test_invalid_period_format_is_rejected(period: str) -> None:
    with pytest.raises(ValidationError):
        make_spec(period=period)


@pytest.mark.parametrize("query_key", ["1abc", "Q1", "", "a" * 65, "has space"])
def test_invalid_query_key_is_rejected(query_key: str) -> None:
    with pytest.raises(ValidationError):
        make_spec(query_key=query_key)


@pytest.mark.parametrize("limit", [0, -1, 1001])
def test_limit_must_stay_within_budget(limit: int) -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="samples", filters={"bucket": "timing"}, limit=limit)


def test_control_totals_must_not_group() -> None:
    with pytest.raises(ValidationError):
        make_spec(group_by=["channel"])


def test_difference_bridge_must_not_filter() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="difference_bridge", filters={"channel_id": "ch-tmall"})


def test_drilldown_requires_exactly_one_group_by() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="drilldown")
    with pytest.raises(ValidationError):
        make_spec(intent="drilldown", group_by=["channel", "region"])


def test_drilldown_rejects_unknown_group_by() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="drilldown", group_by=["customer_name"])


def test_samples_requires_a_bucket_filter() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="samples")


def test_samples_rejects_unknown_bucket() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="samples", filters={"bucket": "all"})


def test_duplicate_group_by_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="drilldown", group_by=["channel", "channel"])


def test_empty_filter_list_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_spec(intent="drilldown", group_by=["channel"], filters={"channel_id": []})


def test_filters_are_frozen() -> None:
    spec = make_spec()
    with pytest.raises(ValidationError):
        spec.limit = 5
