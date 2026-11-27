"""Read-only operations metrics (admin / platform:ops only)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, require_scope
from app.api.schemas import OpsMetricsResponse
from app.services.ops import OpsMetricsService

router = APIRouter(prefix="/ops", tags=["ops"])

SERVICE = OpsMetricsService()


@router.get("/metrics", response_model=OpsMetricsResponse)
def ops_metrics(
    user: Annotated[CurrentUser, Depends(require_scope("platform:ops"))],
) -> OpsMetricsResponse:
    return OpsMetricsResponse(**SERVICE.snapshot(user.tenant_id))
