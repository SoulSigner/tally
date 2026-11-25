"""Analysis run endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import CurrentUser, get_run_service, require_role
from app.api.schemas import (
    CreateRunRequest,
    CreateRunResponse,
    EventPayload,
    EventsResponse,
    RunDetailResponse,
    RunLinks,
    RunSummary,
)
from app.services.auth import AuthUser
from app.services.runs import RunEventRecord, RunRecord, RunService

router = APIRouter(prefix="/analyses", tags=["analyses"])


def _auth_user(user: CurrentUser) -> AuthUser:
    return AuthUser(id=user.id, tenant_id=user.tenant_id, email="", role=user.role)


def _links(run_id: str) -> RunLinks:
    return RunLinks(self=f"/api/v1/analyses/{run_id}", events=f"/api/v1/analyses/{run_id}/events")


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


@router.get("/{run_id}", response_model=RunDetailResponse)
def get_run(
    run_id: str,
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
) -> RunDetailResponse:
    run = service.get_run(_auth_user(user), run_id)
    events = service.events(run_id)
    return RunDetailResponse(
        run=_summary(run), events=[_event(event) for event in events], links=_links(run.id)
    )


@router.get("/{run_id}/events", response_model=EventsResponse)
def list_events(
    run_id: str,
    user: Annotated[CurrentUser, Depends(require_role("analyst", "admin"))],
    service: Annotated[RunService, Depends(get_run_service)],
    after_seq: Annotated[int, Query(ge=0)] = 0,
) -> EventsResponse:
    events = service.list_events(_auth_user(user), run_id, after_seq=after_seq)
    return EventsResponse(
        events=[_event(event) for event in events], links=_links(run_id)
    )
