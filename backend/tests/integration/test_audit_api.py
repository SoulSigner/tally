"""Integration tests for the audit log API."""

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


@pytest.fixture(scope="module")
def admin_headers(client: TestClient) -> dict[str, str]:
    return login(client, "admin@acme.test")


@pytest.fixture(scope="module")
def analyst_headers(client: TestClient) -> dict[str, str]:
    return login(client, "analyst@acme.test")


@pytest.fixture(scope="module")
def globex_headers(client: TestClient) -> dict[str, str]:
    return login(client, "analyst@globex.test")


def complete_run(client: TestClient, headers: dict[str, str], admin_conn: Any) -> str:
    created = client.post(
        "/api/v1/analyses",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={"question": "审计测试对账", "period": "2026-10"},
    )
    assert created.status_code == 202
    run_id = created.json()["run_id"]
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (run_id,),
    )
    worker = AnalysisWorker(runs=RunService(), worker_id=f"worker_{uuid4().hex[:8]}")
    assert worker.run_once() is True
    return run_id


def test_admin_can_list_audit_events(
    client: TestClient, admin_headers: dict[str, str], analyst_headers: dict[str, str], admin_conn: Any
) -> None:
    run_id = complete_run(client, analyst_headers, admin_conn)
    report = client.get(f"/api/v1/analyses/{run_id}/report", headers=analyst_headers)
    assert report.status_code == 200

    response = client.get("/api/v1/audit?limit=100", headers=admin_headers)
    assert response.status_code == 200
    events = response.json()["events"]
    actions = {event["action"] for event in events}
    assert {"auth.login", "analysis.create", "analysis.complete", "report.read"} <= actions
    assert any(event["run_id"] == run_id for event in events)
    assert all("password" not in str(event["detail"]) for event in events)
    assert all(len(event["entry_hash"] or "") == 64 for event in events)
    assert all(event["prev_hash"] for event in events)


def test_audit_requires_admin_scope(
    client: TestClient, analyst_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/audit", headers=analyst_headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert client.get("/api/v1/audit").status_code == 401


def test_audit_filters_by_run_and_decision(
    client: TestClient, admin_headers: dict[str, str], analyst_headers: dict[str, str], admin_conn: Any
) -> None:
    run_id = complete_run(client, analyst_headers, admin_conn)
    by_run = client.get(f"/api/v1/audit?run_id={run_id}", headers=admin_headers)
    assert by_run.status_code == 200
    assert by_run.json()["events"]
    assert {event["run_id"] for event in by_run.json()["events"]} == {run_id}

    completed = client.get(
        f"/api/v1/audit?run_id={run_id}&action=analysis.complete", headers=admin_headers
    )
    assert completed.status_code == 200
    assert [event["action"] for event in completed.json()["events"]] == [
        "analysis.complete"
    ]


def test_audit_pagination_returns_a_cursor(
    client: TestClient, admin_headers: dict[str, str], analyst_headers: dict[str, str], admin_conn: Any
) -> None:
    complete_run(client, analyst_headers, admin_conn)
    response = client.get("/api/v1/audit?limit=2", headers=admin_headers)
    payload = response.json()
    assert len(payload["events"]) == 2
    assert payload["next_before_id"] == payload["events"][-1]["id"]
    older = client.get(
        f"/api/v1/audit?limit=2&before_id={payload['next_before_id']}", headers=admin_headers
    )
    assert older.status_code == 200
    assert all(
        event["id"] < payload["next_before_id"] for event in older.json()["events"]
    )


def test_admin_cannot_audit_another_tenants_activity(
    client: TestClient,
    admin_headers: dict[str, str],
    globex_headers: dict[str, str],
    admin_conn: Any,
) -> None:
    run_id = complete_run(client, globex_headers, admin_conn)
    response = client.get(
        f"/api/v1/audit?tenant_id=globex-demo&run_id={run_id}", headers=admin_headers
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_admin_can_audit_its_own_tenant(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/audit?tenant_id=acme-retail&limit=5", headers=admin_headers)

    assert response.status_code == 200
    assert all(event["tenant_id"] == "acme-retail" for event in response.json()["events"])
