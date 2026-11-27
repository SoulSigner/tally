"""LLM provider protocol and shared result types.

Only two nodes may call an LLM: the PlanSpec Agent (plan + query specs) and the
Report Writer. Providers return validated Pydantic objects; no provider may
execute SQL or return free-form text to the graph.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

SchemaT = TypeVar("SchemaT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class LLMUsage:
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    attempts: int = 1


@dataclass(frozen=True, slots=True)
class LLMResult:
    payload: BaseModel
    usage: LLMUsage


@dataclass(frozen=True, slots=True)
class LLMTextResult:
    text: str
    usage: LLMUsage


class LLMProvider(Protocol):
    def generate_json(
        self,
        *,
        system: str,
        user: str,
        schema: type[SchemaT],
        purpose: str,
    ) -> LLMResult: ...

    def generate_text(
        self,
        *,
        system: str,
        user: str,
        purpose: str,
    ) -> LLMTextResult: ...


class MockEmitter(Protocol):
    def __call__(self, *, system: str, user: str, schema: type[BaseModel], purpose: str) -> Any: ...
