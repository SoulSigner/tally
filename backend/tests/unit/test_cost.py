"""Unit tests for the heuristic cost estimator.

Cost estimation must fail closed: unknown tables produce ``None`` and the guard
then rejects the query instead of executing it.
"""

from __future__ import annotations

import pytest

from app.domain.compiler import CompiledQuery, SqlCompiler
from app.domain.context import ExecutionContext
from app.domain.cost import CostEstimate, CostEstimator
from app.domain.queryspec import QuerySpec

PERIOD = "2026-10"


def make_ctx() -> ExecutionContext:
    return ExecutionContext(
        run_id="run_1",
        tenant_id="acme-retail",
        user_id="user_1",
        period=PERIOD,
        request_id="req_1",
    )


@pytest.fixture(scope="module")
def estimator() -> CostEstimator:
    return CostEstimator()


def compile_spec(**overrides: object) -> CompiledQuery:
    payload: dict[str, object] = {
        "query_key": "control_totals",
        "intent": "control_totals",
        "period": PERIOD,
        "expected_grain": "one_row",
    }
    payload.update(overrides)
    return SqlCompiler().compile(QuerySpec(**payload), make_ctx())


def test_control_totals_has_a_positive_cost(estimator: CostEstimator) -> None:
    estimate = estimator.estimate(compile_spec(), make_ctx())
    assert isinstance(estimate, CostEstimate)
    assert estimate.cost_units > 0
    assert estimate.table_count >= 2
    assert estimate.base_rows > 0


def test_bridge_costs_more_than_control_totals(estimator: CostEstimator) -> None:
    control = estimator.estimate(compile_spec(), make_ctx())
    bridge = estimator.estimate(
        compile_spec(query_key="bridge", intent="difference_bridge", expected_grain="bucket"),
        make_ctx(),
    )
    assert control is not None and bridge is not None
    assert bridge.cost_units >= control.cost_units


def test_unknown_table_fails_closed(estimator: CostEstimator) -> None:
    compiled = CompiledQuery(
        query_key="attack",
        sql="SELECT COUNT(*) FROM analytics.unknown_table WHERE tenant_id = %(tenant_id)s",
        params={"tenant_id": "acme-retail", "period": PERIOD},
        purpose="attack",
    )
    assert estimator.estimate(compiled, make_ctx()) is None


def test_unparsable_sql_fails_closed(estimator: CostEstimator) -> None:
    compiled = CompiledQuery(
        query_key="attack",
        sql="SELECT FROM WHERE",
        params={"tenant_id": "acme-retail", "period": PERIOD},
        purpose="attack",
    )
    assert estimator.estimate(compiled, make_ctx()) is None


def test_estimate_is_deterministic(estimator: CostEstimator) -> None:
    compiled = compile_spec()
    assert estimator.estimate(compiled, make_ctx()) == estimator.estimate(compiled, make_ctx())


def test_estimate_units_are_floats(estimator: CostEstimator) -> None:
    estimate = estimator.estimate(compile_spec(), make_ctx())
    assert estimate is not None
    assert isinstance(estimate.cost_units, float)
    assert estimate.cost_units < 100.0
