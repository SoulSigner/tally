"""Ops metrics: permissions, tenant scope, shape and the short TTL cache."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.routes import ops
from app.main import app
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService
from app.services.ops import OpsMetricsService
from app.services.runs import RunService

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


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    ops.SERVICE.clear()


def test_ops_metrics_is_admin_only(
    client: TestClient,
    admin_headers: dict[str, str],
    analyst_headers: dict[str, str],
) -> None:
    assert client.get("/api/v1/ops/metrics").status_code == 401

    assert client.get("/api/v1/ops/metrics", headers=admin_headers).status_code == 200
    forbidden = client.get("/api/v1/ops/metrics", headers=analyst_headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"


def test_ops_metrics_returns_the_documented_shape_without_pii(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/ops/metrics", headers=admin_headers)

    assert response.status_code == 200
    payload = response.json()
    for key in (
        "generated_at",
        "queued",
        "delayed",
        "oldest_queued_age_s",
        "runs_by_status",
        "stage_latency_ms",
        "llm_calls",
        "prompt_tokens",
        "completion_tokens",
        "fallback_rate",
        "workers",
        "reaper",
        "audit_chain_ok",
    ):
        assert key in payload, key
    assert isinstance(payload["queued"], int)
    assert payload["queued"] >= 0
    assert payload["delayed"] >= 0
    assert payload["oldest_queued_age_s"] >= 0
    assert isinstance(payload["runs_by_status"], dict)
    assert {"p50", "p95", "samples"} <= set(payload["stage_latency_ms"])
    assert payload["stage_latency_ms"]["p50"] >= 0
    assert payload["stage_latency_ms"]["p95"] >= 0
    assert isinstance(payload["stage_latency_ms"]["samples"], int)
    assert 0.0 <= payload["fallback_rate"] <= 1.0
    assert isinstance(payload["workers"], list)
    assert payload["audit_chain_ok"] is True

    # The endpoint must not echo questions, emails, SQL or tokens.
    text = response.text
    assert "question" not in text
    assert "@acme.test" not in text
    assert "SELECT" not in text


def test_queue_metrics_are_scoped_to_the_tenant(admin_conn: Any) -> None:
    runs = RunService()
    acme = AuthService().login("analyst@acme.test", DEMO_PASSWORD).user
    globex = AuthService().login("analyst@globex.test", DEMO_PASSWORD).user
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED'"
    )
    acme_run = runs.create_run(
        user=acme,
        question="租户隔离 acme",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=None,
    )
    globex_run = runs.create_run(
        user=globex,
        question="租户隔离 globex",
        period="2026-10",
        locale="zh-CN",
        parent_run_id=None,
        clarification=None,
        idempotency_key=None,
    )
    try:
        service = OpsMetricsService()
        acme_snapshot = service.snapshot("acme-retail")
        globex_snapshot = service.snapshot("globex-demo")

        assert acme_snapshot["queued"] == 1
        assert globex_snapshot["queued"] == 1
        assert acme_snapshot["runs_by_status"]["QUEUED"] == 1
        assert globex_snapshot["runs_by_status"]["QUEUED"] == 1
        assert acme_snapshot["oldest_queued_age_s"] >= 0
    finally:
        admin_conn.execute(
            "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
            " WHERE id IN (%s, %s)",
            (acme_run.id, globex_run.id),
        )


def test_snapshot_cache_is_per_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    service = OpsMetricsService(ttl_seconds=60, clock=lambda: 100.0)
    monkeypatch.setattr(
        service,
        "_build",
        lambda tenant_id: calls.append(tenant_id) or {"tenant": tenant_id},
        raising=False,
    )

    assert service.snapshot("acme-retail") == {"tenant": "acme-retail"}
    assert service.snapshot("acme-retail") == {"tenant": "acme-retail"}
    assert calls == ["acme-retail"]

    service.snapshot("globex-demo")
    assert calls == ["acme-retail", "globex-demo"]


def test_snapshot_cache_expires_after_the_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]
    calls: list[str] = []
    service = OpsMetricsService(ttl_seconds=10, clock=lambda: now[0])
    monkeypatch.setattr(
        service,
        "_build",
        lambda tenant_id: calls.append(tenant_id) or {"tenant": tenant_id},
        raising=False,
    )

    service.snapshot("acme-retail")
    now[0] = 9.9
    service.snapshot("acme-retail")
    assert calls == ["acme-retail"]

    now[0] = 10.0
    service.snapshot("acme-retail")
    assert calls == ["acme-retail", "acme-retail"]
