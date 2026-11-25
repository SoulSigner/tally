"""Evaluation summary endpoint (admin / platform:eval only)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, require_scope
from app.api.schemas import EvalSummaryResponse
from app.services.eval import EvalService

router = APIRouter(prefix="/eval", tags=["eval"])


@router.get("/summary", response_model=EvalSummaryResponse)
def eval_summary(
    user: Annotated[CurrentUser, Depends(require_scope("platform:eval"))],
) -> EvalSummaryResponse:
    summary = EvalService().summary()
    if summary is None:
        return EvalSummaryResponse(available=False)
    return EvalSummaryResponse(
        available=True,
        generated_at=summary["generated_at"],
        provider=summary["provider"],
        dataset=summary["dataset"],
        metrics=summary["metrics"],
        standard=summary["standard"],
        attacks=summary["attacks"],
        false_positives=summary["false_positives"],
        failures=summary["failures"],
    )
