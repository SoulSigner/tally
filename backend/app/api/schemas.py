"""Request/response schemas for the public API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["analyst", "admin"] | None = None


class RegisterRequest(BaseModel):
    """Self-registration uses the same credentials as login, without a role."""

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
    is_demo: bool = False
    created_at: datetime
    updated_at: datetime


class RunListResponse(BaseModel):
    runs: list[RunSummary] = Field(default_factory=list)
    next_before_created_at: datetime | None = None
    next_before_id: str | None = None


class EventPayload(BaseModel):
    seq: int
    stage: str
    event_type: str
    status: str
    duration_ms: int | None
    payload: dict[str, Any]
    created_at: datetime


class EventsResponse(BaseModel):
    events: list[EventPayload]
    links: RunLinks


class HealthResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: str
    alembic_version: str | None = None

class DrilldownRow(BaseModel):
    key: str
    label: str
    gross_bookings_cents: int
    order_count: int
    share_basis_points: int


class DrilldownPayload(BaseModel):
    dimension: str
    rows: list[DrilldownRow] = Field(default_factory=list)


class ClaimPayload(BaseModel):
    claim_key: str
    text: str
    value_cents: int | None = None
    unit: str | None = None
    bucket: str | None = None
    query_id: str | None = None
    evidence_hash: str | None = None
    verified: bool = False


class RunDetailResponse(BaseModel):
    run: RunSummary
    events: list[EventPayload]
    claims: list[ClaimPayload] = Field(default_factory=list)
    kpis: dict[str, int] | None = None
    bridge: list[dict[str, Any]] | None = None
    verification: dict[str, Any] | None = None
    report_url: str | None = None
    drilldown: DrilldownPayload | None = None
    links: RunLinks


class ReportResponse(BaseModel):
    run_id: str
    markdown: str
    structured: dict[str, Any]
    claim_refs: list[str] = Field(default_factory=list)
    rule_version: str | None = None
    snapshot_id: str | None = None


class EvidenceResponse(BaseModel):
    query_key: str
    purpose: str
    sql: str
    params: dict[str, Any]
    sql_hash: str
    result: list[dict[str, Any]]
    result_hash: str
    snapshot_id: str
    cost_estimate: float | None = None
    latency_ms: int | None = None
    row_count: int | None = None


class MetricPayload(BaseModel):
    metric_id: str
    name_zh: str
    description: str
    period_strategy: str


class BucketPayload(BaseModel):
    bucket: str
    label: str
    owner: str
    priority: int
    sign_rule: str


class CatalogResponse(BaseModel):
    currency: str
    rule_version: str
    supported_periods: list[str]
    metrics: list[MetricPayload]
    buckets: list[BucketPayload]

class AuditEventPayload(BaseModel):
    id: int
    tenant_id: str
    actor_id: str | None = None
    run_id: str | None = None
    action: str
    resource: str | None = None
    decision: str
    detail: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    prev_hash: str | None = None
    entry_hash: str | None = None


class AuditListResponse(BaseModel):
    events: list[AuditEventPayload]
    next_before_id: int | None = None

class EvalStandardSummary(BaseModel):
    total: int | None = None
    passed: int | None = None


class EvalAttackSummary(BaseModel):
    total: int | None = None
    intercepted: int | None = None
    cases: list[dict[str, Any]] = Field(default_factory=list)


class EvalSummaryResponse(BaseModel):
    available: bool
    generated_at: str | None = None
    provider: str | None = None
    dataset: dict[str, Any] | None = None
    metrics: dict[str, float | int] | None = None
    standard: EvalStandardSummary | None = None
    attacks: EvalAttackSummary | None = None
    false_positives: list[dict[str, Any]] = Field(default_factory=list)
    failures: list[dict[str, Any]] = Field(default_factory=list)


class OpsMetricsResponse(BaseModel):
    generated_at: str
    queued: int
    delayed: int
    oldest_queued_age_s: float
    runs_by_status: dict[str, int]
    stage_latency_ms: dict[str, float | int]
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    fallback_rate: float
    workers: list[dict[str, Any]] = Field(default_factory=list)
    reaper: dict[str, Any] | None = None
    audit_chain_ok: bool
