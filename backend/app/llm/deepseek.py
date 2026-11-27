"""DeepSeek provider (OpenAI-compatible chat completions).

The provider only returns validated Pydantic objects. JSON validation failures
are retried once with the validation error appended; transient transport errors
(rate limits, timeouts, 5xx) are retried with exponential backoff. Every failure
carries a classified `kind`/`status`/`attempts` so the plan stage can explain a
fallback instead of collapsing everything into `LLM_UNAVAILABLE`.
"""

from __future__ import annotations

import json
import time
from time import perf_counter
from typing import Any

from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings
from app.core.errors import LLMUnavailable
from app.llm.base import LLMResult, LLMTextResult, LLMUsage

MAX_RETRY_DELAY_SECONDS = 30.0


def classify_transport_error(exc: Exception) -> tuple[str, int | None, bool]:
    """Map an SDK/transport exception to (kind, http_status, retryable)."""
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
    name = type(exc).__name__.lower()

    if status == 429 or "ratelimit" in name:
        return "rate_limit", status or 429, True
    if status in (408, 504) or "timeout" in name or isinstance(exc, TimeoutError):
        return "timeout", status, True
    if "connection" in name or "connect" in name:
        return "connection", status, True
    if status is not None and 500 <= status < 600:
        return "server", status, True
    if status in (401, 403):
        return "auth", status, False
    if status == 404:
        return "not_found", status, False
    if status is not None and 400 <= status < 500:
        return "bad_request", status, False
    return "transport", status, True


class DeepSeekProvider:
    def __init__(self, settings: Settings | None = None, client: Any | None = None) -> None:
        self.settings = settings or get_settings()
        self.model = self.settings.deepseek_model
        self.max_retries = self.settings.llm_max_retries
        self.transport_retries = self.settings.llm_transport_retries
        self.backoff_seconds = self.settings.llm_retry_backoff_seconds
        self.timeout = self.settings.llm_timeout_seconds
        api_key = self.settings.deepseek_api_key.get_secret_value()
        if client is None:
            if not api_key:
                raise LLMUnavailable("DEEPSEEK_API_KEY is not configured")
            from openai import OpenAI

            client = OpenAI(
                api_key=api_key,
                base_url=self.settings.deepseek_base_url,
                timeout=self.timeout,
                # Our own retry loop (JSON validation) controls attempts; letting
                # the SDK retry too multiplies latency and token spend.
                max_retries=0,
            )
        self._client = client

    def generate_json(
        self,
        *,
        system: str,
        user: str,
        schema: type[BaseModel],
        purpose: str,
    ) -> LLMResult:
        schema_text = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        system_prompt = f"{system}\n\n必须输出符合该 JSON Schema 的单个 JSON 对象：\n{schema_text}"
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user},
        ]
        schema_retries = 0
        transport_retries = 0
        attempts = 0
        while True:
            attempts += 1
            started = perf_counter()
            try:
                completion = self._client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0,
                    max_tokens=self._max_tokens(purpose),
                    response_format={"type": "json_object"},
                )
            except Exception as exc:  # noqa: BLE001 - SDK raises vendor-specific errors
                kind, status, retryable = classify_transport_error(exc)
                if retryable and transport_retries < self.transport_retries:
                    transport_retries += 1
                    time.sleep(self._backoff(transport_retries))
                    continue
                raise self._transport_failure(
                    purpose, exc, kind, status, attempts, retryable
                ) from exc

            try:
                content = completion.choices[0].message.content or ""
                payload = schema.model_validate_json(content)
            except ValidationError as exc:
                if schema_retries >= self.max_retries:
                    raise LLMUnavailable(
                        f"DeepSeek returned invalid JSON for {purpose}",
                        details={
                            "kind": "invalid_json",
                            "status": None,
                            "attempts": attempts,
                            "retryable": False,
                        },
                    ) from exc
                schema_retries += 1
                messages[-1]["content"] = (
                    user
                    + "\n\n上一次输出未通过 JSON Schema 校验："
                    + str(exc)[:500]
                    + "\n请只输出严格合法的 JSON，不要输出 Markdown。"
                )
                continue
            return LLMResult(
                payload=payload,
                usage=self._usage(completion, started, attempts),
            )

    def generate_text(self, *, system: str, user: str, purpose: str) -> LLMTextResult:
        transport_retries = 0
        attempts = 0
        while True:
            attempts += 1
            started = perf_counter()
            try:
                completion = self._client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=0,
                    max_tokens=self._max_tokens(purpose),
                )
                text = completion.choices[0].message.content or ""
            except Exception as exc:  # noqa: BLE001 - SDK raises vendor-specific errors
                kind, status, retryable = classify_transport_error(exc)
                if retryable and transport_retries < self.transport_retries:
                    transport_retries += 1
                    time.sleep(self._backoff(transport_retries))
                    continue
                raise self._transport_failure(
                    purpose, exc, kind, status, attempts, retryable
                ) from exc
            if not text.strip():
                raise LLMUnavailable(
                    f"DeepSeek returned an empty answer for {purpose}",
                    details={
                        "kind": "empty_answer",
                        "status": None,
                        "attempts": attempts,
                        "retryable": False,
                    },
                )
            return LLMTextResult(text=text, usage=self._usage(completion, started, attempts))

    def _max_tokens(self, purpose: str) -> int:
        return (
            self.settings.deepseek_plan_max_tokens
            if purpose == "plan_spec"
            else self.settings.deepseek_max_tokens
        )

    def _backoff(self, retry_index: int) -> float:
        return min(
            self.backoff_seconds * (2 ** (retry_index - 1)),
            MAX_RETRY_DELAY_SECONDS,
        )

    @staticmethod
    def _transport_failure(
        purpose: str,
        exc: Exception,
        kind: str,
        status: int | None,
        attempts: int,
        retryable: bool,
    ) -> LLMUnavailable:
        return LLMUnavailable(
            f"DeepSeek request failed ({kind}) for {purpose}",
            details={
                "kind": kind,
                "status": status,
                "attempts": attempts,
                "retryable": retryable,
                "error_type": type(exc).__name__,
            },
        )

    def _usage(self, completion: Any, started: float, attempts: int) -> LLMUsage:
        usage = getattr(completion, "usage", None)
        return LLMUsage(
            model=self.model,
            prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
            latency_ms=int((perf_counter() - started) * 1000),
            attempts=attempts,
        )
