"""Integration: the plan stage produces the plan and the QuerySpecs together.

OPT-25 merges the Planner and QuerySpec Agent into one LLM call: the `plan`
stage must persist the specs it produced, and `query_plan` becomes a
deterministic validation step that reuses them.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.domain.plan_spec_agent import PlanSpecAgent
from app.domain.report import ReportWriter
from app.graph.workflow import build_dependencies
from app.llm.mock import MockLLMProvider
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService, AuthUser
from app.services.runs import RunRecord, RunService
from app.workers.analysis_worker import AnalysisWorker

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


@pytest.fixture(scope="module")
def analyst(seeded_database: None) -> AuthUser:
    return AuthService().login("analyst@acme.test", DEMO_PASSWORD).user


def create_queued_run(runs: RunService, analyst: AuthUser, admin_conn: Any) -> RunRecord:
    run = runs.create_run(
        user=analyst,
        question="2026 年 10 月财务确认收入比订单系统少 372,000，差异在哪里？",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=uuid4().hex,
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (run.id,),
    )
    return run


def test_the_plan_stage_records_the_query_specs_it_produced(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_queued_run(runs, analyst, admin_conn)
    worker = AnalysisWorker(runs=runs, worker_id=f"worker_plan_{uuid4().hex[:6]}")

    assert worker.run_once() is True

    plan_payload = runs.latest_stage_payload(run.id, "plan")
    assert plan_payload is not None
    specs = plan_payload["query_specs"]
    assert [spec["query_key"] for spec in specs][:2] == ["control_totals", "bridge"]

    query_plan_payload = runs.latest_stage_payload(run.id, "query_plan")
    assert query_plan_payload is not None
    assert query_plan_payload["query_specs"] == specs


def test_a_plan_fallback_persists_the_provider_error_kind(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    from app.core.errors import LLMUnavailable

    class FailingProvider:
        def generate_json(self, **kwargs: Any) -> Any:
            raise LLMUnavailable(
                "rate limited",
                details={"kind": "rate_limit", "status": 429, "attempts": 2},
            )

    run = create_queued_run(runs, analyst, admin_conn)
    deps = build_dependencies(runs)
    deps.plan_spec_agent = PlanSpecAgent(FailingProvider(), deps.catalog)  # type: ignore[arg-type]
    worker = AnalysisWorker(
        runs=runs, deps=deps, worker_id=f"worker_plan_{uuid4().hex[:6]}"
    )

    assert worker.run_once() is True

    payload = runs.latest_stage_payload(run.id, "plan")
    assert payload is not None
    assert payload["used_fallback"] is True
    assert payload["llm_error_kind"] == "rate_limit"
    assert payload["llm_status"] == 429
    assert payload["llm_attempts"] == 2


def test_a_run_makes_one_plan_spec_call_and_one_report_call(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    create_queued_run(runs, analyst, admin_conn)
    provider = MockLLMProvider()
    deps = build_dependencies(runs)
    deps.plan_spec_agent = PlanSpecAgent(provider, deps.catalog)
    deps.report_writer = ReportWriter(provider)
    worker = AnalysisWorker(
        runs=runs, deps=deps, worker_id=f"worker_calls_{uuid4().hex[:6]}"
    )

    assert worker.run_once() is True

    assert [call["purpose"] for call in provider.calls] == ["plan_spec", "report"]
