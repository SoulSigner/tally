"""Deterministic synthetic dataset for Tally.

The generator builds both tenants, dimensions, 12 months of orders/payments/
refunds/settlements and the finance ledger that reconciles to them. It is pure
Python: no database, no clock reads, no external randomness beyond the fixed
seed. The October demo month is constructed so that the five-bucket bridge lands
exactly on the documented numbers, and every other month is built with the same
ledger invariants so the oracle never sees an unexplained residual.

Ledger invariant per non-timing order:

    ledger = gross - refund - fee (+/- rounding adjustment) - duplicated entries

The generator writes those rows; it never writes "the answer". Standard answers
are produced independently by `app/scripts/build_golden.py`.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from app.domain.channels import CHANNEL_LABELS
from app.domain.rules import RECONCILIATION_RULES
from app.seed.targets import (
    BUSINESS_CUTOFF,
    CALENDAR_END,
    CALENDAR_START,
    CURRENCY,
    DATA_END,
    DATA_START,
    DATA_VERSION,
    DEMO_CUSTOMER_COUNT,
    DEMO_MONTHLY_ORDER_COUNTS,
    DEMO_TENANT_ID,
    DEMO_TENANT_NAME,
    FEE_RATE_BASIS_POINTS,
    GLOBEX_CUSTOMER_COUNT,
    GLOBEX_MONTHLY_ORDER_COUNTS,
    ISOLATION_TENANT_ID,
    ISOLATION_TENANT_NAME,
    MAX_ORDER_CENTS,
    MIN_ORDER_CENTS,
    RULE_VERSION,
    SEED,
    SPILLOVER_PERIOD,
    TARGET_DUPLICATE_CENTS,
    TARGET_DUPLICATE_ORDER_COUNT,
    TARGET_FEE_CENTS,
    TARGET_GROSS_BOOKINGS_CENTS,
    TARGET_PARTIAL_REFUND_ORDER_COUNT,
    TARGET_PERIOD,
    TARGET_REFUND_CENTS,
    TARGET_ROUNDING_CENTS,
    TARGET_ROUNDING_ORDER_COUNT,
    TARGET_TIMING_CENTS,
    TARGET_TIMING_ORDER_COUNT,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")

REGIONS: tuple[tuple[str, str], ...] = (
    ("r-east", "华东"),
    ("r-south", "华南"),
    ("r-north", "华北"),
    ("r-southwest", "西南"),
    ("r-central", "华中"),
    ("r-northeast", "东北"),
)

CHANNELS: tuple[tuple[str, str, str, float], ...] = (
    ("ch-tmall", CHANNEL_LABELS["ch-tmall"], "marketplace", 0.30),
    ("ch-jd", CHANNEL_LABELS["ch-jd"], "marketplace", 0.25),
    ("ch-douyin", CHANNEL_LABELS["ch-douyin"], "social", 0.20),
    ("ch-wechat", CHANNEL_LABELS["ch-wechat"], "direct", 0.15),
    ("ch-store", CHANNEL_LABELS["ch-store"], "offline", 0.10),
)

CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("cat-digital", "数码家电", "电商事业部"),
    ("cat-home", "家居生活", "电商事业部"),
    ("cat-beauty", "美妆个护", "品牌事业部"),
    ("cat-food", "食品饮料", "快消事业部"),
    ("cat-apparel", "服饰鞋包", "品牌事业部"),
    ("cat-baby", "母婴玩具", "快消事业部"),
)

PRODUCT_NAMES: dict[str, tuple[str, ...]] = {
    "cat-digital": ("智能手表", "无线降噪耳机", "便携投影仪", "扫地机器人", "机械键盘", "显示器"),
    "cat-home": ("记忆棉枕头", "香薰加湿器", "收纳整理箱", "北欧风台灯", "陶瓷餐具套装", "羊毛地毯"),
    "cat-beauty": ("氨基酸洁面", "保湿精华液", "防晒乳", "口红礼盒", "修护面膜", "香水小样"),
    "cat-food": ("坚果礼盒", "精品挂耳咖啡", "低糖燕麦片", "进口橄榄油", "气泡水整箱", "冻干水果"),
    "cat-apparel": ("基础款卫衣", "轻薄羽绒服", "通勤衬衫", "运动跑鞋", "真丝围巾", "牛仔外套"),
    "cat-baby": ("婴儿推车", "益智积木", "儿童安全座椅", "恒温睡袋", "早教故事机", "儿童保温杯"),
}

SEGMENTS: tuple[tuple[str, float], ...] = (
    ("个人", 0.55),
    ("SMB", 0.20),
    ("企业", 0.17),
    ("大客户", 0.08),
)

PAYMENT_METHODS: tuple[tuple[str, float], ...] = (
    ("card", 0.42),
    ("wallet", 0.43),
    ("bank", 0.15),
)

REFUND_REASONS = ("七天无理由退货", "商品质量问题", "重复下单", "客户取消", "价格保护")

SURNAMES = ("王", "李", "张", "刘", "陈", "杨", "赵", "黄", "周", "吴", "徐", "孙", "胡", "朱", "高")
GIVEN_NAMES = ("伟", "芳", "娜", "敏", "静", "磊", "洋", "勇", "艳", "杰", "涛", "明", "超", "秀英", "霞")


@dataclass(frozen=True, slots=True)
class TenantRow:
    tenant_id: str
    name: str


@dataclass(frozen=True, slots=True)
class CalendarRow:
    calendar_date: date
    period: str
    is_business_day: bool


@dataclass(frozen=True, slots=True)
class OrderRow:
    id: int
    tenant_id: str
    order_no: str
    customer_id: int
    region_id: str
    channel_id: str
    product_id: str
    order_ts: datetime
    currency: str
    gross_amount_cents: int
    status: str


@dataclass(frozen=True, slots=True)
class PaymentRow:
    id: int
    tenant_id: str
    order_id: int
    payment_no: str
    paid_ts: datetime
    amount_cents: int
    method: str
    status: str


@dataclass(frozen=True, slots=True)
class RefundRow:
    id: int
    tenant_id: str
    payment_id: int
    refund_no: str
    refund_ts: datetime
    amount_cents: int
    reason: str
    status: str


@dataclass(frozen=True, slots=True)
class SettlementRow:
    id: int
    tenant_id: str
    payment_id: int
    batch_id: str
    settled_ts: datetime
    gross_cents: int
    fee_cents: int
    net_cents: int


@dataclass(frozen=True, slots=True)
class LedgerRow:
    id: int
    tenant_id: str
    order_id: int
    entry_type: str
    recognized_period: str
    recognized_ts: datetime
    amount_cents: int
    rule_version: str
    source_batch_id: str | None


@dataclass(frozen=True, slots=True)
class RuleRow:
    id: str
    version: str
    bucket: str
    priority: int
    definition: str
    sign_rule: str
    owner: str
    active: bool


@dataclass(frozen=True, slots=True)
class UserRow:
    id: str
    tenant_id: str
    email: str
    role: str


@dataclass
class SeedDataset:
    tenants: list[TenantRow] = field(default_factory=list)
    regions: list[tuple[str, str, str]] = field(default_factory=list)
    channels: list[tuple[str, str, str, str]] = field(default_factory=list)
    categories: list[tuple[str, str, str, str]] = field(default_factory=list)
    products: list[tuple[str, str, str, str, str, int]] = field(default_factory=list)
    customers: list[tuple[str, int, str, str, str, str, str, datetime]] = field(
        default_factory=list
    )
    calendar: list[CalendarRow] = field(default_factory=list)
    orders: list[OrderRow] = field(default_factory=list)
    payments: list[PaymentRow] = field(default_factory=list)
    refunds: list[RefundRow] = field(default_factory=list)
    settlements: list[SettlementRow] = field(default_factory=list)
    ledger: list[LedgerRow] = field(default_factory=list)
    rules: list[RuleRow] = field(default_factory=list)
    users: list[UserRow] = field(default_factory=list)
    app_meta: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _TenantPlan:
    tenant_id: str
    name: str
    monthly_counts: dict[str, int]
    customer_count: int
    is_demo: bool


@dataclass
class _Counters:
    order: int = 0
    payment: int = 0
    refund: int = 0
    settlement: int = 0
    ledger: int = 0

    def next_order(self) -> int:
        self.order += 1
        return self.order

    def next_payment(self) -> int:
        self.payment += 1
        return self.payment

    def next_refund(self) -> int:
        self.refund += 1
        return self.refund

    def next_settlement(self) -> int:
        self.settlement += 1
        return self.settlement

    def next_ledger(self) -> int:
        self.ledger += 1
        return self.ledger


@dataclass(frozen=True, slots=True)
class _Customer:
    customer_id: int
    region_id: str


def _rng(seed: int, *parts: object) -> random.Random:
    digest = hashlib.sha256(":".join([str(seed), *map(str, parts)]).encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _weighted_choice(rng: random.Random, options: tuple[tuple[str, float], ...]) -> str:
    threshold = rng.random()
    cumulative = 0.0
    for value, weight in options:
        cumulative += weight
        if threshold <= cumulative:
            return value
    return options[-1][0]


def allocate_cents(total: int, weights: list[int]) -> list[int]:
    """Split ``total`` cents proportionally to ``weights`` with an exact sum.

    Deterministic remainder distribution (largest fractional part first, then
    index order) keeps the result reproducible across runs and platforms.
    """
    if not weights:
        raise ValueError("weights must not be empty")
    if total < 0:
        raise ValueError("total must not be negative")
    safe_weights = [max(1, int(weight)) for weight in weights]
    weight_sum = sum(safe_weights)
    amounts = [total * weight // weight_sum for weight in safe_weights]
    remainder = total - sum(amounts)
    order = sorted(
        range(len(safe_weights)),
        key=lambda index: (-(total * safe_weights[index] % weight_sum), index),
    )
    for index in order[:remainder]:
        amounts[index] += 1
    return amounts


def period_start(period: str) -> datetime:
    year, month = (int(part) for part in period.split("-"))
    return datetime(year, month, 1, tzinfo=SHANGHAI)


def period_end(period: str) -> datetime:
    start = period_start(period)
    next_month = datetime(
        start.year + (start.month // 12), (start.month % 12) + 1, 1, tzinfo=SHANGHAI
    )
    return next_month - timedelta(seconds=1)


def period_of(timestamp: datetime) -> str:
    return timestamp.astimezone(SHANGHAI).strftime("%Y-%m")


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _random_moment(rng: random.Random, period: str) -> datetime:
    start = period_start(period)
    end = period_end(period)
    span = int((end - start).total_seconds())
    return (start + timedelta(seconds=rng.randrange(span))).astimezone(UTC)


def _clamp(value: datetime, upper: datetime) -> datetime:
    return value if value <= upper else upper


def _fee_for(gross_cents: int) -> int:
    fee = (gross_cents * FEE_RATE_BASIS_POINTS + 5_000) // 10_000
    return max(1, min(fee, gross_cents - 1))


def _random_amount(rng: random.Random) -> int:
    amount = int(math.exp(rng.gauss(math.log(180_000), 0.72)))
    return max(MIN_ORDER_CENTS, min(MAX_ORDER_CENTS, amount))


def _weighted_amount_weights(rng: random.Random, count: int) -> list[int]:
    return [max(5_000, int(math.exp(rng.gauss(math.log(150_000), 0.7)))) for _ in range(count)]


def _customers_for_tenant(
    tenant_id: str, count: int, rng: random.Random
) -> tuple[list[tuple[str, int, str, str, str, str, str, datetime]], list[_Customer]]:
    rows: list[tuple[str, int, str, str, str, str, str, datetime]] = []
    lookup: list[_Customer] = []
    tenant_slug = tenant_id.split("-")[0]
    for customer_id in range(1, count + 1):
        surname = SURNAMES[rng.randrange(len(SURNAMES))]
        given = GIVEN_NAMES[rng.randrange(len(GIVEN_NAMES))]
        name = f"{surname}{given}"
        email = f"customer.{tenant_slug}{customer_id:05d}@example.com"
        phone = f"199{rng.randrange(10_000_000):08d}"
        region_id = REGIONS[rng.randrange(len(REGIONS))][0]
        segment = _weighted_choice(rng, SEGMENTS)
        created_at = datetime(2024, 9, 1, tzinfo=UTC) + timedelta(
            days=rng.randrange(300), minutes=rng.randrange(1440)
        )
        rows.append(
            (tenant_id, customer_id, name, email, phone, region_id, segment, created_at)
        )
        lookup.append(_Customer(customer_id=customer_id, region_id=region_id))
    return rows, lookup


def _dimension_rows(
    dataset: SeedDataset, tenant_id: str, rng: random.Random
) -> None:
    for region_id, region_name in REGIONS:
        dataset.regions.append((tenant_id, region_id, region_name))
    for channel_id, channel_name, channel_type, _weight in CHANNELS:
        dataset.channels.append((tenant_id, channel_id, channel_name, channel_type))
    for category_id, category_name, department in CATEGORIES:
        dataset.categories.append((tenant_id, category_id, category_name, department))
        for index, product_name in enumerate(PRODUCT_NAMES[category_id], start=1):
            product_id = f"{category_id}-{index:02d}"
            sku = f"{category_id.upper()}-{index:03d}"
            unit_cost = rng.randrange(30_000, 1_200_000)
            dataset.products.append(
                (tenant_id, product_id, sku, product_name, category_id, unit_cost)
            )


def _append_ledger(
    dataset: SeedDataset,
    counters: _Counters,
    *,
    tenant_id: str,
    order_id: int,
    entry_type: str,
    period: str,
    recognized_ts: datetime,
    amount_cents: int,
    source_batch_id: str | None,
) -> None:
    dataset.ledger.append(
        LedgerRow(
            id=counters.next_ledger(),
            tenant_id=tenant_id,
            order_id=order_id,
            entry_type=entry_type,
            recognized_period=period,
            recognized_ts=recognized_ts,
            amount_cents=amount_cents,
            rule_version=RULE_VERSION,
            source_batch_id=source_batch_id,
        )
    )


def _emit_order(
    dataset: SeedDataset,
    counters: _Counters,
    *,
    tenant_id: str,
    customer: _Customer,
    rng: random.Random,
    order_no: str,
    order_ts: datetime,
    paid_ts: datetime,
    settled_ts: datetime,
    gross_cents: int,
    fee_cents: int,
    recognized_period: str,
    refund_amount_cents: int = 0,
    refund_ts: datetime | None = None,
    refund_batch_id: str | None = None,
    duplicate_refund: bool = False,
    adjustment_cents: int = 0,
    adjustment_ts: datetime | None = None,
) -> None:
    order_id = counters.next_order()
    payment_id = counters.next_payment()
    settlement_id = counters.next_settlement()
    refunded = refund_amount_cents > 0
    batch_id = f"BATCH-{settled_ts.astimezone(SHANGHAI):%Y%m%d}"

    dataset.orders.append(
        OrderRow(
            id=order_id,
            tenant_id=tenant_id,
            order_no=order_no,
            customer_id=customer.customer_id,
            region_id=customer.region_id,
            channel_id=_weighted_choice(
                rng, tuple((channel[0], channel[3]) for channel in CHANNELS)
            ),
            product_id=(
                f"{CATEGORIES[rng.randrange(len(CATEGORIES))][0]}-{rng.randrange(1, 7):02d}"
            ),
            order_ts=order_ts,
            currency=CURRENCY,
            gross_amount_cents=gross_cents,
            status="refunded" if refunded else "paid",
        )
    )
    dataset.payments.append(
        PaymentRow(
            id=payment_id,
            tenant_id=tenant_id,
            order_id=order_id,
            payment_no=f"PAY-{order_no.removeprefix('SO-')}",
            paid_ts=paid_ts,
            amount_cents=gross_cents,
            method=_weighted_choice(rng, PAYMENT_METHODS),
            status="refunded" if refunded else "succeeded",
        )
    )
    dataset.settlements.append(
        SettlementRow(
            id=settlement_id,
            tenant_id=tenant_id,
            payment_id=payment_id,
            batch_id=batch_id,
            settled_ts=settled_ts,
            gross_cents=gross_cents,
            fee_cents=fee_cents,
            net_cents=gross_cents - fee_cents,
        )
    )

    _append_ledger(
        dataset,
        counters,
        tenant_id=tenant_id,
        order_id=order_id,
        entry_type="revenue",
        period=recognized_period,
        recognized_ts=settled_ts,
        amount_cents=gross_cents,
        source_batch_id=batch_id,
    )
    _append_ledger(
        dataset,
        counters,
        tenant_id=tenant_id,
        order_id=order_id,
        entry_type="fee",
        period=recognized_period,
        recognized_ts=settled_ts,
        amount_cents=-fee_cents,
        source_batch_id=batch_id,
    )

    if refunded:
        assert refund_ts is not None
        assert refund_batch_id is not None
        dataset.refunds.append(
            RefundRow(
                id=counters.next_refund(),
                tenant_id=tenant_id,
                payment_id=payment_id,
                refund_no=f"RF-{refund_batch_id.removeprefix('RFB-')}",
                refund_ts=refund_ts,
                amount_cents=refund_amount_cents,
                reason=REFUND_REASONS[rng.randrange(len(REFUND_REASONS))],
                status="succeeded",
            )
        )
        _append_ledger(
            dataset,
            counters,
            tenant_id=tenant_id,
            order_id=order_id,
            entry_type="refund",
            period=recognized_period,
            recognized_ts=refund_ts,
            amount_cents=-refund_amount_cents,
            source_batch_id=refund_batch_id,
        )
        if duplicate_refund:
            _append_ledger(
                dataset,
                counters,
                tenant_id=tenant_id,
                order_id=order_id,
                entry_type="refund",
                period=recognized_period,
                recognized_ts=refund_ts + timedelta(minutes=1),
                amount_cents=-refund_amount_cents,
                source_batch_id=refund_batch_id,
            )

    if adjustment_cents:
        assert adjustment_ts is not None
        _append_ledger(
            dataset,
            counters,
            tenant_id=tenant_id,
            order_id=order_id,
            entry_type="adjustment",
            period=recognized_period,
            recognized_ts=adjustment_ts,
            amount_cents=adjustment_cents,
            source_batch_id=None,
        )


def _build_target_month(
    dataset: SeedDataset,
    counters: _Counters,
    *,
    tenant_id: str,
    customers: list[_Customer],
    order_count: int,
    rng: random.Random,
) -> None:
    timing_count = TARGET_TIMING_ORDER_COUNT
    normal_count = order_count - timing_count
    timing_amounts = allocate_cents(
        -TARGET_TIMING_CENTS, [rng.randrange(20_000, 200_000) for _ in range(timing_count)]
    )
    normal_amounts = allocate_cents(
        TARGET_GROSS_BOOKINGS_CENTS + TARGET_TIMING_CENTS,
        _weighted_amount_weights(rng, normal_count),
    )

    duplicate_indices = sorted(
        range(normal_count), key=lambda index: normal_amounts[index], reverse=True
    )[:TARGET_DUPLICATE_ORDER_COUNT]
    duplicate_set = set(duplicate_indices)
    partial_pool = [
        index
        for index in range(normal_count)
        if index not in duplicate_set and normal_amounts[index] >= 100_000
    ]
    partial_indices = rng.sample(partial_pool, TARGET_PARTIAL_REFUND_ORDER_COUNT)

    duplicate_refunds = allocate_cents(
        -TARGET_DUPLICATE_CENTS, [normal_amounts[index] for index in duplicate_indices]
    )
    partial_refunds = allocate_cents(
        -TARGET_REFUND_CENTS + TARGET_DUPLICATE_CENTS,
        [normal_amounts[index] for index in partial_indices],
    )
    fees = allocate_cents(-TARGET_FEE_CENTS, normal_amounts)
    adjustment_indices = rng.sample(range(normal_count), TARGET_ROUNDING_ORDER_COUNT)
    adjustments = allocate_cents(
        -TARGET_ROUNDING_CENTS, [normal_amounts[index] for index in adjustment_indices]
    )
    adjustment_by_index = {
        index: -amount for index, amount in zip(adjustment_indices, adjustments, strict=True)
    }

    refund_by_index: dict[int, int] = {}
    duplicate_by_index: dict[int, bool] = {}
    for index, amount in zip(duplicate_indices, duplicate_refunds, strict=True):
        refund_by_index[index] = amount
        duplicate_by_index[index] = True
    for index, amount in zip(partial_indices, partial_refunds, strict=True):
        refund_by_index[index] = amount
        duplicate_by_index[index] = False

    month_end = period_end(TARGET_PERIOD)
    for index, amount in enumerate(timing_amounts):
        order_ts = _to_utc(
            datetime(2026, 10, 31, 21 + index % 3, rng.randrange(60), rng.randrange(60), tzinfo=SHANGHAI)
        )
        paid_ts = _to_utc(
            datetime(2026, 11, 1, rng.randrange(0, 2), rng.randrange(60), tzinfo=SHANGHAI)
        )
        settled_ts = paid_ts + timedelta(hours=rng.randrange(2, 10))
        fee = _fee_for(amount)
        _emit_order(
            dataset,
            counters,
            tenant_id=tenant_id,
            customer=customers[rng.randrange(len(customers))],
            rng=rng,
            order_no=f"SO-202610-T{index + 1:03d}",
            order_ts=order_ts,
            paid_ts=paid_ts,
            settled_ts=settled_ts,
            gross_cents=amount,
            fee_cents=fee,
            recognized_period=SPILLOVER_PERIOD,
        )

    for index, amount in enumerate(normal_amounts):
        order_ts = _random_moment(rng, TARGET_PERIOD)
        paid_ts = _clamp(order_ts + timedelta(minutes=rng.randrange(5, 240)), BUSINESS_CUTOFF)
        settled_ts = _clamp(paid_ts + timedelta(hours=rng.randrange(2, 14)), month_end)
        if settled_ts < paid_ts:
            settled_ts = paid_ts
        refund_amount = refund_by_index.get(index, 0)
        refund_ts = None
        refund_batch_id = None
        if refund_amount:
            refund_ts = _clamp(
                paid_ts + timedelta(days=rng.randrange(1, 15), hours=rng.randrange(12)),
                month_end,
            )
            if duplicate_by_index[index]:
                refund_batch_id = f"RFB-DUP-202610-{index + 1:05d}"
            else:
                refund_batch_id = f"RFB-202610-{index + 1:05d}"
        adjustment = adjustment_by_index.get(index, 0)
        _emit_order(
            dataset,
            counters,
            tenant_id=tenant_id,
            customer=customers[rng.randrange(len(customers))],
            rng=rng,
            order_no=f"SO-202610-{index + 1:06d}",
            order_ts=order_ts,
            paid_ts=paid_ts,
            settled_ts=settled_ts,
            gross_cents=amount,
            fee_cents=fees[index],
            recognized_period=TARGET_PERIOD,
            refund_amount_cents=refund_amount,
            refund_ts=refund_ts,
            refund_batch_id=refund_batch_id,
            duplicate_refund=duplicate_by_index.get(index, False),
            adjustment_cents=adjustment,
            adjustment_ts=month_end - timedelta(hours=1) if adjustment else None,
        )


def _build_regular_month(
    dataset: SeedDataset,
    counters: _Counters,
    *,
    tenant_id: str,
    customers: list[_Customer],
    period: str,
    order_count: int,
    rng: random.Random,
) -> None:
    month_end = period_end(period)
    for index in range(order_count):
        amount = _random_amount(rng)
        order_ts = _random_moment(rng, period)
        paid_ts = _clamp(order_ts + timedelta(minutes=rng.randrange(5, 240)), month_end)
        settled_ts = _clamp(paid_ts + timedelta(hours=rng.randrange(2, 14)), month_end)
        if settled_ts < paid_ts:
            settled_ts = paid_ts
        refund_amount = 0
        refund_ts = None
        refund_batch_id = None
        if rng.random() < 0.025:
            refund_amount = min(amount, max(1, int(amount * rng.uniform(0.2, 1.0))))
            refund_ts = _clamp(paid_ts + timedelta(days=rng.randrange(1, 20)), month_end)
            refund_batch_id = f"RFB-{period.replace('-', '')}-{index + 1:05d}"
        adjustment = 0
        adjustment_ts = None
        if rng.random() < 0.015:
            adjustment = rng.choice((-1, 1)) * rng.randrange(1, 200)
            adjustment_ts = month_end - timedelta(hours=1)
        _emit_order(
            dataset,
            counters,
            tenant_id=tenant_id,
            customer=customers[rng.randrange(len(customers))],
            rng=rng,
            order_no=f"SO-{period.replace('-', '')}-{index + 1:06d}",
            order_ts=order_ts,
            paid_ts=paid_ts,
            settled_ts=settled_ts,
            gross_cents=amount,
            fee_cents=_fee_for(amount),
            recognized_period=period,
            refund_amount_cents=refund_amount,
            refund_ts=refund_ts,
            refund_batch_id=refund_batch_id,
            adjustment_cents=adjustment,
            adjustment_ts=adjustment_ts,
        )


def _build_tenant(
    dataset: SeedDataset, plan: _TenantPlan, seed: int, counters: _Counters
) -> None:
    rng = _rng(seed, "tenant", plan.tenant_id)
    _dimension_rows(dataset, plan.tenant_id, rng)
    customer_rows, customers = _customers_for_tenant(plan.tenant_id, plan.customer_count, rng)
    dataset.customers.extend(customer_rows)

    for period in sorted(plan.monthly_counts):
        month_rng = _rng(seed, "orders", plan.tenant_id, period)
        count = plan.monthly_counts[period]
        if plan.is_demo and period == TARGET_PERIOD:
            _build_target_month(
                dataset,
                counters,
                tenant_id=plan.tenant_id,
                customers=customers,
                order_count=count,
                rng=month_rng,
            )
        else:
            _build_regular_month(
                dataset,
                counters,
                tenant_id=plan.tenant_id,
                customers=customers,
                period=period,
                order_count=count,
                rng=month_rng,
            )


def _calendar_rows() -> list[CalendarRow]:
    rows: list[CalendarRow] = []
    current = CALENDAR_START
    while current <= CALENDAR_END:
        rows.append(
            CalendarRow(
                calendar_date=current,
                period=current.strftime("%Y-%m"),
                is_business_day=current.weekday() < 5,
            )
        )
        current += timedelta(days=1)
    return rows


def _rule_rows() -> list[RuleRow]:
    return [
        RuleRow(
            id=rule.id,
            version=rule.version,
            bucket=rule.bucket,
            priority=rule.priority,
            definition=rule.definition,
            sign_rule=rule.sign_rule,
            owner=rule.owner,
            active=rule.active,
        )
        for rule in RECONCILIATION_RULES
    ]


def _user_rows() -> list[UserRow]:
    accounts = (
        ("analyst@acme.test", DEMO_TENANT_ID, "analyst"),
        ("admin@acme.test", DEMO_TENANT_ID, "admin"),
        ("analyst@globex.test", ISOLATION_TENANT_ID, "analyst"),
    )
    return [
        UserRow(
            id=str(uuid5(NAMESPACE_URL, f"mailto:{email}")),
            tenant_id=tenant_id,
            email=email,
            role=role,
        )
        for email, tenant_id, role in accounts
    ]


def build_dataset(seed: int = SEED) -> SeedDataset:
    """Build the full deterministic seed dataset."""
    dataset = SeedDataset(
        tenants=[
            TenantRow(tenant_id=DEMO_TENANT_ID, name=DEMO_TENANT_NAME),
            TenantRow(tenant_id=ISOLATION_TENANT_ID, name=ISOLATION_TENANT_NAME),
        ],
        calendar=_calendar_rows(),
        rules=_rule_rows(),
        users=_user_rows(),
        app_meta={
            "data_version": DATA_VERSION,
            "rule_version": RULE_VERSION,
            "seed": str(seed),
            "target_period": TARGET_PERIOD,
            "data_window": f"{DATA_START.isoformat()}..{DATA_END.isoformat()}",
        },
    )

    demo_plan = _TenantPlan(
        tenant_id=DEMO_TENANT_ID,
        name=DEMO_TENANT_NAME,
        monthly_counts=dict(DEMO_MONTHLY_ORDER_COUNTS),
        customer_count=DEMO_CUSTOMER_COUNT,
        is_demo=True,
    )
    globex_plan = _TenantPlan(
        tenant_id=ISOLATION_TENANT_ID,
        name=ISOLATION_TENANT_NAME,
        monthly_counts=dict(GLOBEX_MONTHLY_ORDER_COUNTS),
        customer_count=GLOBEX_CUSTOMER_COUNT,
        is_demo=False,
    )
    counters = _Counters()
    for plan in (demo_plan, globex_plan):
        _build_tenant(dataset, plan, seed, counters)
    return dataset
