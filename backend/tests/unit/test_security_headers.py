"""Security headers and the request-body size ceiling.

The API serves both JSON and the built SPA, so the middleware has to cover API
errors, the shell and oversized bodies; relying on a reverse proxy is not enough
for the local Compose deployment.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main

ONE_MIB = 1_048_576


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>shell</body></html>", encoding="utf-8")
    monkeypatch.setattr(main, "FRONTEND_DIST", dist)
    yield TestClient(main.create_app())


def assert_security_headers(response: httpx.Response) -> None:
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    csp = headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp


def test_health_responses_carry_the_security_headers(client: TestClient) -> None:
    assert_security_headers(client.get("/healthz"))


def test_the_spa_shell_carries_the_security_headers(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert_security_headers(response)


def test_api_errors_also_carry_the_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert_security_headers(response)


def test_an_oversized_json_body_is_rejected_with_413(client: TestClient) -> None:
    payload = b'{"email":"' + b"a" * (ONE_MIB + 1) + b'"}'

    response = client.post(
        "/api/v1/auth/login",
        content=payload,
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert_security_headers(response)


def test_a_chunked_body_cannot_bypass_the_ceiling(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        yield b'{"email":"'
        yield b"a" * (ONE_MIB + 1)
        yield b'"}'

    response = client.post(
        "/api/v1/auth/login",
        content=chunks(),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 413


def test_a_small_body_still_reaches_the_route(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "not-an-email"},
    )

    assert response.status_code == 422
