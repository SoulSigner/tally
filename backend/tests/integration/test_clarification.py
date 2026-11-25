"""Integration: the clarification flow creates a linked child run.

The API has supported `parent_run_id`/`clarification` since P2; the UI added in
OPT-12 relies on it. This is a characterisation test for that contract: the child
keeps the parent link, starts from PLANNING and can complete while the parent
stays terminal.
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


def login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_run(
    client: TestClient, headers: dict[str, str], body: dict[str, Any]
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/analyses",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json=body,
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_clarification_creates_a_child_run_that_completes(
    client: TestClient, admin_conn: Any
) -> None:
    headers = login(client, "analyst@acme.test")
    parent = create_run(
        client, headers, {"question": "请帮我对一下账", "period": "2026-10"}
    )
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'NEEDS_CLARIFICATION',"
        " current_stage = 'plan', error_code = 'NEEDS_CLARIFICATION',"
        " error_message = '问题信息不足：请补充对账期间与差异口径。' WHERE id = %s",
        (parent["run_id"],),
    )

    child = create_run(
        client,
        headers,
        {
            "question": "请帮我对一下账\n补充说明：期间 2026-10，按财务确认收入口径。",
            "period": "2026-10",
            "parent_run_id": parent["run_id"],
            "clarification": "期间 2026-10，按财务确认收入口径。",
        },
    )

    detail = client.get(
        f"/api/v1/analyses/{child['run_id']}", headers=headers
    ).json()
    assert detail["run"]["parent_run_id"] == parent["run_id"]
    assert detail["run"]["status"] == "QUEUED"
    assert [event["event_type"] for event in detail["events"]] == ["run_queued"]

    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (child["run_id"],),
    )
    worker = AnalysisWorker(runs=RunService(), worker_id=f"worker_{uuid4().hex[:8]}")
    assert worker.run_once() is True

    finished = RunService().get_run_internal(child["run_id"])
    assert finished.status == "COMPLETED"
    assert finished.parent_run_id == parent["run_id"]
    parent_after = RunService().get_run_internal(parent["run_id"])
    assert parent_after.status == "NEEDS_CLARIFICATION"

    actions = {
        row[0]
        for row in admin_conn.execute(
            "SELECT action FROM platform.audit_events WHERE run_id = %s",
            (child["run_id"],),
        ).fetchall()
    }
    assert "analysis.create" in actions
