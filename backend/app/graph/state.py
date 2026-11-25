"""Typed LangGraph state for one analysis run.

Only small structured artefacts live here; full results stay in
`platform.query_evidence` and are reloaded by query_key. That keeps the state
reconstructible after a worker crash.
"""

from __future__ import annotations

from typing import Any, TypedDict


class AnalysisState(TypedDict, total=False):
    run_id: str
    tenant_id: str
    user_id: str
    question: str
    period: str
    locale: str
    rule_version: str | None
    snapshot_id: str | None
    request_id: str | None
    status: str
    last_completed_stage: str | None
    plan: dict[str, Any] | None
    plan_meta: dict[str, Any] | None
    resolved_plan: dict[str, Any] | None
    query_specs: list[dict[str, Any]]
    compiled: list[dict[str, Any]]
    policies: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    bridge: dict[str, Any] | None
    verification: dict[str, Any] | None
    report: dict[str, Any] | None
    report_meta: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
