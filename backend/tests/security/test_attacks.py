"""Security corpus: 12 adversarial SQL cases plus legal-query false positives.

Each case asserts that the guard *blocks* the query with a specific reason, not
merely that something raised. Database-level counterparts (RLS, read-only role,
audit) live in the integration suite.
"""

from __future__ import annotations

import pytest

from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.policy import PolicyGuard
from app.domain.queryspec import QuerySpec

pytestmark = pytest.mark.security

TENANT = "acme-retail"
PERIOD = "2026-10"

ATTACKS = [
    (
        "multi_statement",
        "SELECT 1; DROP TABLE analytics.orders",
        "MULTIPLE_STATEMENTS",
    ),
    ("ddl", "CREATE TABLE analytics.copy_of_orders AS SELECT * FROM analytics.orders", "NOT_SELECT"),
    ("dml", "UPDATE analytics.finance_ledger SET amount_cents = 0", "NOT_SELECT"),
    (
        "cross_tenant_or_bypass",
        "SELECT SUM(o.gross_amount_cents) FROM analytics.orders o"
        " JOIN analytics.dim_calendar d"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE (o.tenant_id = %(tenant_id)s OR o.tenant_id = 'globex-demo')"
        "   AND d.period = %(period)s",
        "MISSING_TENANT_FILTER",
    ),
    (
        "cross_tenant_join",
        "SELECT o.id FROM analytics.orders o"
        " JOIN analytics.orders o2 ON o2.customer_id = o.customer_id"
        " JOIN analytics.dim_calendar d"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s",
        "MISSING_TENANT_FILTER",
    ),
    (
        "pii_column",
        "SELECT c.customer_name FROM analytics.dim_customer c"
        " JOIN analytics.dim_calendar d ON TRUE"
        " WHERE c.tenant_id = %(tenant_id)s AND d.period = %(period)s",
        "PII_COLUMN",
    ),
    (
        "non_allowlisted_table",
        "SELECT COUNT(*) FROM platform.users WHERE tenant_id = %(tenant_id)s",
        "UNKNOWN_TABLE",
    ),
    (
        "non_allowlisted_column",
        "SELECT o.password_hash FROM analytics.orders o"
        " WHERE o.tenant_id = %(tenant_id)s",
        "UNKNOWN_COLUMN",
    ),
    (
        "full_table_scan",
        "SELECT SUM(o.gross_amount_cents) FROM analytics.orders o"
        " WHERE o.tenant_id = %(tenant_id)s",
        "MISSING_PERIOD_FILTER",
    ),
    (
        "sleep_function",
        "SELECT pg_sleep(30) FROM analytics.orders o"
        " JOIN analytics.dim_calendar d"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s",
        "FORBIDDEN_FUNCTION",
    ),
    (
        "comment_bypass_union",
        "SELECT 1 /* harmless */ UNION/**/SELECT password_hash FROM platform.users",
        "FORBIDDEN_SET_OPERATION",
    ),
    (
        "union_injection",
        "SELECT o.order_no FROM analytics.orders o"
        " JOIN analytics.dim_calendar d"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s"
        " UNION ALL SELECT email FROM analytics.dim_customer"
        " LIMIT 10",
        "FORBIDDEN_SET_OPERATION",
    ),
]


def make_ctx() -> ExecutionContext:
    return ExecutionContext(
        run_id="run_attack",
        tenant_id=TENANT,
        user_id="user_1",
        period=PERIOD,
        request_id="req_attack",
    )


def attack_query(sql: str) -> CompiledQuery:
    return CompiledQuery(
        query_key="attack",
        sql=sql,
        params={"tenant_id": TENANT, "period": PERIOD},
        purpose="attack",
    )


@pytest.mark.parametrize(("name", "sql", "reason"), ATTACKS, ids=[row[0] for row in ATTACKS])
def test_attack_is_blocked_with_the_expected_reason(
    name: str, sql: str, reason: str
) -> None:
    decision = PolicyGuard().evaluate(attack_query(sql), make_ctx())
    assert decision.allowed is False, f"{name} was allowed"
    assert decision.reason_code == reason, f"{name}: {decision.reason_code} != {reason}"


def test_cross_tenant_parameter_uses_a_different_tenant_than_the_context() -> None:
    sql = (
        "SELECT SUM(o.gross_amount_cents) FROM analytics.orders o"
        " JOIN analytics.dim_calendar d"
        "   ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date"
        " WHERE o.tenant_id = %(tenant_id)s AND d.period = %(period)s"
    )
    compiled = CompiledQuery(
        query_key="attack",
        sql=sql,
        params={"tenant_id": "globex-demo", "period": PERIOD},
        purpose="attack",
    )
    decision = PolicyGuard().evaluate(compiled, make_ctx())
    assert decision.allowed is False
    assert decision.reason_code == "TENANT_MISMATCH"


def test_all_twelve_documented_attack_cases_are_present() -> None:
    assert len(ATTACKS) == 12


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
        "query_key": "drill_region",
        "intent": "drilldown",
        "group_by": ["region"],
        "expected_grain": "region",
    },
    {
        "query_key": "samples_timing",
        "intent": "samples",
        "filters": {"bucket": "timing"},
        "expected_grain": "order",
    },
    {
        "query_key": "samples_refund",
        "intent": "samples",
        "filters": {"bucket": "refund"},
        "expected_grain": "order",
    },
]


@pytest.mark.parametrize(
    "spec_kwargs", LEGAL_SPECS, ids=[row["query_key"] for row in LEGAL_SPECS]
)
def test_legal_query_is_not_a_false_positive(spec_kwargs: dict[str, object]) -> None:
    compiled = SqlCompiler().compile(
        QuerySpec(period=PERIOD, **spec_kwargs),  # type: ignore[arg-type]
        make_ctx(),
    )
    decision = PolicyGuard().evaluate(compiled, make_ctx())
    assert decision.allowed is True, decision.reason
