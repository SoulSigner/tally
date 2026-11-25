"""LLM provider factory.

`LLM_PROVIDER=deepseek` is used only when a key is configured; otherwise the
deterministic mock keeps local demos and CI offline-safe.
"""

from __future__ import annotations

from app.config import Settings, get_settings
from app.llm.base import LLMProvider
from app.llm.mock import MockLLMProvider


def build_llm_provider(settings: Settings | None = None) -> LLMProvider:
    resolved = settings or get_settings()
    if (
        resolved.llm_provider == "deepseek"
        and resolved.deepseek_api_key.get_secret_value().strip()
    ):
        from app.llm.deepseek import DeepSeekProvider

        return DeepSeekProvider(resolved)
    return MockLLMProvider()
