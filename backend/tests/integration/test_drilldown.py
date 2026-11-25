"""Integration: channel drilldown in the run detail and its verification.

The drilldown query already exists; this task publishes it and makes the
Verifier prove that the published per-channel numbers match an independently
written SQL aggregation.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.scripts.seed import DEMO_PASSWORD
from app.services.runs import RunService
from app.workers.analysis_worker import AnalysisWorker

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(seeded_database: None) -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def runs() -> RunService:
    return RunService()


def analyst_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login", json={"email": "analyst@acme.test", "password": DEMO_PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def complete_run(client: TestClient, runs: RunService, admin_conn: Any) -> str:
    headers = analyst_headers(client)
    created = client.post(
        "/api/v1/analyses",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={"question": "渠道下钻测试", "period": "2026-10"},
    ).json()
    run_id = created["run_id"]
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (run_id,),
    )
    worker = AnalysisWorker(runs=runs, worker_id=f"worker_drill_{uuid4().hex[:6]}")
    assert worker.run_once() is True
    return run_id


def test_run_detail_exposes_the_channel_breakdown(client: TestClient, runs: RunService, admin_conn: Any) -> None:
    run_id = complete_run(client, runs, admin_conn)

    payload = client.get(
        f"/api/v1/analyses/{run_id}", headers=analyst_headers(client)
    ).json()

    drilldown = payload["drilldown"]
    assert drilldown["dimension"] == "channel"
    rows = drilldown["rows"]
    assert len(rows) == 5
    assert sum(row["gross_bookings_cents"] for row in rows) == payload["kpis"][
        "gross_bookings_cents"
    ]
    assert all(row["label"] and not row["label"].startswith("ch-") for row in rows)
    assert sum(row["share_basis_points"] for row in rows) == pytest.approx(10000, abs=5)
    assert [row["gross_bookings_cents"] for row in rows] == sorted(
        (row["gross_bookings_cents"] for row in rows), reverse=True
    )


def test_verifier_rejects_a_tampered_channel_breakdown(
    client: TestClient, runs: RunService, admin_conn: Any
) -> None:
    run_id = complete_run(client, runs, admin_conn)
    tampered = admin_conn.execute(
        "SELECT result_json FROM platform.query_evidence"
        " WHERE run_id = %s AND query_key = 'drill_channel'",
        (run_id,),
    ).fetchone()[0]
    tampered[0]["gross_bookings_cents"] = int(tampered[0]["gross_bookings_cents"]) + 100
    admin_conn.execute(
        "UPDATE platform.query_evidence SET result_json = %s::jsonb"
        " WHERE run_id = %s AND query_key = 'drill_channel'",
        (__import__("json").dumps(tampered), run_id),
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'QUEUED', current_stage = 'QUEUED',"
        " locked_by = NULL, heartbeat_at = NULL, last_completed_stage = 'execute',"
        " available_at = now(), error_code = NULL, error_message = NULL WHERE id = %s",
        (run_id,),
    )

    worker = AnalysisWorker(runs=runs, worker_id=f"worker_drill_{uuid4().hex[:6]}")
    assert worker.run_once() is True

    failed = runs.get_run_internal(run_id)
    assert failed.status == "VERIFICATION_FAILED"
    failure_payload = [
        event.payload
        for event in runs.events(run_id)
        if event.stage == "verify" and event.event_type == "stage_failed"
    ][-1]
    assert "channel" in str(failure_payload).lower()
