"""Trusted execution context.

`tenant_id` is injected by the server from the JWT; it is never read from the
LLM output, the QuerySpec or the request body.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ExecutionContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str = Field(min_length=1, max_length=64)
    tenant_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    user_id: str = Field(min_length=1, max_length=64)
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    rule_version: str = Field(default="v1.3", min_length=1, max_length=16)
    request_id: str = Field(default="req-local", min_length=1, max_length=64)
