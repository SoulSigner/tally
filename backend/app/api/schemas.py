"""Request/response schemas for the public API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class UserPayload(BaseModel):
    id: str
    email: str
    role: str
    tenant_id: str
    scopes: list[str]


class TenantPayload(BaseModel):
    id: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPayload
    tenant: TenantPayload


class LogoutResponse(BaseModel):
    status: str = "ok"


class CreateRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    period: str | None = Field(default=None, pattern=PERIOD_PATTERN)
    locale: str = Field(default="zh-CN", min_length=2, max_length=16)
    parent_run_id: str | None = Field(default=None, max_length=64)
    clarification: str | None = Field(default=None, max_length=2000)


class RunLinks(BaseModel):
    self: str
    events: str


class CreateRunResponse(BaseModel):
    run_id: str
    status: str
    links: RunLinks


class RunSummary(BaseModel):
    id: str
    status: str
    current_stage: str | None
    last_completed_stage: str | None
    question: str
    period: str | None
    locale: str
    attempt: int
    snapshot_id: str | None
    rule_version: str | None
    data_version: str | None
    error_code: str | None
    error_message: str | None
    parent_run_id: str | None
    created_at: datetime
    updated_at: datetime


class EventPayload(BaseModel):
    seq: int
    stage: str
    event_type: str
    status: str
    duration_ms: int | None
    payload: dict[str, Any]
    created_at: datetime


class RunDetailResponse(BaseModel):
    run: RunSummary
    events: list[EventPayload]
    links: RunLinks


class EventsResponse(BaseModel):
    events: list[EventPayload]
    links: RunLinks


class HealthResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: str
    alembic_version: str | None = None
