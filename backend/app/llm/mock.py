"""Deterministic mock LLM provider used by tests and offline demos.

It parses the machine-readable context lines that the prompt builders always
include (`PERIOD:`, `QUESTION:`) and returns valid Pydantic payloads. Tests can
override any purpose with a custom emitter or force failures.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from pydantic import BaseModel

from app.core.errors import LLMUnavailable
from app.domain.plan import AnalysisPlan, PlanWithSpecs
from app.domain.queryspec import QuerySpec
from app.llm.base import LLMResult, LLMTextResult, LLMUsage

PERIOD_RE = re.compile(r"^PERIOD:\s*(\S+)\s*$", re.MULTILINE)
QUESTION_RE = re.compile(r"^QUESTION:\s*(.+)$", re.MULTILINE)
LOCALE_RE = re.compile(r"^LOCALE:\s*(\S+)\s*$", re.MULTILINE)

DEFAULT_METRICS = ["gross_bookings", "recognized_revenue", "difference", "residual"]
DEFAULT_DIMENSIONS = ["bucket"]
DEFAULT_BUCKETS = ["timing", "duplicate", "refund", "fee", "rounding"]

Emitter = Callable[[str, str, type[BaseModel], str], Any]


@dataclass
class MockLLMProvider:
    model: str = "mock-deterministic"
    responses: dict[str, Any] = field(default_factory=dict)
    emitters: dict[str, Emitter] = field(default_factory=dict)
    failing_purposes: set[str] = field(default_factory=set)
    calls: list[dict[str, str]] = field(default_factory=list)

    def generate_json(
        self,
        *,
        system: str,
        user: str,
        schema: type[BaseModel],
        purpose: str,
    ) -> LLMResult:
        started = perf_counter()
        self.calls.append({"purpose": purpose, "system": system, "user": user})
        if purpose in self.failing_purposes:
            raise LLMUnavailable(f"mock provider configured to fail for {purpose}")
        emitter = self.emitters.get(purpose)
        if emitter is not None:
            payload = emitter(system, user, schema, purpose)
        elif purpose in self.responses:
            payload = self.responses[purpose]
        else:
            payload = self._default_payload(schema, user, purpose)
        if isinstance(payload, dict):
            payload = schema.model_validate(payload)
        if not isinstance(payload, schema):
            raise LLMUnavailable(f"mock payload for {purpose} does not match {schema.__name__}")
        usage = LLMUsage(
            model=self.model,
            prompt_tokens=len(system) + len(user),
            completion_tokens=len(payload.model_dump_json()),
            latency_ms=int((perf_counter() - started) * 1000),
        )
        return LLMResult(payload=payload, usage=usage)

    def generate_text(self, *, system: str, user: str, purpose: str) -> LLMTextResult:
        started = perf_counter()
        self.calls.append({"purpose": purpose, "system": system, "user": user})
        if purpose in self.failing_purposes:
            raise LLMUnavailable(f"mock provider configured to fail for {purpose}")
        override = self.responses.get(purpose)
        text = override if isinstance(override, str) else "# 对账报告\n\n（mock provider 文本输出）"
        usage = LLMUsage(
            model=self.model,
            prompt_tokens=len(system) + len(user),
            completion_tokens=len(text),
            latency_ms=int((perf_counter() - started) * 1000),
        )
        return LLMTextResult(text=text, usage=usage)

    def _default_payload(self, schema: type[BaseModel], user: str, purpose: str) -> BaseModel:
        period_match = PERIOD_RE.search(user)
        question_match = QUESTION_RE.search(user)
        locale_match = LOCALE_RE.search(user)
        period = period_match.group(1) if period_match else "2026-10"
        question = question_match.group(1).strip() if question_match else "收入对账"
        locale = locale_match.group(1) if locale_match else "zh-CN"

        if issubclass(schema, AnalysisPlan):
            return self._default_plan(period=period, locale=locale, question=question)
        if issubclass(schema, PlanWithSpecs):
            return PlanWithSpecs(
                plan=self._default_plan(period=period, locale=locale, question=question),
                specs=self._default_specs(period),
            )
        raise LLMUnavailable(f"mock provider has no default for purpose {purpose} ({schema.__name__})")

    @staticmethod
    def _default_plan(*, period: str, locale: str, question: str) -> AnalysisPlan:
        return AnalysisPlan(
            task_type="reconciliation",
            period=period,
            currency="CNY",
            objective=f"对 {period} 的收入差异进行对账（{locale}）：{question[:200]}",
            required_metrics=list(DEFAULT_METRICS),
            required_dimensions=list(DEFAULT_DIMENSIONS),
            required_buckets=list(DEFAULT_BUCKETS),
        )

    @staticmethod
    def _default_specs(period: str) -> list[QuerySpec]:
        return [
            QuerySpec(
                query_key="control_totals",
                intent="control_totals",
                period=period,
                expected_grain="one_row",
            ),
            QuerySpec(
                query_key="bridge",
                intent="difference_bridge",
                period=period,
                expected_grain="bucket",
            ),
            QuerySpec(
                query_key="drill_channel",
                intent="drilldown",
                period=period,
                group_by=["channel"],
                expected_grain="channel",
                limit=10,
            ),
        ]
