"""Integration tests for public self-registration."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def cleanup_registered_users(admin_dsn: str) -> Iterator[None]:
    yield
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("DELETE FROM platform.users WHERE email LIKE 'reg-%@acme.test'")


@pytest.fixture(scope="module")
def client(seeded_database: None) -> TestClient:
    return TestClient(app)


def test_register_creates_an_analyst_in_the_demo_tenant_and_logs_in(
    client: TestClient,
) -> None:
    email = f"reg-new-{uuid4().hex[:10]}@acme.test"

    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "register-demo-2026"},
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["user"]["email"] == email
    assert payload["user"]["role"] == "analyst"
    assert payload["tenant"]["id"] == "acme-retail"
    me = client.get(
        "/api/v1/me",
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["tenant_id"] == "acme-retail"
    assert me.json()["role"] == "analyst"


def test_register_rejects_a_duplicate_email(client: TestClient) -> None:
    email = f"reg-dup-{uuid4().hex[:10]}@acme.test"
    body = {"email": email, "password": "register-demo-2026"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201

    duplicate = client.post("/api/v1/auth/register", json=body)

    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


def test_register_rejects_a_short_password(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": f"reg-short-{uuid4().hex[:10]}@acme.test", "password": "short"},
    )
    assert response.status_code == 422


def test_register_writes_an_audit_event(client: TestClient, admin_conn: Any) -> None:
    email = f"reg-audit-{uuid4().hex[:10]}@acme.test"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "register-demo-2026"},
    )
    assert response.status_code == 201
    user_id = response.json()["user"]["id"]
    rows = admin_conn.execute(
        "SELECT action, tenant_id FROM platform.audit_events"
        " WHERE action = 'auth.register' AND actor_id = %s::uuid",
        (user_id,),
    ).fetchall()
    assert rows == [("auth.register", "acme-retail")]
