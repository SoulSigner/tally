"""Integration: a report (or claim) that echoes PII must not be published.

The gate runs on the final Markdown before it is stored, so a leaky LLM answer
turns into `VERIFICATION_FAILED` instead of a downloadable report.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.domain.analyst import Analyst, AnalystResult
from app.domain.report import ReportOutcome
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
        question="PII 输出测试",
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


def test_report_with_pii_fails_verification(
    runs: RunService,
    analyst: AuthUser,
    admin_conn: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = create_queued_run(runs, analyst, admin_conn)

    def leaky_write(self: Any, **kwargs: Any) -> ReportOutcome:
        del self, kwargs
        return ReportOutcome(
            markdown="# 2026-10 收入对账报告\n\n请联系 analyst@acme.test 获取客户明细。"
        )

    monkeypatch.setattr("app.domain.report.ReportWriter.write", leaky_write)
    worker = AnalysisWorker(runs=runs, worker_id=f"worker_pii_{uuid4().hex[:6]}")

    assert worker.run_once() is True

    failed = runs.get_run_internal(run.id)
    assert failed.status == "VERIFICATION_FAILED"
    assert failed.error_code == "VERIFICATION_FAILED"
    assert failed.error_message is not None
    assert "PII" in failed.error_message
    assert "analyst@acme.test" not in failed.error_message

    report_count = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.reports WHERE run_id = %s", (run.id,)
    ).fetchone()[0]
    assert report_count == 0

    audit = admin_conn.execute(
        "SELECT decision, detail_json FROM platform.audit_events"
        " WHERE run_id = %s AND action = 'analysis.verification_failed'",
        (run.id,),
    ).fetchall()
    assert audit, "the PII rejection must be audited"
    assert audit[0][0] == "VERIFICATION_FAILED"
    assert "analyst@acme.test" not in str(audit[0][1])


def test_pii_in_a_claim_text_fails_verification(
    runs: RunService,
    analyst: AuthUser,
    admin_conn: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = create_queued_run(runs, analyst, admin_conn)

    real_build = Analyst.build

    def leaky_build(self: Any, **kwargs: Any) -> AnalystResult:
        result = real_build(self, **kwargs)
        claims = list(result.claims)
        claims[0] = {**claims[0], "text": f"{claims[0]['text']}（联系人 13800138000）"}
        return AnalystResult(
            bridge=result.bridge,
            claims=tuple(claims),
            control_totals=result.control_totals,
        )

    monkeypatch.setattr("app.domain.analyst.Analyst.build", leaky_build)
    worker = AnalysisWorker(runs=runs, worker_id=f"worker_pii_{uuid4().hex[:6]}")

    assert worker.run_once() is True

    failed = runs.get_run_internal(run.id)
    assert failed.status == "VERIFICATION_FAILED"
    assert failed.error_message is not None
    assert "PII" in failed.error_message
    assert "13800138000" not in failed.error_message
