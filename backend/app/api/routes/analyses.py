"""Analysis run endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import CurrentUser, get_run_service, require_role
from app.api.schemas import (
    ClaimPayload,
    CreateRunRequest,
    CreateRunResponse,
    DrilldownPayload,
    DrilldownRow,
    EventPayload,
    EventsResponse,
    EvidenceResponse,
    ReportResponse,
    RunDetailResponse,
    RunLinks,
    RunListResponse,
    RunSummary,
)
from app.core.errors import EvidenceNotFound, RateLimited, ReportNotReady
from app.core.rate_limit import get_create_limiter
from app.domain.channels import dimension_for, dimension_label
from app.services.audit import AuditService
from app.services.auth import AuthUser
from app.services.evidence import ClaimService, EvidenceService, ReportService
from app.services.runs import RunEventRecord, RunRecord, RunService

router = APIRouter(prefix="/analyses", tags=["analyses"])


def _auth_user(user: CurrentUser) -> AuthUser:
    return AuthUser(id=user.id, tenant_id=user.tenant_id, email="", role=user.role)


def _links(run_id: str) -> RunLinks:
    return RunLinks(
        self=f"/api/v1/analyses/{run_id}", events=f"/api/v1/analyses/{run_id}/events"
    )


def _summary(run: RunRecord) -> RunSummary:
    return RunSummary(
        id=run.id,
        status=run.status,
        current_stage=run.current_stage,
        last_completed_stage=run.last_completed_stage,
        question=run.question,
        period=run.period,
        locale=run.locale,
        attempt=run.attempt,
        snapshot_id=run.snapshot_id,
        rule_version=run.rule_version,
        data_version=run.data_version,
        error_code=run.error_code,
        error_message=run.error_message,
        parent_run_id=run.parent_run_id,
        is_demo=run.is_demo,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def _event(event: RunEventRecord) -> EventPayload:
    return EventPayload(
        seq=event.seq,
        stage=event.stage,
        event_type=event.event_type,
        status=event.status,
        duration_ms=event.duration_ms,
        payload=event.payload,
        created_at=event.created_at,
    )


def _claim(claim: dict[str, Any]) -> ClaimPayload:
    return ClaimPayload(
        claim_key=str(claim["claim_key"]),
        text=str(claim["text"]),
        value_cents=claim.get("value_cents"),
        unit=claim.get("unit"),
        bucket=claim.get("bucket"),
        query_id=claim.get("query_id"),
        evidence_hash=claim.get("evidence_hash"),
        verified=bool(claim.get("verified")),
    )


@router.post(
    "",
    response_model=CreateRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_run(
    payload: CreateRunRequest,
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> CreateRunResponse:
    decision = get_create_limiter().hit(f"user:{user.id}")
    if not decision.allowed:
        AuditService().record(
            tenant_id=user.tenant_id,
            actor_id=user.id,
            action="security.rate_limited",
            resource="analyses",
            decision="DENY",
            detail={"scope": "analysis.create"},
        )
        raise RateLimited(retry_after_seconds=decision.retry_after_seconds)
    run = service.create_run(
        user=_auth_user(user),
        question=payload.question,
        period=payload.period,
        locale=payload.locale,
        parent_run_id=payload.parent_run_id,
        clarification=payload.clarification,
        idempotency_key=idempotency_key,
    )
    return CreateRunResponse(run_id=run.id, status=run.status, links=_links(run.id))


def _drilldown(evidence_rows: list[dict[str, Any]]) -> DrilldownPayload | None:
    """Publish the drilldown split already stored as evidence.

    The evidence row does not store the dimension, so it is inferred from the
    dimension value prefix (`ch-`, `r-`, `cat-`, `seg-`); unknown prefixes fall
    back to channel labelling.
    """
    rows = next(
        (
            item["result"]
            for item in evidence_rows
            if item.get("query_key") == "drill_channel"
            and isinstance(item.get("result"), list)
        ),
        None,
    )
    if not rows:
        return None
    total = sum(int(row["gross_bookings_cents"]) for row in rows)
    dimension = dimension_for(str(rows[0]["dimension_value"]))
    payload: list[DrilldownRow] = []
    for row in rows:
        amount = int(row["gross_bookings_cents"])
        key = str(row["dimension_value"])
        payload.append(
            DrilldownRow(
                key=key,
                label=dimension_label(dimension, key),
                gross_bookings_cents=amount,
                order_count=int(row.get("order_count") or 0),
                share_basis_points=round(amount * 10_000 / total) if total else 0,
            )
        )
    return DrilldownPayload(dimension=dimension, rows=payload)


@router.get("", response_model=RunListResponse)
def list_runs(
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_created_at: Annotated[datetime | None, Query()] = None,
    before_id: Annotated[str | None, Query(max_length=64)] = None,
) -> RunListResponse:
    runs = service.list_runs(
        _auth_user(user),
        limit=limit,
        before_created_at=before_created_at,
        before_id=before_id,
    )
    last = runs[-1] if len(runs) == limit else None
    return RunListResponse(
        runs=[_summary(run) for run in runs],
        next_before_created_at=last.created_at if last else None,
        next_before_id=last.id if last else None,
    )


@router.get("/{run_id}", response_model=RunDetailResponse)
def get_run(
    run_id: str,
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
) -> RunDetailResponse:
    run = service.get_run(_auth_user(user), run_id)
    events = service.events(run_id)
    claims = ClaimService().load(run_id)
    report = ReportService().load(run_id)
    evidence_rows = EvidenceService().load(run_id)
    structured = (report or {}).get("structured") or {}
    return RunDetailResponse(
        run=_summary(run),
        events=[_event(event) for event in events],
        claims=[_claim(claim) for claim in claims],
        kpis=structured.get("kpis"),
        bridge=structured.get("bridge"),
        verification=structured.get("verification"),
        report_url=f"/api/v1/analyses/{run_id}/report" if report else None,
        drilldown=_drilldown(evidence_rows),
        links=_links(run.id),
    )


@router.get("/{run_id}/events", response_model=EventsResponse)
def list_events(
    run_id: str,
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
    after_seq: Annotated[int, Query(ge=0)] = 0,
) -> EventsResponse:
    events = service.list_events(_auth_user(user), run_id, after_seq=after_seq)
    return EventsResponse(events=[_event(event) for event in events], links=_links(run_id))


@router.get("/{run_id}/report", response_model=ReportResponse)
def get_report(
    run_id: str,
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
) -> ReportResponse:
    run = service.get_run(_auth_user(user), run_id)
    report = ReportService().load(run_id)
    if report is None or run.status != "COMPLETED":
        raise ReportNotReady()
    AuditService().record(
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="report.read",
        resource=f"run:{run_id}",
        decision="ALLOW",
        run_id=run_id,
    )
    structured = report["structured"]
    return ReportResponse(
        run_id=run.id,
        markdown=report["markdown"],
        structured=structured,
        claim_refs=list(structured.get("claim_keys") or []),
        rule_version=structured.get("rule_version"),
        snapshot_id=structured.get("snapshot_id"),
    )


@router.get("/{run_id}/evidence/{query_key}", response_model=EvidenceResponse)
def get_evidence(
    run_id: str,
    query_key: str,
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
) -> EvidenceResponse:
    service.get_run(_auth_user(user), run_id)
    detail = EvidenceService().load_detail(run_id, query_key)
    if detail is None:
        raise EvidenceNotFound()
    return EvidenceResponse(
        query_key=detail["query_key"],
        purpose=detail["purpose"],
        sql=detail["sql"],
        params=detail["params"],
        sql_hash=detail["sql_hash"],
        result=detail["result"],
        result_hash=detail["result_hash"],
        snapshot_id=detail["snapshot_id"],
        cost_estimate=detail["cost_estimate"],
        latency_ms=detail["latency_ms"],
        row_count=detail["row_count"],
    )
