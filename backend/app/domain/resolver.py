"""Catalog Resolver: AnalysisPlan -> ResolvedPlan (deterministic)."""

from __future__ import annotations

from app.core.errors import ClarificationNeeded
from app.domain.catalog import SemanticCatalog, get_catalog
from app.domain.plan import AnalysisPlan, ResolvedPlan, ResolvedRule
from app.domain.rules import RULE_VERSION, bucket_order, rule_by_bucket


class CatalogResolver:
    def __init__(self, catalog: SemanticCatalog | None = None) -> None:
        self.catalog = catalog or get_catalog()

    def resolve(self, plan: AnalysisPlan, *, rule_version: str = RULE_VERSION) -> ResolvedPlan:
        known_metrics = {metric.metric_id for metric in self.catalog.metrics()}
        unknown_metrics = [metric for metric in plan.required_metrics if metric not in known_metrics]
        if unknown_metrics:
            raise ClarificationNeeded(
                f"计划引用了未知指标：{', '.join(unknown_metrics)}。请确认要使用哪些口径。"
            )
        unknown_buckets = [
            bucket for bucket in plan.required_buckets if bucket not in bucket_order()
        ]
        if unknown_buckets:
            raise ClarificationNeeded(
                f"计划引用了未知差异类型：{', '.join(unknown_buckets)}。"
            )
        if plan.currency != self.catalog.currency:
            raise ClarificationNeeded(f"MVP 只支持 {self.catalog.currency} 对账。")

        metric_ids = list(dict.fromkeys(plan.required_metrics))
        table_ids: list[str] = []
        for metric_id in metric_ids:
            metric = self.catalog.metric(metric_id)
            if metric.table_id and metric.table_id not in table_ids:
                table_ids.append(metric.table_id)
        for required in ("dim_calendar", "finance_ledger", "orders"):
            if required not in table_ids:
                table_ids.append(required)

        rules = [
            ResolvedRule(
                bucket=rule.bucket,
                priority=rule.priority,
                owner=rule.owner,
                sign_rule=rule.sign_rule,
            )
            for rule in rule_by_bucket(rule_version).values()
        ]
        restricted = [f"{table}.{column}" for table, column in sorted(self.catalog.pii_columns())]
        return ResolvedPlan(
            plan=plan,
            metric_ids=metric_ids,
            table_ids=table_ids,
            rule_version=rule_version,
            rules=rules,
            restricted_columns=restricted,
        )
