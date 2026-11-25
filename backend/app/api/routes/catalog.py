"""Semantic catalogue endpoints used by the governance page."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, get_current_user
from app.api.schemas import BucketPayload, CatalogResponse, MetricPayload
from app.domain.catalog import get_catalog
from app.domain.rules import BUCKET_LABELS, RULE_VERSION, bucket_order, rule_by_bucket

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/metrics", response_model=CatalogResponse)
def list_metrics(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CatalogResponse:
    catalog = get_catalog()
    rules = rule_by_bucket(RULE_VERSION)
    return CatalogResponse(
        currency=catalog.currency,
        rule_version=RULE_VERSION,
        supported_periods=list(catalog.supported_periods),
        metrics=[
            MetricPayload(
                metric_id=metric.metric_id,
                name_zh=metric.name_zh,
                description=metric.description,
                period_strategy=metric.period_strategy,
            )
            for metric in catalog.metrics()
        ],
        buckets=[
            BucketPayload(
                bucket=bucket,
                label=BUCKET_LABELS[bucket],
                owner=rules[bucket].owner,
                priority=rules[bucket].priority,
                sign_rule=rules[bucket].sign_rule,
            )
            for bucket in bucket_order()
        ],
    )
