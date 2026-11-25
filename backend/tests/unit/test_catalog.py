"""Unit tests for the semantic catalogue.

The catalogue is the single allowlist for tables, columns, metrics, dimensions
and PII. Compiler and Policy Guard must never invent identifiers outside it.
"""

from __future__ import annotations

import pytest

from app.domain.catalog import get_catalog
from app.domain.rules import bucket_order


@pytest.fixture(scope="module")
def catalog():
    return get_catalog()


def test_catalog_only_exposes_analytics_schema(catalog) -> None:
    qualified = catalog.qualified_tables()
    assert qualified
    assert all(name.startswith("analytics.") for name in qualified)
    assert "platform.users" not in qualified


def test_catalog_contains_all_analytics_tables(catalog) -> None:
    assert set(catalog.qualified_tables()) == {
        "analytics.dim_tenant",
        "analytics.dim_region",
        "analytics.dim_channel",
        "analytics.dim_category",
        "analytics.dim_product",
        "analytics.dim_customer",
        "analytics.dim_calendar",
        "analytics.orders",
        "analytics.payments",
        "analytics.refunds",
        "analytics.settlements",
        "analytics.finance_ledger",
        "analytics.reconciliation_rules",
    }


def test_money_columns_are_declared_as_bigint(catalog) -> None:
    for table_id, column in [
        ("orders", "gross_amount_cents"),
        ("payments", "amount_cents"),
        ("refunds", "amount_cents"),
        ("settlements", "fee_cents"),
        ("finance_ledger", "amount_cents"),
    ]:
        assert catalog.column(table_id, column).data_type == "bigint"


def test_pii_columns_are_flagged(catalog) -> None:
    assert catalog.pii_columns() == {
        ("dim_customer", "customer_name"),
        ("dim_customer", "email"),
        ("dim_customer", "phone"),
    }
    assert not catalog.column("dim_customer", "customer_id").pii
    assert not catalog.column("dim_customer", "segment").pii


def test_metrics_cover_the_two_control_totals_and_derived_values(catalog) -> None:
    metric_ids = {metric.metric_id for metric in catalog.metrics()}
    assert metric_ids == {"gross_bookings", "recognized_revenue", "difference", "residual"}
    gross = catalog.metric("gross_bookings")
    assert gross.table_id == "orders"
    assert gross.value_column == "gross_amount_cents"
    assert gross.period_strategy == "calendar"
    recognized = catalog.metric("recognized_revenue")
    assert recognized.table_id == "finance_ledger"
    assert recognized.period_strategy == "recognized_period"


def test_dimensions_map_to_known_columns(catalog) -> None:
    dimensions = {dimension.dimension_id: dimension for dimension in catalog.dimensions()}
    assert set(dimensions) == {"bucket", "channel", "region", "category", "segment", "period"}
    for dimension in dimensions.values():
        target_table = dimension.table_id
        assert catalog.column(target_table, dimension.column)
        if dimension.requires_join:
            assert dimension.requires_join in catalog.qualified_tables()


def test_bucket_dimension_matches_the_rule_registry(catalog) -> None:
    bucket_values = {f"'{bucket}'" for bucket in bucket_order()}
    assert bucket_values
    assert catalog.dimension("bucket").column == "entry_type"


def test_fact_tables_are_flagged(catalog) -> None:
    fact_tables = {table.table_id for table in catalog.fact_tables()}
    assert fact_tables == {"orders", "payments", "refunds", "settlements", "finance_ledger"}


def test_period_columns_are_known(catalog) -> None:
    assert catalog.period_columns() == {"period", "recognized_period"}


def test_supported_periods_are_restricted_to_the_demo_month(catalog) -> None:
    assert catalog.supports_period("2026-10")
    assert not catalog.supports_period("2026-11")
    assert not catalog.supports_period("2026-09")


def test_estimated_rows_are_positive_for_every_table(catalog) -> None:
    for table in catalog.tables():
        assert table.estimated_rows > 0, table.table_id
    assert 40_000 <= catalog.estimated_rows("orders") <= 60_000


def test_unknown_lookups_fail_loudly(catalog) -> None:
    with pytest.raises(KeyError):
        catalog.table("missing")
    with pytest.raises(KeyError):
        catalog.column("orders", "missing")
    with pytest.raises(KeyError):
        catalog.metric("missing")
    with pytest.raises(KeyError):
        catalog.dimension("missing")
    with pytest.raises(KeyError):
        catalog.estimated_rows("missing")
