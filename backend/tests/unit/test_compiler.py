"""Unit tests for the deterministic SQL compiler.

The compiler is the only place where SQL text is produced. Its contract:
identifiers come from the catalogue, every value is a bound parameter, and the
tenant always comes from the trusted execution context.
"""

from __future__ import annotations

import pytest

from app.core.errors import CompileError, UnsupportedPeriod
from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.queryspec import QuerySpec


def make_ctx(**overrides: object) -> ExecutionContext:
    payload: dict[str, object] = {
        "run_id": "run_1",
        "tenant_id": "acme-retail",
        "user_id": "user_1",
        "period": "2026-10",
        "request_id": "req_1",
    }
    payload.update(overrides)
    return ExecutionContext(**payload)


def make_spec(**overrides: object) -> QuerySpec:
    payload: dict[str, object] = {
        "query_key": "control_totals",
        "intent": "control_totals",
        "period": "2026-10",
        "expected_grain": "one_row",
    }
    payload.update(overrides)
    return QuerySpec(**payload)


def normalized(sql: str) -> str:
    return " ".join(sql.split())


@pytest.fixture(scope="module")
def compiler() -> SqlCompiler:
    return SqlCompiler()


def test_control_totals_compiles_to_a_single_parameterized_select(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(make_spec(), make_ctx())
    sql = normalized(compiled.sql)
    assert isinstance(compiled, CompiledQuery)
    assert compiled.purpose == "control_totals"
    assert "gross_bookings_cents" in sql
    assert "recognized_revenue_cents" in sql
    assert "analytics.orders" in sql
    assert "analytics.dim_calendar" in sql
    assert "analytics.finance_ledger" in sql
    assert compiled.params["tenant_id"] == "acme-retail"
    assert compiled.params["period"] == "2026-10"
    assert "acme-retail" not in compiled.sql


def test_bridge_compiles_all_five_buckets(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(query_key="bridge", intent="difference_bridge", expected_grain="bucket"),
        make_ctx(),
    )
    sql = normalized(compiled.sql)
    for column in (
        "timing_cents",
        "duplicate_cents",
        "refund_cents",
        "fee_cents",
        "rounding_cents",
    ):
        assert column in sql
    assert "ROW_NUMBER" in sql.upper()
    assert "occurrence" in sql
    assert compiled.params["tenant_id"] == "acme-retail"


def test_drilldown_groups_by_catalogue_dimension(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key="drill_channel",
            intent="drilldown",
            group_by=["channel"],
            limit=20,
            expected_grain="channel",
        ),
        make_ctx(),
    )
    sql = normalized(compiled.sql)
    assert "GROUP BY o.channel_id" in sql
    assert compiled.params["limit"] == 20


def test_drilldown_category_joins_the_product_dimension(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key="drill_category",
            intent="drilldown",
            group_by=["category"],
            expected_grain="category",
        ),
        make_ctx(),
    )
    sql = normalized(compiled.sql)
    assert "analytics.dim_product p" in sql
    assert "p.tenant_id = o.tenant_id" in sql
    assert "GROUP BY p.category_id" in sql


def test_drilldown_segment_joins_the_customer_dimension(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key="drill_segment",
            intent="drilldown",
            group_by=["segment"],
            expected_grain="segment",
        ),
        make_ctx(),
    )
    sql = normalized(compiled.sql)
    assert "analytics.dim_customer c" in sql
    assert "c.tenant_id = o.tenant_id" in sql


def test_drilldown_filters_become_bound_parameters(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key="drill_channel_filtered",
            intent="drilldown",
            group_by=["channel"],
            filters={"channel_id": ["ch-tmall", "ch-jd"]},
            expected_grain="channel",
        ),
        make_ctx(),
    )
    sql = normalized(compiled.sql)
    assert "IN (%(filter_channel_id_0)s, %(filter_channel_id_1)s)" in sql
    assert compiled.params["filter_channel_id_0"] == "ch-tmall"
    assert compiled.params["filter_channel_id_1"] == "ch-jd"
    assert "ch-tmall" not in compiled.sql


def test_drilldown_single_filter_value_uses_equality(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key="drill_region_filtered",
            intent="drilldown",
            group_by=["region"],
            filters={"region_id": "r-east"},
            expected_grain="region",
        ),
        make_ctx(),
    )
    assert "o.region_id = %(filter_region_id)s" in normalized(compiled.sql)


def test_samples_for_timing_uses_a_not_exists_anti_join(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key="samples_timing",
            intent="samples",
            filters={"bucket": "timing"},
            expected_grain="order",
            limit=10,
        ),
        make_ctx(),
    )
    sql = normalized(compiled.sql)
    assert "NOT EXISTS" in sql.upper()
    assert "LIMIT %(limit)s" in sql
    assert compiled.params["limit"] == 10


@pytest.mark.parametrize(
    ("bucket", "fragment"),
    [
        ("duplicate", "occurrence > 1"),
        ("refund", "entry_type = 'refund'"),
        ("fee", "entry_type = 'fee'"),
        ("rounding", "entry_type = 'adjustment'"),
    ],
)
def test_samples_for_ledger_buckets_filter_the_entry_type(
    compiler: SqlCompiler, bucket: str, fragment: str
) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key=f"samples_{bucket}",
            intent="samples",
            filters={"bucket": bucket},
            expected_grain="order",
        ),
        make_ctx(),
    )
    assert fragment in normalized(compiled.sql)


def test_spec_period_must_match_the_execution_context(compiler: SqlCompiler) -> None:
    with pytest.raises(CompileError):
        compiler.compile(make_spec(period="2026-09"), make_ctx())


def test_unsupported_period_is_rejected(compiler: SqlCompiler) -> None:
    with pytest.raises(UnsupportedPeriod):
        compiler.compile(make_spec(period="2026-11"), make_ctx(period="2026-11"))


def test_compilation_is_deterministic(compiler: SqlCompiler) -> None:
    first = compiler.compile(make_spec(), make_ctx())
    second = compiler.compile(make_spec(), make_ctx())
    assert first == second


@pytest.mark.parametrize(
    "spec_kwargs",
    [
        {"query_key": "control_totals", "intent": "control_totals"},
        {"query_key": "bridge", "intent": "difference_bridge"},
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
    ],
)
def test_compiled_sql_never_contains_the_tenant_literal(
    compiler: SqlCompiler, spec_kwargs: dict[str, object]
) -> None:
    compiled = compiler.compile(make_spec(**spec_kwargs), make_ctx())
    assert "acme-retail" not in compiled.sql
    assert compiled.params["tenant_id"] == "acme-retail"


def test_compiled_sql_has_no_interpolated_values_for_filter_lists(compiler: SqlCompiler) -> None:
    compiled = compiler.compile(
        make_spec(
            query_key="drill_channel_filtered",
            intent="drilldown",
            group_by=["channel"],
            filters={"channel_id": ["ch-tmall", "ch-jd", "ch-douyin"]},
            expected_grain="channel",
        ),
        make_ctx(),
    )
    for value in ("ch-tmall", "ch-jd", "ch-douyin"):
        assert value not in compiled.sql
