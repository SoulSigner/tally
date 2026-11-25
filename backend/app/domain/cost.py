"""Heuristic query cost estimation.

The estimator is intentionally conservative and deterministic: it never runs
`EXPLAIN` in P1 (that would execute against the reader role before governance)
and it fails closed when the SQL cannot be parsed or references an unknown
table. The guard turns `None` into a rejection.
"""

from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.compiler import CompiledQuery
from app.domain.context import ExecutionContext
from app.domain.sql_safety import bind_for_parsing


@dataclass(frozen=True, slots=True)
class CostEstimate:
    cost_units: float
    base_rows: int
    table_count: int
    predicate_count: int


class CostEstimator:
    def __init__(self, catalog: SemanticCatalog | None = None) -> None:
        self.catalog = catalog or get_catalog()

    def estimate(self, compiled: CompiledQuery, ctx: ExecutionContext) -> CostEstimate | None:
        parsed_sql, _missing = bind_for_parsing(compiled.sql, compiled.params)
        try:
            statements = sqlglot.parse(parsed_sql, read="postgres")
        except sqlglot.errors.ParseError:
            return None
        if len(statements) != 1 or statements[0] is None:
            return None
        root = statements[0]
        cte_names = {cte.alias for cte in root.find_all(exp.CTE)}

        seen: set[str] = set()
        base_rows = 0
        for table in root.find_all(exp.Table):
            if table.name in cte_names:
                continue
            schema = table.db
            qualified = f"{schema}.{table.name}" if schema else table.name
            if qualified not in self.catalog.qualified_tables():
                return None
            if table.name in seen:
                continue
            seen.add(table.name)
            base_rows += self.catalog.estimated_rows(table.name)

        predicate_count = len(list(root.find_all(exp.Predicate)))
        cost_units = base_rows / 10_000 + len(seen) * 2.0 + predicate_count * 0.5
        return CostEstimate(
            cost_units=float(cost_units),
            base_rows=base_rows,
            table_count=len(seen),
            predicate_count=predicate_count,
        )
