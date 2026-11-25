"""Integration: read-only demo runs for the three failure branches.

The UI needs BLOCKED / VERIFICATION_FAILED / NEEDS_CLARIFICATION examples that
can be opened without executing any SQL. They are seeded straight into Postgres
as terminal runs, flagged `is_demo`, and must stay tenant-scoped.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.scripts.seed import DEMO_PASSWORD

pytestmark = pytest.mark.integration

DEMO_RUN_IDS = {
    "run_demo_blocked",
    "run_demo_verification_failed",
    "run_demo_clarification",
}


@pytest.fixture(scope="module")
def client(seeded_database: None) -> TestClient:
    from app.main import app

    return TestClient(app)


def login(client: TestClient, email: str) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_header(payload: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {payload['access_token']}"}


def demo_rows(admin_conn: Any) -> list[tuple]:
    return admin_conn.execute(
        "SELECT id, status, error_code, is_demo, locked_by, current_stage"
        " FROM platform.analysis_runs WHERE is_demo ORDER BY id"
    ).fetchall()


def test_seeding_is_idempotent_and_creates_terminal_runs(admin_conn: Any) -> None:
    from app.scripts.seed_demo_failures import seed_demo_failures

    seed_demo_failures()
    seed_demo_failures()

    rows = demo_rows(admin_conn)
    assert {row[0] for row in rows} == DEMO_RUN_IDS
    assert all(row[3] is True for row in rows)
    assert all(row[4] is None for row in rows)
    assert {row[1] for row in rows} == {"BLOCKED", "VERIFICATION_FAILED", "NEEDS_CLARIFICATION"}
    statuses_by_id = {row[0]: row[1] for row in rows}
    assert statuses_by_id["run_demo_blocked"] == "BLOCKED"
    assert statuses_by_id["run_demo_verification_failed"] == "VERIFICATION_FAILED"
    assert statuses_by_id["run_demo_clarification"] == "NEEDS_CLARIFICATION"

    from app.services.audit import AuditService

    chain = AuditService().verify_chain()
    assert chain.ok is True, chain.reason


def test_demo_runs_never_ran_a_query(admin_conn: Any) -> None:
    from app.scripts.seed_demo_failures import seed_demo_failures

    seed_demo_failures()
    for table in ("query_evidence", "claims", "reports"):
        count = admin_conn.execute(
            f"SELECT COUNT(*) FROM platform.{table} WHERE run_id = ANY(%s)",
            (list(DEMO_RUN_IDS),),
        ).fetchone()[0]
        assert count == 0, f"{table} must stay empty for demo failure runs"

    events = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.run_events WHERE run_id = ANY(%s)",
        (list(DEMO_RUN_IDS),),
    ).fetchone()[0]
    assert events > 0


def test_api_exposes_the_demo_flag_and_the_failure_branch(client: TestClient) -> None:
    from app.scripts.seed_demo_failures import seed_demo_failures

    seed_demo_failures()
    acme = login(client, "analyst@acme.test")

    listed = client.get("/api/v1/analyses", headers=auth_header(acme), params={"limit": 100})
    assert listed.status_code == 200
    demo_items = {run["id"]: run for run in listed.json()["runs"] if run["is_demo"]}
    assert set(demo_items) == DEMO_RUN_IDS
    assert demo_items["run_demo_blocked"]["status"] == "BLOCKED"

    detail = client.get("/api/v1/analyses/run_demo_blocked", headers=auth_header(acme))
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["run"]["is_demo"] is True
    assert payload["run"]["error_code"]
    assert any(
        event["event_type"] == "stage_failed" and event["stage"] == "govern"
        for event in payload["events"]
    )


def test_demo_runs_stay_inside_their_tenant(
    client: TestClient, admin_conn: Any
) -> None:
    from app.scripts.seed_demo_failures import seed_demo_failures

    seed_demo_failures()
    globex = login(client, "analyst@globex.test")

    listed = client.get("/api/v1/analyses", headers=auth_header(globex), params={"limit": 100})
    assert listed.status_code == 200
    assert not [run for run in listed.json()["runs"] if run["is_demo"]]

    response = client.get("/api/v1/analyses/run_demo_blocked", headers=auth_header(globex))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "TENANT_MISMATCH"


def test_the_cli_seeds_and_prints_the_ids(capsys: pytest.CaptureFixture[str]) -> None:
    from app.scripts.seed_demo_failures import main

    assert main([]) == 0

    output = capsys.readouterr().out
    assert "run_demo_blocked" in output
    assert "run_demo_verification_failed" in output


def test_demo_runs_are_never_in_the_worker_queue(admin_conn: Any) -> None:
    from app.scripts.seed_demo_failures import seed_demo_failures
    from app.services.runs import RunService

    seed_demo_failures()
    assert (
        admin_conn.execute(
            "SELECT COUNT(*) FROM platform.analysis_runs"
            " WHERE is_demo AND (status = 'QUEUED' OR locked_by IS NOT NULL)"
        ).fetchone()[0]
        == 0
    )
    # The worker can only claim QUEUED runs, so a demo run is unreachable for it.
    claimed = RunService().claim_next("worker_demo_check")
    assert claimed is None or claimed.id not in DEMO_RUN_IDS
