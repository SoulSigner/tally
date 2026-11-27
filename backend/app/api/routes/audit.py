"""Audit query endpoint (admin / platform:audit only)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, require_scope
from app.api.schemas import AuditEventPayload, AuditListResponse
from app.core.errors import ForbiddenError
from app.services.audit import AuditService

router = APIRouter(tags=["audit"])


@router.get("/audit", response_model=AuditListResponse)
def list_audit(
    user: Annotated[CurrentUser, Depends(require_scope("platform:audit"))],
    tenant_id: Annotated[str | None, Query(max_length=64)] = None,
    run_id: Annotated[str | None, Query(max_length=64)] = None,
    decision: Annotated[str | None, Query(max_length=32)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    since: Annotated[datetime | None, Query(alias="from")] = None,
    until: Annotated[datetime | None, Query(alias="to")] = None,
    before_id: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditListResponse:
    if tenant_id is not None and tenant_id != user.tenant_id:
        # A tenant admin must not read another tenant's audit trail. A future
        # platform-wide role would need its own scope and endpoint.
        raise ForbiddenError("cross-tenant audit access is not allowed")
    events = AuditService().list(
        tenant_id=user.tenant_id,
        run_id=run_id,
        decision=decision,
        action=action,
        since=since,
        until=until,
        before_id=before_id,
        limit=limit,
    )
    return AuditListResponse(
        events=[
            AuditEventPayload(
                id=event.id,
                tenant_id=event.tenant_id,
                actor_id=event.actor_id,
                run_id=event.run_id,
                action=event.action,
                resource=event.resource,
                decision=event.decision,
                detail=event.detail,
                created_at=event.created_at,
                prev_hash=event.prev_hash,
                entry_hash=event.entry_hash,
            )
            for event in events
        ],
        next_before_id=events[-1].id if events else None,
    )
