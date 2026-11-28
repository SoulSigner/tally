"""Integration tests for the read-only executor.

The executor is where all four governance layers meet: parameterized SQL from
the compiler, the reader role, RLS via `SET LOCAL app.tenant_id`, and a
read-only transaction with a statement timeout.
"""

from __future__ import annotations

import pytest

from app.core.errors import QueryExecutionError, QueryTimeout, RowLimitExceeded
from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.executor import QueryEvidence, ReaderExecutor
from app.domain.queryspec import QuerySpec
from app.seed.targets import (
    TARGET_DUPLICATE_CENTS,
    TARGET_FEE_CENTS,
    TARGET_GROSS_BOOKINGS_CENTS,
    TARGET_RECOGNIZED_REVENUE_CENTS,
    TARGET_REFUND_CENTS,
    TARGET_ROUNDING_CENTS,
    TARGET_TIMING_CENTS,
)

pytestmark = pytest.mark.integration

PERIOD = "2026-10"


def make_ctx(tenant_id: str = "acme-retail") -> ExecutionContext:
    return ExecutionContext(
        run_id="run_executor",
        tenant_id=tenant_id,
        user_id="user_1",
        period=PERIOD,
        request_id="req_executor",
    )


def compile_spec(**overrides: object) -> CompiledQuery:
    tenant_id = str(overrides.pop("tenant_id", "acme-retail"))
    payload: dict[str, object] = {
        "query_key": "control_totals",
        "intent": "control_totals",
        "period": PERIOD,
        "expected_grain": "one_row",
    }
    payload.update(overrides)
    return SqlCompiler().compile(QuerySpec(**payload), make_ctx(tenant_id))  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def executor(settings) -> ReaderExecutor:
    return ReaderExecutor(
        reader_dsn=settings.reader_database_url.replace("postgresql+psycopg://", "postgresql://"),
        timeout_ms=settings.query_timeout_ms,
        max_rows=settings.max_rows,
    )


def test_control_totals_execute_against_the_seeded_data(
    seeded_database: None, executor: ReaderExecutor
) -> None:
    evidence = executor.execute(compile_spec(), make_ctx(), snapshot_id="snap-test-1")
    assert isinstance(evidence, QueryEvidence)
    row = evidence.result[0]
    assert row["gross_bookings_cents"] == TARGET_GROSS_BOOKINGS_CENTS
    assert row["recognized_revenue_cents"] == TARGET_RECOGNIZED_REVENUE_CENTS
    assert evidence.row_count == 1
    assert evidence.snapshot_id == "snap-test-1"
    assert evidence.latency_ms >= 0


def test_bridge_executes_and_matches_the_oracle_targets(
    seeded_database: None, executor: ReaderExecutor
) -> None:
    evidence = executor.execute(
        compile_spec(query_key="bridge", intent="difference_bridge", expected_grain="bucket"),
        make_ctx(),
        snapshot_id="snap-test-1",
    )
    row = evidence.result[0]
    assert row["timing_cents"] == TARGET_TIMING_CENTS
    assert row["duplicate_cents"] == TARGET_DUPLICATE_CENTS
    assert row["refund_cents"] == TARGET_REFUND_CENTS
    assert row["fee_cents"] == TARGET_FEE_CENTS
    assert row["rounding_cents"] == TARGET_ROUNDING_CENTS


def test_executor_is_tenant_isolated_by_rls(
    seeded_database: None, executor: ReaderExecutor
) -> None:
    acme = executor.execute(compile_spec(), make_ctx("acme-retail"), "snap-a")
    globex = executor.execute(
        compile_spec(tenant_id="globex-demo"), make_ctx("globex-demo"), "snap-g"
    )
    assert acme.result[0]["gross_bookings_cents"] == TARGET_GROSS_BOOKINGS_CENTS
    assert globex.result[0]["gross_bookings_cents"] != TARGET_GROSS_BOOKINGS_CENTS
    assert globex.result[0]["gross_bookings_cents"] > 0


def test_mismatched_tenant_parameter_returns_no_rows(
    seeded_database: None, executor: ReaderExecutor
) -> None:
    """Defense in depth: even a compiled query for another tenant sees nothing."""
    evidence = executor.execute(
        compile_spec(tenant_id="acme-retail"), make_ctx("globex-demo"), "snap-x"
    )
    assert evidence.result[0]["gross_bookings_cents"] == 0
    assert evidence.result[0]["recognized_revenue_cents"] == 0


def test_evidence_hashes_are_stable_across_runs(
    seeded_database: None, executor: ReaderExecutor
) -> None:
    first = executor.execute(compile_spec(), make_ctx(), "snap-test-1")
    second = executor.execute(compile_spec(), make_ctx(), "snap-test-1")
    assert first.sql_hash == second.sql_hash
    assert first.result_hash == second.result_hash
    assert first.result == second.result


def test_execute_many_shares_one_snapshot(
    seeded_database: None, executor: ReaderExecutor
) -> None:
    queries = [
        CompiledQuery(
            query_key=f"snapshot_{index}",
            sql="SELECT pg_current_snapshot()::text AS snapshot",
            params={},
            purpose="snapshot-test",
        )
        for index in range(2)
    ]

    evidence = executor.execute_many(queries, make_ctx(), "snap-shared")

    assert [item.snapshot_id for item in evidence] == ["snap-shared", "snap-shared"]
    assert evidence[0].result[0]["snapshot"] == evidence[1].result[0]["snapshot"]


def test_run_session_reuses_one_snapshot_across_execute_calls(
    seeded_database: None, executor: ReaderExecutor
) -> None:
    query = CompiledQuery(
        query_key="snapshot_run",
        sql="SELECT pg_current_snapshot()::text AS snapshot",
        params={},
        purpose="snapshot-test",
    )
    ctx = make_ctx()

    executor.begin(ctx, "snap-run")
    try:
        first = executor.execute(query, ctx, "snap-run")
        second = executor.execute(query, ctx, "snap-run")
    finally:
        executor.close(ctx.run_id)

    assert first.result[0]["snapshot"] == second.result[0]["snapshot"]


def test_row_limit_is_enforced(seeded_database: None, settings) -> None:
    limited = ReaderExecutor(
        reader_dsn=settings.reader_database_url.replace("postgresql+psycopg://", "postgresql://"),
        timeout_ms=settings.query_timeout_ms,
        max_rows=5,
    )
    compiled = CompiledQuery(
        query_key="too_many_rows",
        sql="SELECT o.id FROM analytics.orders o WHERE o.tenant_id = %(tenant_id)s",
        params={"tenant_id": "acme-retail"},
        purpose="row-limit-test",
    )
    with pytest.raises(RowLimitExceeded):
        limited.execute(compiled, make_ctx(), "snap-test-1")


def test_statement_timeout_is_enforced(seeded_database: None, settings) -> None:
    impatient = ReaderExecutor(
        reader_dsn=settings.reader_database_url.replace("postgresql+psycopg://", "postgresql://"),
        timeout_ms=50,
        max_rows=settings.max_rows,
    )
    compiled = CompiledQuery(
        query_key="sleepy",
        sql="SELECT pg_sleep(2)",
        params={},
        purpose="timeout-test",
    )
    with pytest.raises(QueryTimeout):
        impatient.execute(compiled, make_ctx(), "snap-test-1")


def test_read_only_transaction_rejects_writes(seeded_database: None, executor: ReaderExecutor) -> None:
    compiled = CompiledQuery(
        query_key="write_attempt",
        sql=(
            "INSERT INTO analytics.orders (tenant_id, order_no, customer_id, region_id,"
            " channel_id, product_id, order_ts, gross_amount_cents, status)"
            " VALUES (%(tenant_id)s, 'HACK', 1, 'r-east', 'ch-store', 'cat-home-01', now(), 1, 'paid')"
        ),
        params={"tenant_id": "acme-retail"},
        purpose="write-attempt",
    )
    with pytest.raises(QueryExecutionError):
        executor.execute(compiled, make_ctx(), "snap-test-1")


def test_sql_hash_matches_the_canonical_hash(seeded_database: None, executor: ReaderExecutor) -> None:
    from app.core.canonical import result_hash, sql_hash

    compiled = compile_spec()
    evidence = executor.execute(compiled, make_ctx(), "snap-test-1")
    assert evidence.sql_hash == sql_hash(compiled.sql, compiled.params)
    assert evidence.result_hash == result_hash(evidence.result)
