"""Unit tests for the versioned prompt loader."""

from __future__ import annotations

import pytest

from app.llm import prompt_loader


def test_loads_a_bundled_prompt_and_caches_it() -> None:
    first = prompt_loader.load_prompt("plan_spec")
    second = prompt_loader.load_prompt("plan_spec")

    assert first.strip()
    assert second is first


def test_missing_prompt_names_the_file() -> None:
    with pytest.raises(FileNotFoundError, match="not-a-real-prompt"):
        prompt_loader.load_prompt("not-a-real-prompt")


def test_render_prompt_formats_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        prompt_loader, "load_prompt", lambda name: f"{name}: hello {{who}}"  # noqa: ARG005
    )

    assert prompt_loader.render_prompt("greeting", who="tally") == "greeting: hello tally"
