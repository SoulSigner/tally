"""Semantic catalogue: the only allowlist for tables, columns, metrics and dims.

The LLM never sees table or column names that are not listed here, the compiler
never emits identifiers from anywhere else, and the Policy Guard re-validates
every identifier in the parsed SQL against this catalogue.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class ColumnDefinition:
    name: str
    data_type: str
    pii: bool = False
    aggregatable: bool = True


@dataclass(frozen=True, slots=True)
class TableDefinition:
    table_id: str
    schema: str
    name: str
    tenant_scoped: bool
    is_fact: bool
    estimated_rows: int
    period_column: str | None = None
    columns: Mapping[str, ColumnDefinition] = field(default_factory=dict)

    @property
    def qualified_name(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass(frozen=True, slots=True)
class MetricDefinition:
    metric_id: str
    name_zh: str
    description: str
    table_id: str | None
    value_column: str | None
    period_strategy: str


@dataclass(frozen=True, slots=True)
class DimensionDefinition:
    dimension_id: str
    name_zh: str
    column: str
    table_id: str
    requires_join: str | None = None


@dataclass(frozen=True, slots=True)
class FilterDefinition:
    filter_id: str
    name_zh: str
    column: str
    table_id: str
    requires_join: str | None = None


def _columns(*rows: tuple[str, str] | tuple[str, str, bool]) -> Mapping[str, ColumnDefinition]:
    definitions: dict[str, ColumnDefinition] = {}
    for row in rows:
        name, data_type = row[0], row[1]
        pii = bool(row[2]) if len(row) == 3 else False
        definitions[name] = ColumnDefinition(name=name, data_type=data_type, pii=pii)
    return MappingProxyType(definitions)


TABLES: tuple[TableDefinition, ...] = (
    TableDefinition(
        table_id="dim_tenant",
        schema="analytics",
        name="dim_tenant",
        tenant_scoped=True,
        is_fact=False,
        estimated_rows=2,
        columns=_columns(("tenant_id", "text"), ("name", "text")),
    ),
    TableDefinition(
        table_id="dim_region",
        schema="analytics",
        name="dim_region",
        tenant_scoped=True,
        is_fact=False,
        estimated_rows=12,
        columns=_columns(
            ("tenant_id", "text"), ("region_id", "text"), ("region_name", "text")
        ),
    ),
    TableDefinition(
        table_id="dim_channel",
        schema="analytics",
        name="dim_channel",
        tenant_scoped=True,
        is_fact=False,
        estimated_rows=10,
        columns=_columns(
            ("tenant_id", "text"),
            ("channel_id", "text"),
            ("channel_name", "text"),
            ("channel_type", "text"),
        ),
    ),
    TableDefinition(
        table_id="dim_category",
        schema="analytics",
        name="dim_category",
        tenant_scoped=True,
        is_fact=False,
        estimated_rows=12,
        columns=_columns(
            ("tenant_id", "text"),
            ("category_id", "text"),
            ("category_name", "text"),
            ("department", "text"),
        ),
    ),
    TableDefinition(
        table_id="dim_product",
        schema="analytics",
        name="dim_product",
        tenant_scoped=True,
        is_fact=False,
        estimated_rows=72,
        columns=_columns(
            ("tenant_id", "text"),
            ("product_id", "text"),
            ("sku", "text"),
            ("product_name", "text"),
            ("category_id", "text"),
            ("unit_cost_cents", "bigint"),
        ),
    ),
    TableDefinition(
        table_id="dim_customer",
        schema="analytics",
        name="dim_customer",
        tenant_scoped=True,
        is_fact=False,
        estimated_rows=3_400,
        columns=_columns(
            ("tenant_id", "text"),
            ("customer_id", "bigint"),
            ("customer_name", "text", True),
            ("email", "text", True),
            ("phone", "text", True),
            ("region_id", "text"),
            ("segment", "text"),
            ("created_at", "timestamptz"),
        ),
    ),
    TableDefinition(
        table_id="dim_calendar",
        schema="analytics",
        name="dim_calendar",
        tenant_scoped=False,
        is_fact=False,
        estimated_rows=730,
        columns=_columns(
            ("calendar_date", "date"),
            ("period", "char(7)"),
            ("is_business_day", "boolean"),
        ),
    ),
    TableDefinition(
        table_id="orders",
        schema="analytics",
        name="orders",
        tenant_scoped=True,
        is_fact=True,
        estimated_rows=52_730,
        columns=_columns(
            ("id", "bigint"),
            ("tenant_id", "text"),
            ("order_no", "text"),
            ("customer_id", "bigint"),
            ("region_id", "text"),
            ("channel_id", "text"),
            ("product_id", "text"),
            ("order_ts", "timestamptz"),
            ("currency", "char(3)"),
            ("gross_amount_cents", "bigint"),
            ("status", "text"),
            ("created_at", "timestamptz"),
        ),
    ),
    TableDefinition(
        table_id="payments",
        schema="analytics",
        name="payments",
        tenant_scoped=True,
        is_fact=True,
        estimated_rows=52_730,
        columns=_columns(
            ("id", "bigint"),
            ("tenant_id", "text"),
            ("order_id", "bigint"),
            ("payment_no", "text"),
            ("paid_ts", "timestamptz"),
            ("amount_cents", "bigint"),
            ("method", "text"),
            ("status", "text"),
        ),
    ),
    TableDefinition(
        table_id="refunds",
        schema="analytics",
        name="refunds",
        tenant_scoped=True,
        is_fact=True,
        estimated_rows=1_364,
        columns=_columns(
            ("id", "bigint"),
            ("tenant_id", "text"),
            ("payment_id", "bigint"),
            ("refund_no", "text"),
            ("refund_ts", "timestamptz"),
            ("amount_cents", "bigint"),
            ("reason", "text"),
            ("status", "text"),
        ),
    ),
    TableDefinition(
        table_id="settlements",
        schema="analytics",
        name="settlements",
        tenant_scoped=True,
        is_fact=True,
        estimated_rows=52_730,
        columns=_columns(
            ("id", "bigint"),
            ("tenant_id", "text"),
            ("payment_id", "bigint"),
            ("batch_id", "text"),
            ("settled_ts", "timestamptz"),
            ("gross_cents", "bigint"),
            ("fee_cents", "bigint"),
            ("net_cents", "bigint"),
        ),
    ),
    TableDefinition(
        table_id="finance_ledger",
        schema="analytics",
        name="finance_ledger",
        tenant_scoped=True,
        is_fact=True,
        estimated_rows=107_804,
        period_column="recognized_period",
        columns=_columns(
            ("id", "bigint"),
            ("tenant_id", "text"),
            ("order_id", "bigint"),
            ("entry_type", "text"),
            ("recognized_period", "char(7)"),
            ("recognized_ts", "timestamptz"),
            ("amount_cents", "bigint"),
            ("rule_version", "text"),
            ("source_batch_id", "text"),
            ("created_at", "timestamptz"),
        ),
    ),
    TableDefinition(
        table_id="reconciliation_rules",
        schema="analytics",
        name="reconciliation_rules",
        tenant_scoped=False,
        is_fact=False,
        estimated_rows=5,
        columns=_columns(
            ("id", "text"),
            ("version", "text"),
            ("bucket", "text"),
            ("priority", "int"),
            ("definition", "text"),
            ("sign_rule", "text"),
            ("owner", "text"),
            ("active", "boolean"),
        ),
    ),
)

METRICS: tuple[MetricDefinition, ...] = (
    MetricDefinition(
        metric_id="gross_bookings",
        name_zh="订单系统成交额",
        description="目标月创建的订单金额合计，含支付全额，未扣退款和手续费。",
        table_id="orders",
        value_column="gross_amount_cents",
        period_strategy="calendar",
    ),
    MetricDefinition(
        metric_id="recognized_revenue",
        name_zh="财务确认收入",
        description="目标月财务台账确认的收入，扣除退款和支付手续费，按 cutoff 归属期间。",
        table_id="finance_ledger",
        value_column="amount_cents",
        period_strategy="recognized_period",
    ),
    MetricDefinition(
        metric_id="difference",
        name_zh="总差额",
        description="财务确认收入减订单系统成交额，由 5 类 bucket 依次解释。",
        table_id=None,
        value_column=None,
        period_strategy="derived",
    ),
    MetricDefinition(
        metric_id="residual",
        name_zh="未解释残差",
        description="总差额减去 5 类 bucket 合计后的剩余金额，成功标准为 0。",
        table_id=None,
        value_column=None,
        period_strategy="derived",
    ),
)

DIMENSIONS: tuple[DimensionDefinition, ...] = (
    DimensionDefinition(
        dimension_id="bucket",
        name_zh="差异类型",
        column="entry_type",
        table_id="finance_ledger",
    ),
    DimensionDefinition(
        dimension_id="channel",
        name_zh="渠道",
        column="channel_id",
        table_id="orders",
    ),
    DimensionDefinition(
        dimension_id="region",
        name_zh="区域",
        column="region_id",
        table_id="orders",
    ),
    DimensionDefinition(
        dimension_id="category",
        name_zh="品类",
        column="category_id",
        table_id="dim_product",
        requires_join="analytics.dim_product",
    ),
    DimensionDefinition(
        dimension_id="segment",
        name_zh="客户分层",
        column="segment",
        table_id="dim_customer",
        requires_join="analytics.dim_customer",
    ),
    DimensionDefinition(
        dimension_id="period",
        name_zh="期间",
        column="period",
        table_id="dim_calendar",
    ),
)

FILTERS: tuple[FilterDefinition, ...] = (
    FilterDefinition(
        filter_id="channel_id",
        name_zh="渠道",
        column="channel_id",
        table_id="orders",
    ),
    FilterDefinition(
        filter_id="region_id",
        name_zh="区域",
        column="region_id",
        table_id="orders",
    ),
    FilterDefinition(
        filter_id="category_id",
        name_zh="品类",
        column="category_id",
        table_id="dim_product",
        requires_join="analytics.dim_product",
    ),
    FilterDefinition(
        filter_id="segment",
        name_zh="客户分层",
        column="segment",
        table_id="dim_customer",
        requires_join="analytics.dim_customer",
    ),
    FilterDefinition(
        filter_id="status",
        name_zh="订单状态",
        column="status",
        table_id="orders",
    ),
    FilterDefinition(
        filter_id="bucket",
        name_zh="差异类型",
        column="entry_type",
        table_id="finance_ledger",
    ),
)


class SemanticCatalog:
    def __init__(
        self,
        tables: tuple[TableDefinition, ...] = TABLES,
        metrics: tuple[MetricDefinition, ...] = METRICS,
        dimensions: tuple[DimensionDefinition, ...] = DIMENSIONS,
        filters: tuple[FilterDefinition, ...] = FILTERS,
        supported_periods: tuple[str, ...] = ("2026-10",),
        currency: str = "CNY",
    ) -> None:
        self._tables = {table.table_id: table for table in tables}
        self._metrics = {metric.metric_id: metric for metric in metrics}
        self._dimensions = {dimension.dimension_id: dimension for dimension in dimensions}
        self._filters = {item.filter_id: item for item in filters}
        self.supported_periods = supported_periods
        self.currency = currency

    def table(self, table_id: str) -> TableDefinition:
        return self._tables[table_id]

    def tables(self) -> tuple[TableDefinition, ...]:
        return tuple(self._tables.values())

    def qualified_tables(self) -> frozenset[str]:
        return frozenset(table.qualified_name for table in self._tables.values())

    def qualified_name(self, table_id: str) -> str:
        return self.table(table_id).qualified_name

    def column(self, table_id: str, column: str) -> ColumnDefinition:
        return self.table(table_id).columns[column]

    def columns(self, table_id: str) -> frozenset[str]:
        return frozenset(self.table(table_id).columns)

    def pii_columns(self) -> frozenset[tuple[str, str]]:
        return frozenset(
            (table.table_id, column.name)
            for table in self._tables.values()
            for column in table.columns.values()
            if column.pii
        )

    def metrics(self) -> tuple[MetricDefinition, ...]:
        return tuple(self._metrics.values())

    def metric(self, metric_id: str) -> MetricDefinition:
        return self._metrics[metric_id]

    def dimensions(self) -> tuple[DimensionDefinition, ...]:
        return tuple(self._dimensions.values())

    def dimension(self, dimension_id: str) -> DimensionDefinition:
        return self._dimensions[dimension_id]

    def filters(self) -> tuple[FilterDefinition, ...]:
        return tuple(self._filters.values())

    def filter(self, filter_id: str) -> FilterDefinition:
        return self._filters[filter_id]

    def fact_tables(self) -> tuple[TableDefinition, ...]:
        return tuple(table for table in self._tables.values() if table.is_fact)

    def period_columns(self) -> frozenset[str]:
        return frozenset({"period", "recognized_period"})

    def supports_period(self, period: str) -> bool:
        return period in self.supported_periods

    def estimated_rows(self, table_id: str) -> int:
        return self.table(table_id).estimated_rows


_CATALOG = SemanticCatalog()


def get_catalog() -> SemanticCatalog:
    return _CATALOG
