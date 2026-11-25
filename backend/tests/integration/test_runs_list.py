"""Integration: `GET /analyses` lists recent runs for the caller's tenant.

The history list is the entry point for deep links: after a reload (and a new
login) an operator must be able to find and reopen a finished run.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.scripts.seed import DEMO_PASSWORD

pytestmark = pytest.mark.integration

ACME_ANALYST = "analyst@acme.test"
GLOBEX_ANALYST = "analyst@globex.test"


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


def create_run(client: TestClient, payload: dict[str, Any], question: str) -> str:
    response = client.post(
        "/api/v1/analyses",
        headers={**auth_header(payload), "Idempotency-Key": uuid4().hex},
        json={"question": question, "period": "2026-10"},
    )
    assert response.status_code == 202, response.text
    return str(response.json()["run_id"])


def list_runs(
    client: TestClient,
    payload: dict[str, Any],
    *,
    limit: int | None = None,
    before_created_at: str | None = None,
    before_id: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if limit is not None:
        params["limit"] = limit
    if before_created_at is not None:
        params["before_created_at"] = before_created_at
    if before_id is not None:
        params["before_id"] = before_id
    response = client.get("/api/v1/analyses", headers=auth_header(payload), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_list_requires_a_token(client: TestClient) -> None:
    assert client.get("/api/v1/analyses").status_code == 401


def test_list_is_scoped_to_the_caller_tenant(client: TestClient) -> None:
    acme = login(client, ACME_ANALYST)
    globex = login(client, GLOBEX_ANALYST)
    acme_run = create_run(client, acme, "acme 租户的历史")
    globex_run = create_run(client, globex, "globex 租户的历史")

    acme_ids = [run["id"] for run in list_runs(client, acme, limit=100)["runs"]]
    globex_ids = [run["id"] for run in list_runs(client, globex, limit=100)["runs"]]

    assert acme_run in acme_ids
    assert acme_run not in globex_ids
    assert globex_run in globex_ids
    assert globex_run not in acme_ids


def test_list_returns_newest_first_with_a_page_cursor(client: TestClient) -> None:
    acme = login(client, ACME_ANALYST)
    first = create_run(client, acme, "历史分页 A")
    second = create_run(client, acme, "历史分页 B")
    third = create_run(client, acme, "历史分页 C")

    # The page must follow the same (created_at, id) order as the full list,
    # even when two runs share a timestamp.
    everything = {
        run["id"]: run for run in list_runs(client, acme, limit=100)["runs"]
    }
    ordered = [run for run in everything.values() if run["id"] in {first, second, third}]
    expected_first_page = [run["id"] for run in ordered[:2]]

    page = list_runs(client, acme, limit=2)
    assert [run["id"] for run in page["runs"]] == expected_first_page
    assert page["next_before_created_at"] == page["runs"][-1]["created_at"]
    assert page["next_before_id"] == page["runs"][-1]["id"]

    older = list_runs(
        client,
        acme,
        limit=2,
        before_created_at=page["next_before_created_at"],
        before_id=page["next_before_id"],
    )
    older_ids = [run["id"] for run in older["runs"]]
    assert first in older_ids
    assert third not in older_ids
    assert not set(older_ids) & set(expected_first_page)


def test_list_summary_carries_the_fields_the_ui_needs(client: TestClient) -> None:
    acme = login(client, ACME_ANALYST)
    created = create_run(client, acme, "摘要字段检查")

    run = next(run for run in list_runs(client, acme, limit=100)["runs"] if run["id"] == created)
    assert run["status"] == "QUEUED"
    assert run["period"] == "2026-10"
    assert run["question"] == "摘要字段检查"
    assert run["created_at"]
    assert run["error_code"] is None


@pytest.mark.parametrize("limit", [0, 101])
def test_list_rejects_an_out_of_range_limit(client: TestClient, limit: int) -> None:
    acme = login(client, ACME_ANALYST)
    response = client.get(
        "/api/v1/analyses", headers=auth_header(acme), params={"limit": limit}
    )
    assert response.status_code == 422
