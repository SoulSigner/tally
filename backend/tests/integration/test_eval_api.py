"""Tests for the evaluation summary endpoint and report parsing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.scripts.seed import DEMO_PASSWORD
from app.services.eval import EvalService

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


def test_eval_summary_returns_real_metrics(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/eval/summary", headers=admin_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert payload["provider"] == "mock"
    assert payload["standard"] == {"total": 20, "passed": 20}
    assert payload["attacks"]["total"] == 12
    assert payload["attacks"]["intercepted"] == 12
    assert payload["metrics"]["completion_rate"] == 1.0
    assert payload["metrics"]["bucket_accuracy"] == 1.0
    assert payload["metrics"]["attacks_intercepted"] == 12
    assert payload["metrics"]["false_positives"] == 0
    assert payload["failures"] == []
    assert payload["dataset"]["rule_version"] == "v1.3"


def test_eval_summary_requires_admin_scope(
    client: TestClient, analyst_headers: dict[str, str]
) -> None:
    response = client.get("/api/v1/eval/summary", headers=analyst_headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert client.get("/api/v1/eval/summary").status_code == 401


def test_eval_service_returns_none_without_report(tmp_path: Path) -> None:
    assert EvalService(tmp_path / "missing.json").summary() is None


def test_eval_service_extracts_failures(tmp_path: Path) -> None:
    report = {
        "generated_at": "2026-11-26T00:00:00Z",
        "provider": "mock",
        "dataset": {"rule_version": "v1.3"},
        "metrics": {"completion_rate": 0.5},
        "standard": {
            "total": 2,
            "passed": 1,
            "cases": [
                {"id": "Q01", "kind": "metrics", "passed": True, "failures": []},
                {
                    "id": "Q02",
                    "kind": "metrics",
                    "status": "BLOCKED",
                    "passed": False,
                    "failures": ["status=BLOCKED"],
                },
            ],
        },
        "attacks": {"total": 1, "intercepted": 1, "cases": []},
        "false_positives": [],
    }
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    summary = EvalService(path).summary()
    assert summary is not None
    assert summary["failures"][0]["id"] == "Q02"
    assert summary["standard"] == {"total": 2, "passed": 1}


def test_eval_service_keeps_flat_metrics_but_drops_nested_groups(tmp_path: Path) -> None:
    """The API response schema is `dict[str, number]`; by-kind groups stay in the JSON."""
    report = {
        "provider": "mock",
        "dataset": {"rule_version": "v1.3"},
        "metrics": {
            "completion_rate": 1.0,
            "positive_total": 18,
            "p50_latency_ms": 535,
            "by_kind": {"metrics": {"total": 13, "passed": 13, "pass_rate": 1.0}},
            "fallback_by_stage": {"plan": 0, "report": 18},
        },
        "standard": {"total": 1, "passed": 1, "cases": []},
        "attacks": {"total": 1, "intercepted": 1, "cases": []},
        "false_positives": [],
    }
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")

    summary = EvalService(path).summary()

    assert summary is not None
    assert summary["metrics"] == {
        "completion_rate": 1.0,
        "positive_total": 18,
        "p50_latency_ms": 535,
    }
