"""Static asset delivery: hashed bundles are immutable; the shell is not.

The SPA is served by FastAPI itself, so cache and compression headers have to
come from the app rather than a reverse proxy.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>shell</body></html>", encoding="utf-8")
    (assets / "app-abc123.js").write_text(
        "console.log('" + "x" * 4000 + "');", encoding="utf-8"
    )
    monkeypatch.setattr(main, "FRONTEND_DIST", dist)
    yield TestClient(main.create_app())


def test_hashed_assets_are_immutable_and_compressed(client: TestClient) -> None:
    response = client.get("/assets/app-abc123.js", headers={"Accept-Encoding": "gzip"})

    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]
    assert "max-age=31536000" in response.headers["cache-control"]
    assert response.headers.get("content-encoding") == "gzip"
    assert "console.log" in response.text


def test_the_spa_shell_is_not_cached(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_a_missing_asset_does_not_claim_to_be_immutable(client: TestClient) -> None:
    response = client.get("/assets/missing.js")

    assert response.status_code == 404
    assert "immutable" not in response.headers.get("cache-control", "")
