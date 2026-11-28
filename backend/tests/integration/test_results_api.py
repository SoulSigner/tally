"""Integration tests for the result/report/evidence API and the catalogue."""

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
def analyst_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": DEMO_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def globex_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@globex.test", "password": DEMO_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def complete_run(client: TestClient, headers: dict[str, str], admin_conn: Any) -> str:
    created = client.post(
        "/api/v1/analyses",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={
            "question": "2026 年 10 月财务确认收入比订单系统少 372,000，差异在哪里？",
            "period": "2026-10",
        },
    )
    assert created.status_code == 202, created.text
    run_id = created.json()["run_id"]
    admin_conn.execute(
        "UPDATE platform.analysis_runs SET status = 'FAILED', error_code = 'TEST_CLEANUP'"
        " WHERE status = 'QUEUED' AND id <> %s",
        (run_id,),
    )
    worker = AnalysisWorker(runs=RunService(), worker_id=f"worker_{uuid4().hex[:8]}")
    assert worker.run_once() is True
    return run_id


def test_run_detail_exposes_verified_results(
    client: TestClient, analyst_headers: dict[str, str], admin_conn: Any
) -> None:
    run_id = complete_run(client, analyst_headers, admin_conn)
    response = client.get(f"/api/v1/analyses/{run_id}", headers=analyst_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["run"]["status"] == "COMPLETED"
    assert payload["kpis"]["gross_bookings_cents"] == 879_200_000
    assert payload["kpis"]["recognized_revenue_cents"] == 842_000_000
    assert payload["kpis"]["difference_cents"] == -37_200_000
    assert len(payload["bridge"]) == 5
    assert payload["bridge"][0]["bucket"] == "timing"
    assert payload["verification"]["status"] == "PASSED"
    assert payload["verification"]["residual_cents"] == 0
    assert len(payload["claims"]) == 7
    assert all(claim["verified"] for claim in payload["claims"])
    assert payload["report_url"] == f"/api/v1/analyses/{run_id}/report"


def test_report_endpoint_returns_markdown_and_citations(
    client: TestClient, analyst_headers: dict[str, str], admin_conn: Any
) -> None:
    run_id = complete_run(client, analyst_headers, admin_conn)
    response = client.get(f"/api/v1/analyses/{run_id}/report", headers=analyst_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["run_id"] == run_id
    assert "¥8,792,000.00" in payload["markdown"]
    assert "¥8,420,000.00" in payload["markdown"]
    assert "¥372,000.00" in payload["markdown"]
    assert payload["claim_refs"] == ["C0", "C1", "C2", "C3", "C4", "C5", "C6"]
    assert payload["rule_version"] == "v1.3"
    assert payload["snapshot_id"]
    assert payload["structured"]["verification"]["status"] == "PASSED"


def test_report_is_not_available_before_completion(
    client: TestClient, analyst_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/v1/analyses",
        headers={**analyst_headers, "Idempotency-Key": uuid4().hex},
        json={"question": "等待执行的对账", "period": "2026-10"},
    )
    run_id = created.json()["run_id"]
    response = client.get(f"/api/v1/analyses/{run_id}/report", headers=analyst_headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "REPORT_NOT_READY"


def test_evidence_endpoint_returns_sql_params_and_hashes(
    client: TestClient, analyst_headers: dict[str, str], admin_conn: Any
) -> None:
    run_id = complete_run(client, analyst_headers, admin_conn)
    response = client.get(
        f"/api/v1/analyses/{run_id}/evidence/control_totals", headers=analyst_headers
    )
    assert response.status_code == 200
    payload = response.json()
    assert "analytics.orders" in payload["sql"]
    assert payload["params"]["tenant_id"] == "acme-retail"
    assert payload["sql_hash"]
    assert payload["result_hash"]
    assert payload["result"][0]["gross_bookings_cents"] == 879_200_000


def test_unknown_evidence_is_404(
    client: TestClient, analyst_headers: dict[str, str], admin_conn: Any
) -> None:
    run_id = complete_run(client, analyst_headers, admin_conn)
    response = client.get(
        f"/api/v1/analyses/{run_id}/evidence/missing", headers=analyst_headers
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "EVIDENCE_NOT_FOUND"


def test_cross_tenant_results_are_not_visible(
    client: TestClient,
    analyst_headers: dict[str, str],
    globex_headers: dict[str, str],
    admin_conn: Any,
) -> None:
    run_id = complete_run(client, analyst_headers, admin_conn)
    assert (
        client.get(f"/api/v1/analyses/{run_id}/report", headers=globex_headers).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/analyses/{run_id}/evidence/control_totals", headers=globex_headers
        ).status_code
        == 404
    )


def test_frontend_assets_are_served_with_javascript_mime(
    client: TestClient,
) -> None:
    from pathlib import Path

    assets = Path(__file__).resolve().parents[3] / "frontend" / "dist" / "assets"
    javascript = sorted(assets.glob("*.js")) if assets.is_dir() else []
    if not javascript:
        pytest.skip("frontend/dist is not built")
    response = client.get(f"/assets/{javascript[0].name}")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_catalog_metrics_are_available_to_authenticated_users(
    client: TestClient, analyst_headers: dict[str, str]
) -> None:
    assert client.get("/api/v1/catalog/metrics").status_code == 401
    response = client.get("/api/v1/catalog/metrics", headers=analyst_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["currency"] == "CNY"
    assert payload["rule_version"] == "v1.3"
    assert payload["supported_periods"] == ["2026-10"]
    assert {metric["metric_id"] for metric in payload["metrics"]} == {
        "gross_bookings",
        "recognized_revenue",
        "difference",
        "residual",
    }
    assert [bucket["bucket"] for bucket in payload["buckets"]] == [
        "timing",
        "duplicate",
        "refund",
        "fee",
        "rounding",
    ]
    assert payload["buckets"][0]["owner"] == "财务运营"
    assert payload["buckets"][0]["label"] == "时间性差异"
