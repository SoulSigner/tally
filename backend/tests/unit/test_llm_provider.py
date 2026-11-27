"""Unit tests for the LLM provider adapters (no network)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.core.errors import LLMUnavailable
from app.domain.plan import AnalysisPlan, PlanWithSpecs
from app.llm import build_llm_provider
from app.llm.deepseek import DeepSeekProvider
from app.llm.mock import MockLLMProvider

VALID_PLAN = {
    "task_type": "reconciliation",
    "period": "2026-10",
    "currency": "CNY",
    "objective": "对 2026-10 收入差异对账",
    "required_metrics": ["gross_bookings", "recognized_revenue"],
    "required_dimensions": ["bucket"],
    "required_buckets": ["timing", "refund"],
    "clarification_needed": False,
    "clarification_question": None,
}


def fake_completion(content: str, prompt_tokens: int = 11, completion_tokens: int = 22) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
        ),
    )


class FakeCompletions:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.calls = 0
        self.last_kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        self.last_kwargs = kwargs
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class FakeClient:
    def __init__(self, responses: list[Any]) -> None:
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


def deepseek_settings(**overrides: Any) -> Settings:
    payload: dict[str, Any] = {
        "deepseek_api_key": "sk-test",
        "llm_provider": "deepseek",
        "llm_max_retries": 1,
        "llm_transport_retries": 0,
    }
    payload.update(overrides)
    return Settings(_env_file=None, **payload)


class FakeStatusError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"status {status_code}")
        self.status_code = status_code


class FakeRateLimitError(FakeStatusError):
    pass


class FakeTimeoutError(Exception):
    pass


def test_mock_plan_spec_payload_uses_the_prompt_context() -> None:
    provider = MockLLMProvider()
    result = provider.generate_json(
        system="system",
        user="PERIOD: 2026-10\nLOCALE: zh-CN\nQUESTION: 财务比订单少 372,000，差异在哪？",
        schema=AnalysisPlan,
        purpose="plan_spec",
    )
    plan = result.payload
    assert isinstance(plan, AnalysisPlan)
    assert plan.period == "2026-10"
    assert plan.required_buckets == ["timing", "duplicate", "refund", "fee", "rounding"]
    assert "差异在哪" in plan.objective
    assert result.usage.model == "mock-deterministic"
    assert result.usage.prompt_tokens > 0


def test_mock_provider_defaults_to_a_plan_with_specs() -> None:
    provider = MockLLMProvider()
    result = provider.generate_json(
        system="system",
        user="PERIOD: 2026-10\nLOCALE: zh-CN\nQUESTION: 财务比订单少 372,000，差异在哪？",
        schema=PlanWithSpecs,
        purpose="plan_spec",
    )
    payload = result.payload

    assert isinstance(payload, PlanWithSpecs)
    assert payload.plan.period == "2026-10"
    assert {item.intent for item in payload.specs} >= {
        "control_totals",
        "difference_bridge",
    }


def test_mock_accepts_custom_responses_and_emitters() -> None:
    provider = MockLLMProvider(responses={"plan_spec": VALID_PLAN})
    result = provider.generate_json(
        system="s", user="PERIOD: 2026-10", schema=AnalysisPlan, purpose="plan_spec"
    )
    assert isinstance(result.payload, AnalysisPlan)
    assert result.payload.required_buckets == ["timing", "refund"]


def test_mock_can_be_configured_to_fail() -> None:
    provider = MockLLMProvider(failing_purposes={"plan_spec"})
    with pytest.raises(LLMUnavailable):
        provider.generate_json(
            system="s", user="PERIOD: 2026-10", schema=AnalysisPlan, purpose="plan_spec"
        )


def test_mock_text_generation_is_deterministic() -> None:
    provider = MockLLMProvider()
    first = provider.generate_text(system="s", user="u", purpose="report")
    second = provider.generate_text(system="s", user="u", purpose="report")
    assert first.text == second.text
    assert isinstance(first.text, str)


def test_deepseek_provider_validates_json_and_records_usage() -> None:
    client = FakeClient([fake_completion(AnalysisPlan(**VALID_PLAN).model_dump_json())])
    provider = DeepSeekProvider(deepseek_settings(), client=client)
    result = provider.generate_json(
        system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
    )
    assert isinstance(result.payload, AnalysisPlan)
    assert result.usage.prompt_tokens == 11
    assert result.usage.completion_tokens == 22
    assert result.usage.attempts == 1
    kwargs = client.chat.completions.last_kwargs
    assert kwargs["temperature"] == 0
    assert kwargs["response_format"] == {"type": "json_object"}


def test_deepseek_provider_retries_once_after_invalid_json() -> None:
    client = FakeClient(
        [fake_completion("not-json"), fake_completion(AnalysisPlan(**VALID_PLAN).model_dump_json())]
    )
    provider = DeepSeekProvider(deepseek_settings(), client=client)
    result = provider.generate_json(
        system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
    )
    assert isinstance(result.payload, AnalysisPlan)
    assert result.usage.attempts == 2
    assert client.chat.completions.calls == 2


def test_deepseek_provider_fails_closed_after_retries() -> None:
    client = FakeClient([fake_completion("bad"), fake_completion("still-bad")])
    provider = DeepSeekProvider(deepseek_settings(), client=client)
    with pytest.raises(LLMUnavailable):
        provider.generate_json(
            system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
        )


def test_deepseek_transport_error_is_wrapped() -> None:
    client = FakeClient([RuntimeError("network down")])
    provider = DeepSeekProvider(deepseek_settings(), client=client)
    with pytest.raises(LLMUnavailable) as info:
        provider.generate_json(
            system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
        )

    assert info.value.details["kind"] == "transport"
    assert info.value.details["attempts"] == 1


def test_deepseek_retries_rate_limits_and_records_the_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("app.llm.deepseek.time.sleep", sleeps.append)
    client = FakeClient(
        [
            FakeRateLimitError(429),
            fake_completion(AnalysisPlan(**VALID_PLAN).model_dump_json()),
        ]
    )
    provider = DeepSeekProvider(
        deepseek_settings(llm_transport_retries=1, llm_retry_backoff_seconds=0.5),
        client=client,
    )

    result = provider.generate_json(
        system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
    )

    assert isinstance(result.payload, AnalysisPlan)
    assert result.usage.attempts == 2
    assert client.chat.completions.calls == 2
    assert sleeps == [0.5]


def test_deepseek_does_not_retry_authentication_errors() -> None:
    client = FakeClient([FakeStatusError(401)])
    provider = DeepSeekProvider(
        deepseek_settings(llm_transport_retries=2), client=client
    )

    with pytest.raises(LLMUnavailable) as info:
        provider.generate_json(
            system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
        )

    assert info.value.details["kind"] == "auth"
    assert info.value.details["status"] == 401
    assert info.value.details["attempts"] == 1
    assert client.chat.completions.calls == 1


def test_deepseek_retry_exhaustion_keeps_the_status_and_attempts() -> None:
    client = FakeClient([FakeStatusError(429), FakeStatusError(429)])
    provider = DeepSeekProvider(
        deepseek_settings(llm_transport_retries=1), client=client
    )

    with pytest.raises(LLMUnavailable) as info:
        provider.generate_json(
            system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
        )

    assert info.value.details["kind"] == "rate_limit"
    assert info.value.details["status"] == 429
    assert info.value.details["attempts"] == 2
    assert client.chat.completions.calls == 2


def test_deepseek_invalid_json_after_retries_is_labelled() -> None:
    client = FakeClient([fake_completion("bad"), fake_completion("still-bad")])
    provider = DeepSeekProvider(deepseek_settings(), client=client)

    with pytest.raises(LLMUnavailable) as info:
        provider.generate_json(
            system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
        )

    assert info.value.details["kind"] == "invalid_json"
    assert info.value.details["attempts"] == 2


def test_deepseek_uses_a_larger_output_budget_for_plan_spec() -> None:
    client = FakeClient([fake_completion(AnalysisPlan(**VALID_PLAN).model_dump_json())])
    provider = DeepSeekProvider(
        deepseek_settings(deepseek_max_tokens=512, deepseek_plan_max_tokens=2048),
        client=client,
    )

    provider.generate_json(
        system="system", user="user", schema=AnalysisPlan, purpose="plan_spec"
    )

    assert client.chat.completions.last_kwargs["max_tokens"] == 2048

    text_client = FakeClient([fake_completion("# 报告")])
    text_provider = DeepSeekProvider(
        deepseek_settings(deepseek_max_tokens=512, deepseek_plan_max_tokens=2048),
        client=text_client,
    )
    text_provider.generate_text(system="s", user="u", purpose="report")
    assert text_client.chat.completions.last_kwargs["max_tokens"] == 512


def test_deepseek_text_generation() -> None:
    client = FakeClient([fake_completion("# 报告\n\n内容")])
    provider = DeepSeekProvider(deepseek_settings(), client=client)
    result = provider.generate_text(system="s", user="u", purpose="report")
    assert result.text.startswith("# 报告")
    assert result.usage.prompt_tokens == 11


def test_factory_uses_mock_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)
    provider = build_llm_provider(settings)
    assert isinstance(provider, MockLLMProvider)


def test_factory_requires_a_key_for_deepseek() -> None:
    settings = Settings(_env_file=None, llm_provider="deepseek", deepseek_api_key="")
    provider = build_llm_provider(settings)
    assert isinstance(provider, MockLLMProvider)
