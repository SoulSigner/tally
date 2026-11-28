"""Integration: a report with unverified numbers must not fail the whole run.

The LLM draft is rejected by the numeric whitelist, retried once with feedback,
then replaced by the deterministic report built from verified claims. The run
completes, the published numbers stay traceable, and the fallback is recorded.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.db.session import worker_scope
from app.domain.report import ReportWriter
from app.graph.workflow import build_dependencies
from app.llm.mock import MockLLMProvider
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService, AuthUser
from app.services.evidence import ReportService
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
        question="报告回退测试",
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


def test_a_report_with_unverified_numbers_falls_back_instead_of_failing(
    runs: RunService, analyst: AuthUser, admin_conn: Any
) -> None:
    run = create_queued_run(runs, analyst, admin_conn)
    deps = build_dependencies(runs)
    deps.report_writer = ReportWriter(
        MockLLMProvider(responses={"report": "总差额 -¥372,000.00，另有 ¥999,999.99。"})
    )
    worker = AnalysisWorker(
        runs=runs, deps=deps, worker_id=f"worker_report_{uuid4().hex[:6]}"
    )

    assert worker.run_once() is True

    finished = runs.get_run_internal(run.id)
    assert finished.status == "COMPLETED"

    with worker_scope():
        report = ReportService().load(run.id)
    assert report is not None
    assert "999,999.99" not in report["markdown"]
    assert "¥8,792,000.00" in report["markdown"]

    writer = report["structured"]["report_writer"]
    assert writer["used_fallback"] is True
    assert writer["attempts"] == 2
    assert "¥999,999.99" in writer["rejected_numbers"]

    completed = [
        event
        for event in runs.events(run.id)
        if event.stage == "report" and event.event_type == "stage_completed"
    ][-1]
    assert completed.payload["used_fallback"] is True
    assert completed.payload["attempts"] == 2
    assert completed.payload["rejected_numbers"] == 1
