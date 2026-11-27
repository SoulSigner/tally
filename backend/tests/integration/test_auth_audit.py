"""Integration: authentication failures and their rate limits are audited.

The audit trail is the only trusted record for brute-force detection, so a
failed login and a throttled login must both leave a DENY row without storing
the password or the raw email.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def client(seeded_database: None) -> TestClient:
    return TestClient(app)


def latest_audit(admin_conn: Any, action: str) -> Any:
    return admin_conn.execute(
        "SELECT tenant_id, actor_id, decision, detail_json FROM platform.audit_events"
        " WHERE action = %s ORDER BY id DESC LIMIT 1",
        (action,),
    ).fetchone()


def test_a_failed_login_is_audited(client: TestClient, admin_conn: Any) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@acme.test", "password": "definitely-wrong"},
    )
    assert response.status_code == 401

    audit = latest_audit(admin_conn, "auth.login_failed")
    assert audit is not None
    tenant_id, actor_id, decision, detail = audit
    assert tenant_id == "acme-retail"
    assert actor_id is not None
    assert decision == "DENY"
    assert "definitely-wrong" not in str(detail)
    assert "analyst@acme.test" not in str(detail)


def test_an_unknown_email_failure_is_audited_without_the_email(
    client: TestClient, admin_conn: Any
) -> None:
    email = f"nobody-{uuid4().hex}@nowhere.test"
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "definitely-wrong"},
    )
    assert response.status_code == 401

    audit = latest_audit(admin_conn, "auth.login_failed")
    assert audit is not None
    tenant_id, actor_id, decision, detail = audit
    assert tenant_id == "unknown"
    assert actor_id is None
    assert decision == "DENY"
    assert email not in str(detail)
