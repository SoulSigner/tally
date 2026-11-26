"""Integration: a resumed run keeps the QuerySpecs produced before the crash.

`last_completed_stage` only records stage names, so the graph rebuilds its state
from Postgres. The `query_plan` stage has to persist the full spec list: without
it a resume silently falls back to the three hard-coded specs and can answer a
different drilldown dimension than the LLM chose.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.domain.context import ExecutionContext
from app.domain.queryspec import QuerySpec
from app.graph.workflow import build_dependencies, execute_run
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService
from app.services.evidence import EvidenceService
from app.services.runs import RunService

pytestmark = pytest.mark.integration

PERIOD = "2026-10"


class RegionSpecAgent:
    """Stands in for the QuerySpec agent and asks for a per-region drilldown."""

    def propose(self, resolved: Any, *, question: str) -> list[QuerySpec]:
        return [
            QuerySpec(
                query_key="control_totals",
                intent="control_totals",
                period=PERIOD,
                expected_grain="one_row",
            ),
            QuerySpec(
                query_key="bridge",
                intent="difference_bridge",
                period=PERIOD,
                expected_grain="bucket",
            ),
            QuerySpec(
                query_key="drill_channel",
                intent="drilldown",
                period=PERIOD,
                group_by=["region"],
                expected_grain="region",
                limit=10,
            ),
        ]


class ExplodingCompiler:
    """Fails the compile stage like a killed worker would."""

    def compile(self, spec: Any, ctx: ExecutionContext) -> Any:
        raise RuntimeError("simulated crash before compile")


class MustNotRunAgent:
    """A resumed run must not re-plan queries; it already has them."""

    def propose(self, *args: Any, **kwargs: Any) -> list[QuerySpec]:
        raise AssertionError("query_plan ran again after the crash")


def _create_claimed_run(runs: RunService, admin_conn: Any) -> Any:
    user = AuthService().login("analyst@acme.test", DEMO_PASSWORD).user
    run = runs.create_run(
        user=user,
        question="按区域拆解 2026 年 10 月的成交额。",
        period=PERIOD,
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=None,
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (run.id,),
    )
    claimed = runs.claim_next(f"worker_resume_{uuid4().hex[:6]}")
    assert claimed is not None
    assert claimed.id == run.id
    return claimed


def test_a_resumed_run_uses_the_persisted_query_specs(
    seeded_database: None, admin_conn: Any
) -> None:
    runs = RunService()
    claimed = _create_claimed_run(runs, admin_conn)

    crashing = build_dependencies(runs)
    crashing.queryspec_agent = RegionSpecAgent()
    crashing.compiler = ExplodingCompiler()
    with pytest.raises(RuntimeError, match="simulated crash before compile"):
        execute_run(claimed, crashing)

    crashed = runs.get_run_internal(claimed.id)
    assert crashed.last_completed_stage == "query_plan"

    payload = runs.latest_stage_payload(claimed.id, "query_plan")
    assert payload is not None
    assert payload["query_specs"][-1]["group_by"] == ["region"]

    resumed = build_dependencies(runs)
    resumed.queryspec_agent = MustNotRunAgent()
    execute_run(crashed, resumed)

    finished = runs.get_run_internal(claimed.id)
    assert finished.status == "COMPLETED"

    evidence = EvidenceService().load(claimed.id)
    drill = next(item for item in evidence if item["query_key"] == "drill_channel")
    assert drill["result"]
    assert all(str(row["dimension_value"]).startswith("r-") for row in drill["result"])
