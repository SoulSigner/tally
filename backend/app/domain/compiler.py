"""Deterministic SQL compiler.

Only this module produces SQL text. Identifiers come from the semantic
catalogue, values are always bound parameters, and the tenant comes from the
trusted ExecutionContext - never from the QuerySpec or the LLM.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.errors import CompileError, UnsupportedPeriod
from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.context import ExecutionContext
from app.domain.queryspec import QuerySpec

CONTROL_TOTALS_SQL = """
SELECT
    COALESCE(SUM(o.gross_amount_cents), 0)::bigint AS gross_bookings_cents,
    COALESCE(
        (
            SELECT SUM(l.amount_cents)
            FROM analytics.finance_ledger l
            WHERE l.tenant_id = %(tenant_id)s
              AND l.recognized_period = %(period)s
        ),
        0
    )::bigint AS recognized_revenue_cents
FROM analytics.orders o
JOIN analytics.dim_calendar d
  ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
WHERE o.tenant_id = %(tenant_id)s
  AND d.period = %(period)s
"""

BRIDGE_SQL = """
WITH oct_orders AS (
    SELECT o.id AS order_id, o.gross_amount_cents
    FROM analytics.orders o
    JOIN analytics.dim_calendar d
      ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
    WHERE o.tenant_id = %(tenant_id)s
      AND d.period = %(period)s
),
ledger AS (
    SELECT
        l.id AS ledger_id,
        l.order_id,
        l.entry_type,
        l.amount_cents,
        ROW_NUMBER() OVER (
            PARTITION BY l.order_id, l.entry_type, COALESCE(l.source_batch_id, '')
            ORDER BY l.id
        ) AS occurrence
    FROM analytics.finance_ledger l
    WHERE l.tenant_id = %(tenant_id)s
      AND l.recognized_period = %(period)s
),
timing AS (
    SELECT oo.order_id, oo.gross_amount_cents
    FROM oct_orders oo
    WHERE NOT EXISTS (
        SELECT 1
        FROM ledger lg
        WHERE lg.order_id = oo.order_id
          AND lg.occurrence = 1
          AND lg.entry_type = 'revenue'
    )
),
attributed AS (
    SELECT lg.ledger_id, lg.order_id, lg.entry_type, lg.amount_cents, lg.occurrence
    FROM ledger lg
    WHERE lg.order_id IN (SELECT order_id FROM oct_orders)
      AND lg.order_id NOT IN (SELECT order_id FROM timing)
)
SELECT
    (SELECT COALESCE(-SUM(gross_amount_cents), 0)::bigint FROM timing) AS timing_cents,
    (SELECT COUNT(*)::bigint FROM timing) AS timing_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed
        WHERE occurrence > 1) AS duplicate_cents,
    (SELECT COUNT(*)::bigint FROM attributed WHERE occurrence > 1) AS duplicate_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'refund') AS refund_cents,
    (SELECT COUNT(*)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'refund') AS refund_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'fee') AS fee_cents,
    (SELECT COUNT(*)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'fee') AS fee_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'adjustment') AS rounding_cents,
    (SELECT COUNT(*)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'adjustment') AS rounding_count
"""

DRILLDOWN_SQL = """
SELECT
    {dimension_expression} AS dimension_value,
    COALESCE(SUM(o.gross_amount_cents), 0)::bigint AS gross_bookings_cents,
    COUNT(*)::bigint AS order_count
FROM analytics.orders o
JOIN analytics.dim_calendar d
  ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
{extra_joins}
WHERE o.tenant_id = %(tenant_id)s
  AND d.period = %(period)s
{filter_clauses}
GROUP BY {dimension_expression}
ORDER BY SUM(o.gross_amount_cents) DESC
LIMIT %(limit)s
"""

SAMPLE_TIMING_SQL = """
SELECT o.order_no, o.order_ts, o.gross_amount_cents
FROM analytics.orders o
JOIN analytics.dim_calendar d
  ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
WHERE o.tenant_id = %(tenant_id)s
  AND d.period = %(period)s
  AND NOT EXISTS (
      SELECT 1
      FROM analytics.finance_ledger l
      WHERE l.tenant_id = %(tenant_id)s
        AND l.order_id = o.id
        AND l.recognized_period = %(period)s
        AND l.entry_type = 'revenue'
  )
ORDER BY o.gross_amount_cents DESC
LIMIT %(limit)s
"""

SAMPLE_LEDGER_SQL = """
WITH ledger AS (
    SELECT
        fl.id AS ledger_id,
        fl.order_id,
        fl.entry_type,
        fl.amount_cents,
        fl.recognized_ts,
        fl.source_batch_id,
        ROW_NUMBER() OVER (
            PARTITION BY fl.order_id, fl.entry_type, COALESCE(fl.source_batch_id, '')
            ORDER BY fl.id
        ) AS occurrence
    FROM analytics.finance_ledger fl
    WHERE fl.tenant_id = %(tenant_id)s
      AND fl.recognized_period = %(period)s
)
SELECT o.order_no, l.entry_type, l.amount_cents, l.recognized_ts, l.source_batch_id
FROM ledger l
JOIN analytics.orders o
  ON o.tenant_id = %(tenant_id)s
 AND o.id = l.order_id
WHERE {bucket_condition}
ORDER BY ABS(l.amount_cents) DESC
LIMIT %(limit)s
"""

PRODUCT_JOIN = """
JOIN analytics.dim_product p
  ON p.tenant_id = o.tenant_id
 AND p.product_id = o.product_id
"""

CUSTOMER_JOIN = """
JOIN analytics.dim_customer c
  ON c.tenant_id = o.tenant_id
 AND c.customer_id = o.customer_id
"""

DIMENSION_EXPRESSIONS: dict[str, str] = {
    "channel": "o.channel_id",
    "region": "o.region_id",
    "period": "d.period",
    "category": "p.category_id",
    "segment": "c.segment",
}

FILTER_COLUMNS: dict[str, str] = {
    "channel_id": "o.channel_id",
    "region_id": "o.region_id",
    "status": "o.status",
    "category_id": "p.category_id",
    "segment": "c.segment",
}

FILTER_JOINS: dict[str, str] = {
    "category_id": PRODUCT_JOIN,
    "segment": CUSTOMER_JOIN,
}

SAMPLE_BUCKET_CONDITIONS: dict[str, str] = {
    "duplicate": "l.occurrence > 1",
    "refund": "l.occurrence = 1 AND l.entry_type = 'refund'",
    "fee": "l.occurrence = 1 AND l.entry_type = 'fee'",
    "rounding": "l.occurrence = 1 AND l.entry_type = 'adjustment'",
}


@dataclass(frozen=True, slots=True)
class CompiledQuery:
    query_key: str
    sql: str
    params: dict[str, Any]
    purpose: str
    estimated_rows: int | None = None
    cost_units: float | None = None


class SqlCompiler:
    def __init__(self, catalog: SemanticCatalog | None = None) -> None:
        self.catalog = catalog or get_catalog()

    def compile(self, spec: QuerySpec, ctx: ExecutionContext) -> CompiledQuery:
        if spec.period != ctx.period:
            raise CompileError(
                f"QuerySpec period {spec.period!r} does not match the execution context"
            )
        if not self.catalog.supports_period(spec.period):
            raise UnsupportedPeriod(f"period {spec.period!r} is outside the MVP scope")

        base_params: dict[str, Any] = {"tenant_id": ctx.tenant_id, "period": spec.period}
        if spec.intent == "control_totals":
            return CompiledQuery(
                query_key=spec.query_key,
                sql=CONTROL_TOTALS_SQL,
                params=base_params,
                purpose=spec.intent,
                estimated_rows=1,
            )
        if spec.intent == "difference_bridge":
            return CompiledQuery(
                query_key=spec.query_key,
                sql=BRIDGE_SQL,
                params=base_params,
                purpose=spec.intent,
                estimated_rows=1,
            )
        if spec.intent == "drilldown":
            return self._compile_drilldown(spec, base_params)
        if spec.intent == "samples":
            return self._compile_samples(spec, base_params)
        raise CompileError(f"unsupported intent {spec.intent!r}")

    def _compile_drilldown(
        self, spec: QuerySpec, base_params: dict[str, Any]
    ) -> CompiledQuery:
        dimension_id = spec.group_by[0]
        dimension_expression = DIMENSION_EXPRESSIONS.get(dimension_id)
        if dimension_expression is None:
            raise CompileError(f"unsupported group_by dimension {dimension_id!r}")

        joins: list[str] = []
        if dimension_id == "category":
            joins.append(PRODUCT_JOIN)
        elif dimension_id == "segment":
            joins.append(CUSTOMER_JOIN)

        filter_clauses: list[str] = []
        params = dict(base_params)
        for filter_id, value in spec.filters.items():
            column = FILTER_COLUMNS.get(filter_id)
            if column is None:
                raise CompileError(f"unsupported filter {filter_id!r}")
            join = FILTER_JOINS.get(filter_id)
            if join and join not in joins:
                joins.append(join)
            clause, filter_params = self._filter_clause(filter_id, column, value)
            filter_clauses.append(clause)
            params.update(filter_params)

        params["limit"] = spec.limit
        sql = DRILLDOWN_SQL.format(
            dimension_expression=dimension_expression,
            extra_joins="\n".join(joins),
            filter_clauses="\n  ".join(filter_clauses),
        )
        return CompiledQuery(
            query_key=spec.query_key,
            sql=sql,
            params=params,
            purpose=spec.intent,
            estimated_rows=spec.limit,
        )

    def _compile_samples(self, spec: QuerySpec, base_params: dict[str, Any]) -> CompiledQuery:
        bucket = spec.filters.get("bucket")
        if not isinstance(bucket, str):
            raise CompileError("samples requires a single bucket filter")
        params = dict(base_params)
        params["limit"] = spec.limit
        if bucket == "timing":
            sql = SAMPLE_TIMING_SQL
        else:
            condition = SAMPLE_BUCKET_CONDITIONS.get(bucket)
            if condition is None:
                raise CompileError(f"unsupported sample bucket {bucket!r}")
            sql = SAMPLE_LEDGER_SQL.format(bucket_condition=condition)
        return CompiledQuery(
            query_key=spec.query_key,
            sql=sql,
            params=params,
            purpose=spec.intent,
            estimated_rows=spec.limit,
        )

    @staticmethod
    def _filter_clause(
        filter_id: str, column: str, value: str | list[str]
    ) -> tuple[str, dict[str, Any]]:
        if isinstance(value, str):
            name = f"filter_{filter_id}"
            return f"AND {column} = %({name})s", {name: value}
        names = [f"filter_{filter_id}_{index}" for index in range(len(value))]
        placeholders = ", ".join(f"%({name})s" for name in names)
        return (
            f"AND {column} IN ({placeholders})",
            dict(zip(names, value, strict=True)),
        )
