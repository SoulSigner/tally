"""QuerySpec: the structured, tenant-free query intent produced by the LLM.

A QuerySpec never contains SQL, table names or a tenant. The compiler maps the
allowlisted enums below to catalogue identifiers and injects `tenant_id` from
the trusted ExecutionContext.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

GroupByField = Literal["bucket", "channel", "region", "category", "segment", "period"]
FilterField = Literal["channel_id", "region_id", "category_id", "segment", "status", "bucket"]
BucketName = Literal["timing", "duplicate", "refund", "fee", "rounding"]
Intent = Literal["control_totals", "difference_bridge", "drilldown", "samples"]

BUCKET_NAMES: tuple[str, ...] = ("timing", "duplicate", "refund", "fee", "rounding")
MAX_FILTER_VALUES = 20


class QuerySpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query_key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    intent: Intent
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    group_by: list[GroupByField] = Field(default_factory=list, max_length=2)
    filters: dict[FilterField, str | list[str]] = Field(default_factory=dict)
    limit: int = Field(default=100, ge=1, le=1000)
    expected_grain: str = Field(default="one_row", min_length=1, max_length=64)

    @field_validator("group_by")
    @classmethod
    def _group_by_is_unique(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("group_by must not contain duplicates")
        return value

    @field_validator("filters")
    @classmethod
    def _filter_values_are_sane(
        cls, value: dict[str, str | list[str]]
    ) -> dict[str, str | list[str]]:
        for key, item in value.items():
            if isinstance(item, list):
                if not item:
                    raise ValueError(f"filter {key!r} must not be an empty list")
                if len(item) > MAX_FILTER_VALUES:
                    raise ValueError(
                        f"filter {key!r} accepts at most {MAX_FILTER_VALUES} values"
                    )
                if any(not isinstance(entry, str) or not entry.strip() for entry in item):
                    raise ValueError(f"filter {key!r} values must be non-empty strings")
            elif not isinstance(item, str) or not item.strip():
                raise ValueError(f"filter {key!r} must be a non-empty string or list")
        return value

    @model_validator(mode="after")
    def _shape_matches_intent(self) -> QuerySpec:
        if self.intent in ("control_totals", "difference_bridge"):
            if self.group_by:
                raise ValueError(f"{self.intent} does not accept group_by")
            if self.filters:
                raise ValueError(f"{self.intent} does not accept filters")
        elif self.intent == "drilldown":
            if len(self.group_by) != 1:
                raise ValueError("drilldown requires exactly one group_by field")
            if "bucket" in self.filters:
                raise ValueError("drilldown does not accept a bucket filter")
        elif self.intent == "samples":
            if self.group_by:
                raise ValueError("samples does not accept group_by")
            bucket = self.filters.get("bucket")
            if not isinstance(bucket, str) or bucket not in BUCKET_NAMES:
                raise ValueError("samples requires a bucket filter with a known bucket")
            unsupported = set(self.filters) - {"bucket"}
            if unsupported:
                raise ValueError(f"samples does not accept filters: {sorted(unsupported)}")
        return self
