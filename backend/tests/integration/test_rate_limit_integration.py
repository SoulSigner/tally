"""Integration: login and create-run rate limiting.

Limits are per-process (single-instance demo), so the tests reconfigure the
shared limiters to small windows and reset them afterwards.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import get_create_limiter, get_login_limiter
from app.main import app
from app.scripts.seed import DEMO_PASSWORD

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(seeded_database: None) -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_limiters() -> Any:
    get_login_limiter().reset()
    get_create_limiter().reset()
    yield
    get_login_limiter().reset()
    get_create_limiter().reset()


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict[str, Any]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_repeated_login_failures_are_throttled_with_retry_after(
    client: TestClient, admin_conn: Any
) -> None:
    get_login_limiter().configure(limit=2, window_seconds=60)

    first = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "wrong-password-1"},
    )
    second = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "wrong-password-2"},
    )
    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "wrong-password-3"},
    )

    assert first.status_code == 401
    assert second.status_code == 401
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) > 0

    audits = admin_conn.execute(
        "SELECT decision, detail_json FROM platform.audit_events"
        " WHERE action = 'security.rate_limited' AND resource = 'auth.login'"
        " ORDER BY id DESC"
    ).fetchall()
    assert audits, "the login rate-limit denial must be audited"
    assert audits[0][0] == "DENY"
    assert "wrong-password" not in str(audits[0][1])


def test_a_successful_login_clears_the_failure_counter(client: TestClient) -> None:
    get_login_limiter().configure(limit=2, window_seconds=60)

    client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "wrong-password"},
    )
    login(client, "analyst@acme.test")
    after_success = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "wrong-password"},
    )

    assert after_success.status_code == 401


def test_limits_are_scoped_per_email_and_ip(client: TestClient) -> None:
    get_login_limiter().configure(limit=1, window_seconds=60)
    client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "wrong-password"},
    )

    other_email = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.test", "password": "wrong-password"},
    )

    assert other_email.status_code == 401


def test_create_run_is_throttled_per_user_with_an_audit(client: TestClient, admin_conn: Any) -> None:
    headers = login(client, "analyst@acme.test")
    get_create_limiter().configure(limit=2, window_seconds=60)
    identity = client.get("/api/v1/me", headers=headers).json()
    user_id = identity["id"]

    def create() -> Any:
        return client.post(
            "/api/v1/analyses",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={"question": "限流测试", "period": "2026-10"},
        )

    assert create().status_code == 202
    assert create().status_code == 202
    blocked = create()

    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) > 0

    audits = admin_conn.execute(
        "SELECT action, decision, detail_json FROM platform.audit_events"
        " WHERE actor_id = %s AND action = 'security.rate_limited'",
        (user_id,),
    ).fetchall()
    assert audits, "the rate-limit denial must be audited"
    assert audits[0][1] == "DENY"
    assert "限流测试" not in str(audits[0][2])
