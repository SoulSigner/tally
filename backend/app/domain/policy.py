"""Policy Guard: application-layer SQL governance.

Every compiled query is parsed with sqlglot and validated structurally before it
can reach the executor. The guard is deliberately fail-closed: parse errors,
unknown identifiers, missing tenant/period predicates, unbounded results or an
unavailable cost estimate all produce a denial.

This is the first of two layers. The second is the PostgreSQL reader role plus
row-level security, which stops the query even if this guard is wrong.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp

from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.compiler import CompiledQuery
from app.domain.context import ExecutionContext
from app.domain.cost import CostEstimator
from app.domain.sql_safety import bind_for_parsing, literal_matches

ALLOWED_FUNCTIONS = frozenset(
    {
        "SUM",
        "COUNT",
        "COALESCE",
        "ROUND",
        "ABS",
        "ROW_NUMBER",
        "MIN",
        "MAX",
        "AVG",
        "CAST",
    }
)

DENY_FUNCTIONS = frozenset(
    {
        "PG_SLEEP",
        "PG_READ_FILE",
        "PG_READ_BINARY_FILE",
        "LO_IMPORT",
        "LO_EXPORT",
        "DBLINK",
        "SET_CONFIG",
        "CURRENT_SETTING",
        "PG_TERMINATE_BACKEND",
        "PG_CANCEL_BACKEND",
        "XP_CMDSHELL",
        "COPY",
        "PG_LS_DIR",
    }
)


@dataclass(frozen=True, slots=True)
class PolicyCheck:
    name: str
    passed: bool
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    reason_code: str | None = None
    reason: str | None = None
    checks: tuple[PolicyCheck, ...] = ()


class PolicyGuard:
    def __init__(
        self,
        catalog: SemanticCatalog | None = None,
        cost_estimator: CostEstimator | None = None,
        max_cost_units: float = 100.0,
        max_queries_per_run: int = 10,
    ) -> None:
        self.catalog = catalog or get_catalog()
        self.cost_estimator = cost_estimator or CostEstimator(self.catalog)
        self.max_cost_units = max_cost_units
        self.max_queries_per_run = max_queries_per_run

    def evaluate(
        self, compiled: CompiledQuery, ctx: ExecutionContext, queries_in_run: int = 1
    ) -> PolicyDecision:
        checks: list[PolicyCheck] = []

        def allow(name: str, detail: str | None = None) -> None:
            checks.append(PolicyCheck(name=name, passed=True, detail=detail))

        def deny(code: str, reason: str, name: str) -> PolicyDecision:
            checks.append(PolicyCheck(name=name, passed=False, detail=reason))
            return PolicyDecision(
                allowed=False, reason_code=code, reason=reason, checks=tuple(checks)
            )

        parsed_sql, _missing = bind_for_parsing(compiled.sql, compiled.params)
        try:
            statements = [node for node in sqlglot.parse(parsed_sql, read="postgres") if node]
        except sqlglot.errors.ParseError as exc:
            return deny("PARSE_ERROR", f"SQL could not be parsed: {exc}", "statement")

        if len(statements) != 1:
            return deny(
                "MULTIPLE_STATEMENTS",
                "exactly one SQL statement is allowed",
                "statement",
            )
        root = statements[0]
        allow("statement", type(root).__name__)

        if root.find(exp.Union) is not None:
            return deny(
                "FORBIDDEN_SET_OPERATION",
                "UNION/INTERSECT/EXCEPT are not allowed",
                "set_operation",
            )

        for with_node in root.find_all(exp.With):
            if with_node.args.get("recursive"):
                return deny(
                    "FORBIDDEN_CTE",
                    "recursive CTEs are not allowed",
                    "cte",
                )

        if not isinstance(root, exp.Select):
            return deny(
                "NOT_SELECT",
                f"root statement is {type(root).__name__}, not SELECT",
                "statement",
            )

        cte_outputs: dict[str, set[str]] = {}
        for cte in root.find_all(exp.CTE):
            select = cte.this
            outputs: set[str] = set()
            if isinstance(select, exp.Select):
                for projection in select.expressions:
                    if isinstance(projection, exp.Alias):
                        outputs.add(projection.alias)
                    elif isinstance(projection, exp.Column):
                        outputs.add(projection.name)
            cte_outputs[cte.alias] = outputs

        alias_to_table: dict[str, str] = {}
        for table in root.find_all(exp.Table):
            if table.name in cte_outputs:
                continue
            schema = table.db
            qualified = f"{schema}.{table.name}" if schema else table.name
            if qualified not in self.catalog.qualified_tables():
                return deny(
                    "UNKNOWN_TABLE",
                    f"table {qualified!r} is not allowlisted",
                    "tables",
                )
            alias_to_table[table.alias_or_name] = table.name
        allow("tables", ",".join(sorted(set(alias_to_table.values()))) or "none")

        for column in root.find_all(exp.Column):
            if isinstance(column.this, exp.Star):
                return deny("STAR_NOT_ALLOWED", "SELECT * is not allowed", "columns")
        for star in root.find_all(exp.Star):
            if isinstance(star.parent, exp.Count):
                continue
            return deny("STAR_NOT_ALLOWED", "SELECT * is not allowed", "columns")

        cte_alias: dict[str, set[str]] = {}
        for table in root.find_all(exp.Table):
            if table.name in cte_outputs:
                cte_alias[table.alias_or_name] = cte_outputs[table.name]
                cte_alias[table.name] = cte_outputs[table.name]

        known_columns: set[str] = set()
        for table_id in set(alias_to_table.values()):
            known_columns |= self.catalog.columns(table_id)
        for outputs in cte_outputs.values():
            known_columns |= outputs

        resolved: set[tuple[str, str]] = set()
        for column in root.find_all(exp.Column):
            qualifier = column.table
            name = column.name
            if qualifier:
                if qualifier in cte_alias:
                    if name not in cte_alias[qualifier]:
                        return deny(
                            "UNKNOWN_COLUMN",
                            f"column {qualifier}.{name} is not produced by the CTE",
                            "columns",
                        )
                elif qualifier in alias_to_table:
                    table_id = alias_to_table[qualifier]
                    if name not in self.catalog.columns(table_id):
                        return deny(
                            "UNKNOWN_COLUMN",
                            f"column {qualifier}.{name} is not allowlisted",
                            "columns",
                        )
                    resolved.add((table_id, name))
                else:
                    return deny(
                        "UNKNOWN_COLUMN",
                        f"unknown table alias {qualifier!r}",
                        "columns",
                    )
            else:
                if name not in known_columns:
                    return deny(
                        "UNKNOWN_COLUMN",
                        f"column {name!r} is not allowlisted",
                        "columns",
                    )
                for table_id in set(alias_to_table.values()):
                    if name in self.catalog.columns(table_id):
                        resolved.add((table_id, name))
        allow("columns", f"{len(resolved)} column references")

        pii_hits = resolved & self.catalog.pii_columns()
        if pii_hits:
            return deny(
                "PII_COLUMN",
                f"PII columns are not queryable: {sorted(pii_hits)}",
                "pii",
            )
        allow("pii", "no PII columns referenced")

        for function in root.find_all(exp.Func):
            if isinstance(function, (exp.Binary, exp.Unary, exp.Predicate, exp.Connector)):
                # Operators and predicates (AND, =, IN, +, NOT...) are not calls.
                continue
            name = self._function_name(function)
            if name in DENY_FUNCTIONS or name not in ALLOWED_FUNCTIONS:
                return deny(
                    "FORBIDDEN_FUNCTION",
                    f"function {name} is not allowed",
                    "functions",
                )
        allow("functions", "allowlisted functions only")

        if "tenant_id" not in compiled.params:
            return deny(
                "MISSING_TENANT_FILTER",
                "query must bind a tenant parameter",
                "tenant",
            )
        if compiled.params["tenant_id"] != ctx.tenant_id:
            return deny(
                "TENANT_MISMATCH",
                "tenant parameter does not match the execution context",
                "tenant",
            )

        tenant_aliases = {
            alias
            for alias, table_id in alias_to_table.items()
            if self.catalog.table(table_id).tenant_scoped
        }
        if not self._tenant_predicates_cover(
            root, tenant_aliases, ctx.tenant_id
        ):
            return deny(
                "MISSING_TENANT_FILTER",
                "every tenant-scoped table must be filtered by the tenant",
                "tenant",
            )
        allow("tenant", f"{len(tenant_aliases)} tenant-scoped aliases")

        fact_tables = [
            table_id for table_id in set(alias_to_table.values()) if self.catalog.table(table_id).is_fact
        ]
        if fact_tables:
            period_value = compiled.params.get("period", ctx.period)
            if not self._has_period_predicate(root, period_value):
                return deny(
                    "MISSING_PERIOD_FILTER",
                    "fact tables require an explicit period filter",
                    "period",
                )
        allow("period", "period predicate present")

        has_limit = root.args.get("limit") is not None or root.find(exp.Limit) is not None
        has_aggregate = root.find(exp.AggFunc) is not None
        if not has_limit and not has_aggregate:
            return deny(
                "MISSING_LIMIT",
                "query must have a LIMIT or an aggregate",
                "bounded",
            )
        allow("bounded", "limit or aggregate present")

        estimate = self.cost_estimator.estimate(compiled, ctx)
        if estimate is None:
            return deny(
                "COST_ESTIMATE_UNAVAILABLE",
                "cost could not be estimated; refusing to execute",
                "cost",
            )
        if estimate.cost_units > self.max_cost_units:
            return deny(
                "COST_BUDGET_EXCEEDED",
                f"estimated cost {estimate.cost_units:.2f} exceeds budget {self.max_cost_units}",
                "cost",
            )
        allow("cost", f"{estimate.cost_units:.2f} cost units")

        if queries_in_run > self.max_queries_per_run:
            return deny(
                "QUERY_BUDGET_EXCEEDED",
                f"run already used {queries_in_run - 1} queries (max {self.max_queries_per_run})",
                "query_budget",
            )
        allow("query_budget", f"{queries_in_run}/{self.max_queries_per_run}")

        return PolicyDecision(allowed=True, checks=tuple(checks))

    @staticmethod
    def _function_name(function: Any) -> str:
        if isinstance(function, exp.Anonymous):
            raw = function.this
            return str(raw).upper()
        name = type(function).__name__.upper()
        if name == "ROWNUMBER":
            return "ROW_NUMBER"
        return name

    def _tenant_predicates_cover(
        self, root: exp.Expression, tenant_aliases: set[str], tenant_id: str
    ) -> bool:
        if not tenant_aliases:
            return True
        literal_aliases: set[str] = set()
        edges: dict[str, set[str]] = {alias: set() for alias in tenant_aliases}
        for equality in root.find_all(exp.EQ):
            if self._is_under_or(equality):
                # A tenant predicate that is OR-ed with another tenant is not a filter.
                continue
            left, right = equality.this, equality.expression
            if isinstance(left, exp.Column) and isinstance(right, exp.Column):
                if left.name == "tenant_id" and right.name == "tenant_id":
                    left_alias, right_alias = left.table, right.table
                    if left_alias in edges and right_alias in edges:
                        edges[left_alias].add(right_alias)
                        edges[right_alias].add(left_alias)
                continue
            for column, other in ((left, right), (right, left)):
                if (
                    isinstance(column, exp.Column)
                    and column.name == "tenant_id"
                    and literal_matches(other, tenant_id)
                ):
                    literal_aliases.add(column.table)

        reachable = set(literal_aliases) & tenant_aliases
        queue = list(reachable)
        while queue:
            alias = queue.pop()
            for neighbour in edges.get(alias, set()):
                if neighbour not in reachable:
                    reachable.add(neighbour)
                    queue.append(neighbour)
        return tenant_aliases <= reachable

    @staticmethod
    def _is_under_or(node: exp.Expression) -> bool:
        parent = node.parent
        while parent is not None:
            if isinstance(parent, exp.Or):
                return True
            parent = parent.parent
        return False

    def _has_period_predicate(self, root: exp.Expression, period_value: Any) -> bool:
        period_columns = self.catalog.period_columns()
        for equality in root.find_all(exp.EQ):
            for column, other in (
                (equality.this, equality.expression),
                (equality.expression, equality.this),
            ):
                if (
                    isinstance(column, exp.Column)
                    and column.name in period_columns
                    and literal_matches(other, period_value)
                ):
                    return True
        return False
