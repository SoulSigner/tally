"""Unit tests for the ASGI entry point used by the container image."""

from __future__ import annotations

import pytest

from app.api import server


def test_main_installs_json_logging_and_skips_uvicorn_log_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, object] = {}
    monkeypatch.setattr(server, "configure_logging", lambda **kwargs: calls.update(kwargs))
    monkeypatch.setattr(
        server.uvicorn,
        "run",
        lambda target, **kwargs: calls.update({"target": target, **kwargs}),
    )
    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "8123")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    assert server.main() == 0

    assert calls["level"] == "DEBUG"
    assert calls["target"] == "app.main:app"
    assert calls["host"] == "127.0.0.1"
    assert calls["port"] == 8123
    assert calls["log_config"] is None
