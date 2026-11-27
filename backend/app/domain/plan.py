"""Structured contracts for planning and grounding."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.queryspec import QuerySpec


class AnalysisPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_type: Literal["reconciliation"]
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    currency: Literal["CNY"]
    objective: str = Field(min_length=1, max_length=500)
    required_metrics: list[str] = Field(default_factory=list, max_length=10)
    required_dimensions: list[str] = Field(default_factory=list, max_length=10)
    required_buckets: list[str] = Field(default_factory=list, max_length=10)
    clarification_needed: bool = False
    clarification_question: str | None = Field(default=None, max_length=500)


class ResolvedRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bucket: str
    priority: int
    owner: str
    sign_rule: str


class ResolvedPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: AnalysisPlan
    metric_ids: list[str]
    table_ids: list[str]
    rule_version: str
    rules: list[ResolvedRule]
    restricted_columns: list[str] = Field(default_factory=list)


class PlanWithSpecs(BaseModel):
    """One-call output: the plan and the query specs it implies."""

    model_config = ConfigDict(extra="forbid")

    plan: AnalysisPlan
    specs: list[QuerySpec] = Field(default_factory=list, max_length=10)
