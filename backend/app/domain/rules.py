"""Reconciliation rule registry (rule version v1.3).

The five buckets must stay mutually exclusive and additive. That property comes
from a single ordered registry: the generator, oracle, compiler, analyst,
verifier and report all read bucket names, priority and sign semantics from
here, so a rule change cannot silently drift between components.

Round 1 (`timing`) removes whole orders from the current period; every later
round only looks at the remaining orders, and `rounding` is the final catch-all.
"""

from __future__ import annotations

from dataclasses import dataclass

RULE_VERSION = "v1.3"

BUCKET_TIMING = "timing"
BUCKET_DUPLICATE = "duplicate"
BUCKET_REFUND = "refund"
BUCKET_FEE = "fee"
BUCKET_ROUNDING = "rounding"

BUCKET_LABELS: dict[str, str] = {
    BUCKET_TIMING: "时间性差异",
    BUCKET_DUPLICATE: "重复结算",
    BUCKET_REFUND: "退款确认差异",
    BUCKET_FEE: "手续费净额",
    BUCKET_ROUNDING: "尾差",
}


@dataclass(frozen=True, slots=True)
class ReconciliationRule:
    id: str
    version: str
    bucket: str
    priority: int
    definition: str
    sign_rule: str
    owner: str
    active: bool = True


RECONCILIATION_RULES: tuple[ReconciliationRule, ...] = (
    ReconciliationRule(
        id="R-TIMING",
        version=RULE_VERSION,
        bucket=BUCKET_TIMING,
        priority=1,
        definition=(
            "目标月创建、但支付时间晚于业务 cutoff（Asia/Shanghai 月末最后时刻）的订单，"
            "财务确认收入计入下一期间；顺序桥第一步整笔扣除，后续 bucket 不再计算这些订单。"
        ),
        sign_rule="negative",
        owner="财务运营",
    ),
    ReconciliationRule(
        id="R-DUPLICATE",
        version=RULE_VERSION,
        bucket=BUCKET_DUPLICATE,
        priority=2,
        definition=(
            "同一结算批次被重复处理，导致退款/手续费被重复扣减；只计算首次之外的重复 ledger "
            "entry，同一 (order_id, entry_type, source_batch_id) 的第 2 条及以后计为重复。"
        ),
        sign_rule="negative",
        owner="数据工程",
    ),
    ReconciliationRule(
        id="R-REFUND",
        version=RULE_VERSION,
        bucket=BUCKET_REFUND,
        priority=3,
        definition=(
            "订单系统按支付全额计入成交额，财务按扣除退款后的净额确认收入；"
            "只计算剩余订单中已在目标期间入账的退款。"
        ),
        sign_rule="negative",
        owner="支付运营",
    ),
    ReconciliationRule(
        id="R-FEE",
        version=RULE_VERSION,
        bucket=BUCKET_FEE,
        priority=4,
        definition=(
            "财务按扣除支付手续费后的净额入账，订单系统记全额；"
            "只计算剩余订单已结算且非重复的手续费。"
        ),
        sign_rule="negative",
        owner="财务运营",
    ),
    ReconciliationRule(
        id="R-ROUNDING",
        version=RULE_VERSION,
        bucket=BUCKET_ROUNDING,
        priority=5,
        definition=("分摊、汇率或四舍五入产生的尾差；作为最后兜底 bucket，符号可正可负。"),
        sign_rule="signed",
        owner="财务运营",
    ),
)

_RULES_BY_VERSION: dict[str, tuple[ReconciliationRule, ...]] = {
    RULE_VERSION: RECONCILIATION_RULES
}


def ordered_rules(version: str = RULE_VERSION) -> tuple[ReconciliationRule, ...]:
    """Return the rules of one version ordered by the sequential-bridge priority."""
    return tuple(sorted(_RULES_BY_VERSION[version], key=lambda rule: rule.priority))


def bucket_order(version: str = RULE_VERSION) -> tuple[str, ...]:
    """Return bucket names in bridge order."""
    return tuple(rule.bucket for rule in ordered_rules(version))


def rule_by_bucket(version: str = RULE_VERSION) -> dict[str, ReconciliationRule]:
    """Index the rules of one version by bucket name."""
    return {rule.bucket: rule for rule in ordered_rules(version)}
