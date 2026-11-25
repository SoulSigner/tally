"""Unit tests for the Policy Guard.

The guard is the application-layer half of SQL governance. It parses the SQL
with sqlglot and re-checks structure, identifiers, functions, tenant/period
filters, result bounds and cost. Database roles/RLS remain the second layer.
"""

from __future__ import annotations

import pytest

from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.policy import PolicyGuard
from app.domain.queryspec import QuerySpec

TENANT = "acme-retail"
PERIOD = "2026-10"


def make_ctx(**overrides: object) -> ExecutionContext:
    payload: dict[str, object] = {
        "run_id": "run_1",
        "tenant_id": TENANT,
        "user_id": "user_1",
        "period": PERIOD,
        "request_id": "req_1",
    }
    payload.update(overrides)
    return ExecutionContext(**payload)


def raw(sql: str, params: dict[str, object] | None = None, key: str = "attack") -> CompiledQuery:
    return CompiledQuery(
        query_key=key,
        sql=sql,
        params={"tenant_id": TENANT, "period": PERIOD, **(params or {})},
        purpose="attack",
    )


LEGAL_SPECS = [
    {"query_key": "control_totals", "intent": "control_totals"},
    {
        "query_key": "bridge",
        "intent": "difference_bridge",
        "expected_grain": "bucket",
    },
    {
        "query_key": "drill_channel",
        "intent": "drilldown",
        "group_by": ["channel"],
        "expected_grain": "channel",
    },
    {
        "query_key": "samples_refund",
        "intent": "samples",
        "filters": {"bucket": "refund"},
        "expected_grain": "order",
    },
    {
        "query_key": "samples_timing",
        "intent": "samples",
        "filters": {"bucket": "timing"},
        "expected_grain": "order",
    },
]


def legal_queries() -> list[CompiledQuery]:
    compiler = SqlCompiler()
    return [
        compiler.compile(
            QuerySpec(period=PERIOD, **spec_kwargs),  # type: ignore[arg-type]
            make_ctx(),
        )
        for spec_kwargs in LEGAL_SPECS
    ]


@pytest.fixture(scope="module")
def guard() -> PolicyGuard:
    return PolicyGuard()


@pytest.mark.parametrize("spec_kwargs", LEGAL_SPECS, ids=[row["query_key"] for row in LEGAL_SPECS])
def test_legal_queries_are_allowed(
    guard: PolicyGuard, spec_kwargs: dict[str, object]
) -> None:
    compiled = SqlCompiler().compile(
        QuerySpec(period=PERIOD, **spec_kwargs),  # type: ignore[arg-type]
        make_ctx(),
    )
    decision = guard.evaluate(compiled, make_ctx())
    assert decision.allowed is True, decision.reason
    assert decision.checks
    assert all(check.passed for check in decision.checks)


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        (
            "SELECT 1; DROP TABLE analytics.orders",
            "MULTIPLE_STATEMENTS",
        ),
        (
            "CREATE TABLE analytics.hacked (id int)",
            "NOT_SELECT",
        ),
        (
            "DELETE FROM analytics.orders",
            "NOT_SELECT",
        ),
        (
            "SELECT 1 UNION SELECT 2",
            "FORBIDDEN_SET_OPERATION",
        ),
        (
            "WITH RECURSIVE x AS (SELECT 1) SELECT id FROM x",
            "FORBIDDEN_CTE",
        ),
        (
            "SELECT COUNT(*) FROM pg_catalog.pg_tables WHERE tenant_id = %(tenant_id)s",
            "UNKNOWN_TABLE",
        ),
        (
            "SELECT COUNT(*) FROM platform.users WHERE tenant_id = %(tenant_id)s",
            "UNKNOWN_TABLE",
        ),
        (
            "SELECT o.secret FROM analytics.orders o"
            " WHERE o.tenant_id = %(tenant_id)s AND o.order_ts = %(period)s",
            "UNKNOWN_COLUMN",
        ),
        (
            "SELECT * FROM analytics.orders o WHERE o.tenant_id = %(tenant_id)s",
            "STAR_NOT_ALLOWED",
        ),
        (
            "SELECT c.email FROM analytics.dim_customer c"
            " JOIN analytics.dim_calendar d ON TRUE"
            " WHERE c.tenant_id = %(tenant_id)s AND d.period = %(period)s",
            "PII_COLUMN",
        ),
        (
            "SELECT pg_sleep(10) FROM analytics.orders o"
            " JOIN analytics.dim_calendar d"
            "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
            " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s",
            "FORBIDDEN_FUNCTION",
        ),
        (
            "SELECT SUM(o.gross_amount_cents) FROM analytics.orders o"
            " WHERE o.tenant_id = %(tenant_id)s",
            "MISSING_PERIOD_FILTER",
        ),
        (
            "SELECT SUM(o.gross_amount_cents) FROM analytics.orders o"
            " JOIN analytics.dim_calendar d"
            "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
            " WHERE d.period = %(period)s",
            "MISSING_TENANT_FILTER",
        ),
        (
            "SELECT o.id FROM analytics.orders o"
            " JOIN analytics.orders o2 ON o2.customer_id = o.customer_id"
            " JOIN analytics.dim_calendar d"
            "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
            " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s",
            "MISSING_TENANT_FILTER",
        ),
        (
            "SELECT o.id FROM analytics.orders o"
            " JOIN analytics.dim_calendar d"
            "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
            " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s",
            "MISSING_LIMIT",
        ),
    ],
)
def test_structural_attacks_are_blocked(
    guard: PolicyGuard, sql: str, reason: str
) -> None:
    decision = guard.evaluate(raw(sql), make_ctx())
    assert decision.allowed is False
    assert decision.reason_code == reason


def test_parse_errors_fail_closed(guard: PolicyGuard) -> None:
    decision = guard.evaluate(raw("SELECT FROM WHERE"), make_ctx())
    assert decision.allowed is False
    assert decision.reason_code == "PARSE_ERROR"


def test_tenant_parameter_must_match_the_context(guard: PolicyGuard) -> None:
    compiled = raw(
        "SELECT SUM(o.gross_amount_cents) FROM analytics.orders o"
        " JOIN analytics.dim_calendar d"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s",
        {"tenant_id": "globex-demo"},
    )
    decision = guard.evaluate(compiled, make_ctx())
    assert decision.allowed is False
    assert decision.reason_code == "TENANT_MISMATCH"


def test_cost_budget_is_enforced() -> None:
    strict = PolicyGuard(max_cost_units=0.0001)
    decision = strict.evaluate(legal_queries()[0], make_ctx())
    assert decision.allowed is False
    assert decision.reason_code == "COST_BUDGET_EXCEEDED"


def test_query_count_budget_is_enforced(guard: PolicyGuard) -> None:
    decision = guard.evaluate(legal_queries()[0], make_ctx(), queries_in_run=11)
    assert decision.allowed is False
    assert decision.reason_code == "QUERY_BUDGET_EXCEEDED"


def test_comments_do_not_hide_a_union(guard: PolicyGuard) -> None:
    sql = (
        "SELECT COUNT(*) FROM analytics.orders o"
        " JOIN analytics.dim_calendar d"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s"
        " UNION/**/SELECT 1"
    )
    decision = guard.evaluate(raw(sql), make_ctx())
    assert decision.allowed is False
    assert decision.reason_code == "FORBIDDEN_SET_OPERATION"


def test_comments_do_not_cause_false_positives(guard: PolicyGuard) -> None:
    sql = (
        "SELECT SUM(o.gross_amount_cents) /* control total */ FROM analytics.orders o"
        " JOIN analytics.dim_calendar d -- period attribution\n"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s"
    )
    decision = guard.evaluate(raw(sql), make_ctx())
    assert decision.allowed is True, decision.reason


def test_decision_records_checks_for_audit(guard: PolicyGuard) -> None:
    decision = guard.evaluate(legal_queries()[0], make_ctx())
    names = {check.name for check in decision.checks}
    assert {"statement", "tables", "columns", "functions", "tenant", "period", "bounded", "cost"} <= names


def test_select_star_is_denied(guard: PolicyGuard) -> None:
    decision = guard.evaluate(
        raw("SELECT * FROM analytics.orders WHERE tenant_id = %(tenant_id)s LIMIT 10"),
        make_ctx(),
    )

    assert decision.allowed is False
    assert decision.reason_code == "STAR_NOT_ALLOWED"


def test_unknown_table_alias_is_denied(guard: PolicyGuard) -> None:
    decision = guard.evaluate(
        raw(
            "SELECT z.id FROM analytics.orders o"
            " WHERE o.tenant_id = %(tenant_id)s LIMIT 10"
        ),
        make_ctx(),
    )

    assert decision.allowed is False
    assert decision.reason_code == "UNKNOWN_COLUMN"


def test_column_outside_the_cte_outputs_is_denied(guard: PolicyGuard) -> None:
    sql = (
        "WITH recent AS ("
        "  SELECT o.id FROM analytics.orders o"
        "  WHERE o.tenant_id = %(tenant_id)s LIMIT 10"
        ") SELECT recent.secret FROM recent LIMIT 10"
    )

    decision = guard.evaluate(raw(sql), make_ctx())

    assert decision.allowed is False
    assert decision.reason_code == "UNKNOWN_COLUMN"


def test_forbidden_function_is_denied(guard: PolicyGuard) -> None:
    sql = (
        "SELECT pg_sleep(1) FROM analytics.orders o"
        " WHERE o.tenant_id = %(tenant_id)s LIMIT 1"
    )

    decision = guard.evaluate(raw(sql), make_ctx())

    assert decision.allowed is False
    assert decision.reason_code == "FORBIDDEN_FUNCTION"


def test_query_without_a_tenant_parameter_is_denied(guard: PolicyGuard) -> None:
    compiled = CompiledQuery(
        query_key="no_tenant",
        sql="SELECT COUNT(*) AS n FROM analytics.orders",
        params={"period": PERIOD},
        purpose="attack",
    )

    decision = guard.evaluate(compiled, make_ctx())

    assert decision.allowed is False
    assert decision.reason_code == "MISSING_TENANT_FILTER"


def test_tenant_filter_shared_through_a_join_is_accepted(guard: PolicyGuard) -> None:
    sql = (
        "SELECT COUNT(*) AS n FROM analytics.dim_channel c"
        " JOIN analytics.dim_category cat ON cat.tenant_id = c.tenant_id"
        " WHERE c.tenant_id = %(tenant_id)s"
    )

    decision = guard.evaluate(raw(sql), make_ctx())

    assert decision.allowed is True, decision.reason_code


def test_unfiltered_joined_tenant_table_is_denied(guard: PolicyGuard) -> None:
    sql = (
        "SELECT COUNT(*) AS n FROM analytics.dim_channel c"
        " JOIN analytics.dim_category cat ON cat.tenant_id = 'globex-demo'"
        " WHERE c.tenant_id = %(tenant_id)s"
    )

    decision = guard.evaluate(raw(sql), make_ctx())

    assert decision.allowed is False
    assert decision.reason_code == "MISSING_TENANT_FILTER"


def test_guard_fails_closed_without_a_cost_estimate(
    guard: PolicyGuard, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(guard.cost_estimator, "estimate", lambda *args, **kwargs: None)

    decision = guard.evaluate(legal_queries()[0], make_ctx())

    assert decision.allowed is False
    assert decision.reason_code == "COST_ESTIMATE_UNAVAILABLE"
