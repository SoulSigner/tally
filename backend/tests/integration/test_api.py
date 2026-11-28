"""Integration tests for the HTTP API (real FastAPI + real PostgreSQL)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.security import create_access_token
from app.main import app
from app.scripts.seed import DEMO_PASSWORD
from app.services.auth import AuthService

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(seeded_database: None) -> TestClient:
    return TestClient(app)


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(scope="module")
def acme_login(client: TestClient) -> dict[str, Any]:
    return login(client, "analyst@acme.test")


@pytest.fixture(scope="module")
def globex_login(client: TestClient) -> dict[str, Any]:
    return login(client, "analyst@globex.test")


def auth_header(login_payload: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {login_payload['access_token']}"}


def test_healthz_is_public(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_reports_the_migration_version(client: TestClient) -> None:
    response = client.get("/readyz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["alembic_version"]
    assert payload["alembic_version"].split("_")[0].isdigit()


def test_login_returns_token_and_tenant(client: TestClient) -> None:
    payload = login(client, "admin@acme.test")
    assert payload["token_type"] == "bearer"
    assert payload["expires_in"] == 30 * 60
    assert payload["user"]["tenant_id"] == "acme-retail"
    assert payload["user"]["role"] == "admin"
    assert "platform:audit" in payload["user"]["scopes"]
    assert payload["tenant"]["id"] == "acme-retail"


def test_login_rejects_a_role_that_does_not_match_the_account(client: TestClient) -> None:
    wrong = client.post(
        "/api/v1/auth/login",
        json={
            "email": "analyst@acme.test",
            "password": DEMO_PASSWORD,
            "role": "admin",
        },
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "AUTH_REQUIRED"

    right = client.post(
        "/api/v1/auth/login",
        json={
            "email": "analyst@acme.test",
            "password": DEMO_PASSWORD,
            "role": "analyst",
        },
    )
    assert right.status_code == 200
    assert right.json()["user"]["role"] == "analyst"


def test_wrong_password_is_rejected_without_enumeration(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "definitely-wrong"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_unknown_email_is_rejected_like_a_wrong_password(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@acme.test", "password": "definitely-wrong"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_me_requires_a_bearer_token(client: TestClient) -> None:
    assert client.get("/api/v1/me").status_code == 401
    response = client.get("/api/v1/me", headers={"Authorization": "Basic abc"})
    assert response.status_code == 401


def test_me_returns_the_token_identity(client: TestClient, acme_login: dict[str, Any]) -> None:
    response = client.get("/api/v1/me", headers=auth_header(acme_login))
    assert response.status_code == 200
    payload = response.json()
    assert payload["tenant_id"] == "acme-retail"
    assert payload["role"] == "analyst"
    assert payload["scopes"] == ["analysis:read", "analysis:write"]


def test_expired_token_is_rejected(client: TestClient) -> None:
    settings = get_settings()
    now = datetime.now(UTC) - timedelta(hours=2)
    token, _ = create_access_token(
        user_id="user_1",
        tenant_id="acme-retail",
        role="analyst",
        secret=settings.jwt_secret.get_secret_value(),
        ttl_minutes=30,
        now=now,
    )
    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_inconsistent_scope_claim_is_rejected(client: TestClient) -> None:
    settings = get_settings()
    payload = {
        "sub": "user_1",
        "tenant_id": "acme-retail",
        "role": "analyst",
        "scope": ["platform:audit"],
        "iat": int(datetime.now(UTC).timestamp()),
        "exp": int((datetime.now(UTC) + timedelta(minutes=30)).timestamp()),
        "jti": "forged",
        "iss": "tally",
        "aud": "tally-api",
    }
    token = jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm="HS256")
    response = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_create_run_returns_202_and_is_queryable(
    client: TestClient, acme_login: dict[str, Any], admin_conn: Any
) -> None:
    response = client.post(
        "/api/v1/analyses",
        headers={**auth_header(acme_login), "Idempotency-Key": uuid4().hex},
        json={
            "question": "2026 年 10 月财务确认收入比订单系统少 372,000，差异在哪里？",
            "period": "2026-10",
        },
    )
    assert response.status_code == 202, response.text
    created = response.json()
    assert created["status"] == "QUEUED"
    assert created["links"]["self"] == f"/api/v1/analyses/{created['run_id']}"

    detail = client.get(created["links"]["self"], headers=auth_header(acme_login))
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["run"]["status"] == "QUEUED"
    assert payload["run"]["period"] == "2026-10"
    assert payload["run"]["snapshot_id"]
    assert payload["run"]["data_version"].startswith("seed-")
    assert payload["run"]["rule_version"] == "v1.3"
    assert [event["event_type"] for event in payload["events"]] == ["run_queued"]

    tenant = admin_conn.execute(
        "SELECT tenant_id, period, snapshot_id FROM platform.analysis_runs WHERE id = %s",
        (created["run_id"],),
    ).fetchone()
    assert tenant[0] == "acme-retail"


def test_idempotency_key_returns_the_same_run_for_the_same_payload(
    client: TestClient, acme_login: dict[str, Any]
) -> None:
    key = uuid4().hex
    body = {"question": "请对账 2026-10", "period": "2026-10"}
    headers = {**auth_header(acme_login), "Idempotency-Key": key}
    first = client.post("/api/v1/analyses", headers=headers, json=body)
    second = client.post("/api/v1/analyses", headers=headers, json=body)
    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["run_id"] == second.json()["run_id"]


def test_idempotency_conflict_on_different_payload(
    client: TestClient, acme_login: dict[str, Any]
) -> None:
    key = uuid4().hex
    headers = {**auth_header(acme_login), "Idempotency-Key": key}
    client.post("/api/v1/analyses", headers=headers, json={"question": "问题 A", "period": "2026-10"})
    response = client.post(
        "/api/v1/analyses", headers=headers, json={"question": "问题 B", "period": "2026-10"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_request_body_cannot_carry_a_tenant(
    client: TestClient, acme_login: dict[str, Any]
) -> None:
    response = client.post(
        "/api/v1/analyses",
        headers=auth_header(acme_login),
        json={"question": "对账", "period": "2026-10", "tenant_id": "globex-demo"},
    )
    assert response.status_code == 422


def test_unsupported_period_is_rejected(
    client: TestClient, acme_login: dict[str, Any]
) -> None:
    response = client.post(
        "/api/v1/analyses",
        headers=auth_header(acme_login),
        json={"question": "对账", "period": "2026-09"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_PERIOD"


def test_missing_question_is_rejected(
    client: TestClient, acme_login: dict[str, Any]
) -> None:
    response = client.post(
        "/api/v1/analyses", headers=auth_header(acme_login), json={"period": "2026-10"}
    )
    assert response.status_code == 422


def test_unknown_run_is_404(client: TestClient, acme_login: dict[str, Any]) -> None:
    response = client.get("/api/v1/analyses/run_missing", headers=auth_header(acme_login))
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RUN_NOT_FOUND"


def test_cross_tenant_run_access_is_not_visible(
    client: TestClient,
    acme_login: dict[str, Any],
    globex_login: dict[str, Any],
) -> None:
    created = client.post(
        "/api/v1/analyses",
        headers={**auth_header(acme_login), "Idempotency-Key": uuid4().hex},
        json={"question": "对账", "period": "2026-10"},
    ).json()
    response = client.get(
        f"/api/v1/analyses/{created['run_id']}", headers=auth_header(globex_login)
    )
    # RLS hides the row, so the API returns 404 rather than revealing that the
    # run exists in another tenant (the old app-layer check returned 403).
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RUN_NOT_FOUND"


def test_events_support_after_seq_filter(
    client: TestClient, acme_login: dict[str, Any]
) -> None:
    created = client.post(
        "/api/v1/analyses",
        headers={**auth_header(acme_login), "Idempotency-Key": uuid4().hex},
        json={"question": "对账", "period": "2026-10"},
    ).json()
    response = client.get(
        f"/api/v1/analyses/{created['run_id']}/events?after_seq=1",
        headers=auth_header(acme_login),
    )
    assert response.status_code == 200
    assert response.json()["events"] == []


def test_logout_writes_an_audit_event(
    client: TestClient, acme_login: dict[str, Any], admin_conn: Any
) -> None:
    before = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.audit_events WHERE action = 'logout'"
    ).fetchone()[0]
    response = client.post("/api/v1/auth/logout", headers=auth_header(acme_login))
    assert response.status_code == 200
    after = admin_conn.execute(
        "SELECT COUNT(*) FROM platform.audit_events WHERE action = 'logout'"
    ).fetchone()[0]
    assert after == before + 1

    # Logout increments token_version; the pre-logout token must not work.
    revoked = client.get("/api/v1/me", headers=auth_header(acme_login))
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "AUTH_REQUIRED"

    # A fresh login gets the incremented token_version and works again.
    fresh = login(client, "analyst@acme.test")
    assert client.get("/api/v1/me", headers=auth_header(fresh)).status_code == 200


def test_inactive_user_token_is_rejected(
    client: TestClient, globex_login: dict[str, Any], admin_conn: Any
) -> None:
    user_id = admin_conn.execute(
        "SELECT id FROM platform.users WHERE email = 'analyst@globex.test'"
    ).fetchone()[0]
    try:
        admin_conn.execute(
            "UPDATE platform.users SET active = false WHERE id = %s", (user_id,)
        )
        AuthService.clear_user_cache()
        response = client.get("/api/v1/me", headers=auth_header(globex_login))
        assert response.status_code == 401
    finally:
        admin_conn.execute("UPDATE platform.users SET active = true WHERE id = %s", (user_id,))
        AuthService.clear_user_cache()


def test_role_change_invalidates_an_old_token(
    client: TestClient, globex_login: dict[str, Any], admin_conn: Any
) -> None:
    user_id = admin_conn.execute(
        "SELECT id FROM platform.users WHERE email = 'analyst@globex.test'"
    ).fetchone()[0]
    try:
        admin_conn.execute(
            "UPDATE platform.users SET role = 'admin' WHERE id = %s", (user_id,)
        )
        AuthService.clear_user_cache()
        response = client.get("/api/v1/me", headers=auth_header(globex_login))
        assert response.status_code == 401
    finally:
        admin_conn.execute(
            "UPDATE platform.users SET role = 'analyst' WHERE id = %s", (user_id,)
        )
        AuthService.clear_user_cache()


def test_request_id_header_is_echoed(client: TestClient) -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "req-test-123"})
    assert response.headers["X-Request-ID"] == "req-test-123"


def test_request_log_carries_the_trace_fields(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="tally.api"):
        response = client.get("/healthz", headers={"X-Request-ID": "req-log-1"})

    assert response.status_code == 200
    records = [record for record in caplog.records if record.getMessage() == "api.request"]
    assert records, "the API must emit one structured log per request"
    record = records[-1]
    assert getattr(record, "request_id", None) == "req-log-1"
    assert getattr(record, "method", None) == "GET"
    assert getattr(record, "path", None) == "/healthz"
    assert getattr(record, "status_code", None) == 200
    assert getattr(record, "latency_ms", None) >= 0


def test_serves_the_built_spa_and_keeps_api_404s(client: TestClient) -> None:
    from app.main import FRONTEND_DIST

    if not FRONTEND_DIST.is_dir():
        pytest.skip("frontend/dist is not built in this checkout")

    index = client.get("/")
    assert index.status_code == 200
    assert 'id="root"' in index.text

    deep_link = client.get("/analysis/run_deep_link")
    assert deep_link.status_code == 200
    assert 'id="root"' in deep_link.text

    assert client.get("/api/does-not-exist").status_code == 404


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "bad id with spaces"})
    assert response.headers["X-Request-ID"] != "bad id with spaces"
    assert response.headers["X-Request-ID"].startswith("req_")
