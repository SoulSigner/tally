"""Unit tests for the synthetic data generator and the five-bucket bridge.

These tests are the executable specification of the reconciliation algebra:
the generator must build data whose difference decomposes exactly into the five
ordered buckets, with zero unexplained residual. The bridge helper below is an
independent in-memory implementation of the rules (the SQL oracle in
`app/scripts/build_golden.py` is a second, independent implementation).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

import pytest

from app.domain.rules import RULE_VERSION, bucket_order
from app.seed.generator import (
    BUSINESS_CUTOFF,
    DEMO_TENANT_ID,
    ISOLATION_TENANT_ID,
    TARGET_PERIOD,
    SeedDataset,
    build_dataset,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")

TARGET_GROSS_BOOKINGS_CENTS = 879_200_000
TARGET_RECOGNIZED_REVENUE_CENTS = 842_000_000
TARGET_BUCKETS_CENTS = {
    "timing": -18_000_000,
    "duplicate": -6_100_000,
    "refund": -9_200_000,
    "fee": -3_400_000,
    "rounding": -500_000,
}
TARGET_BUCKET_COUNTS = {
    "timing": 25,
    "duplicate": 20,
    "refund": 120,
    "fee": 4_325,
    "rounding": 204,
}


def period_of(timestamp: datetime) -> str:
    return timestamp.astimezone(SHANGHAI).strftime("%Y-%m")


@dataclass(frozen=True)
class Bridge:
    gross_cents: int
    recognized_cents: int
    buckets: dict[str, tuple[int, int]]

    @property
    def difference_cents(self) -> int:
        return self.recognized_cents - self.gross_cents

    @property
    def bucket_total_cents(self) -> int:
        return sum(amount for amount, _count in self.buckets.values())

    @property
    def residual_cents(self) -> int:
        return self.difference_cents - self.bucket_total_cents


def compute_bridge(dataset: SeedDataset, tenant_id: str, period: str) -> Bridge:
    orders = {
        order.id: order
        for order in dataset.orders
        if order.tenant_id == tenant_id and period_of(order.order_ts) == period
    }
    ledger = sorted(
        (
            entry
            for entry in dataset.ledger
            if entry.tenant_id == tenant_id and entry.recognized_period == period
        ),
        key=lambda entry: entry.id,
    )
    revenue_orders = {entry.order_id for entry in ledger if entry.entry_type == "revenue"}
    timing_orders = set(orders) - revenue_orders

    buckets: dict[str, tuple[int, int]] = {bucket: (0, 0) for bucket in bucket_order()}
    timing_amount = -sum(orders[order_id].gross_amount_cents for order_id in timing_orders)
    buckets["timing"] = (timing_amount, len(timing_orders))

    seen: dict[tuple[int, str, str], int] = defaultdict(int)
    for entry in ledger:
        if entry.order_id not in orders or entry.order_id in timing_orders:
            continue
        key = (entry.order_id, entry.entry_type, entry.source_batch_id or "")
        seen[key] += 1
        if seen[key] > 1:
            bucket = "duplicate"
        elif entry.entry_type == "refund":
            bucket = "refund"
        elif entry.entry_type == "fee":
            bucket = "fee"
        elif entry.entry_type == "adjustment":
            bucket = "rounding"
        else:
            continue
        amount, count = buckets[bucket]
        buckets[bucket] = (amount + entry.amount_cents, count + 1)

    return Bridge(
        gross_cents=sum(order.gross_amount_cents for order in orders.values()),
        recognized_cents=sum(entry.amount_cents for entry in ledger),
        buckets=buckets,
    )


@pytest.fixture(scope="module")
def dataset() -> SeedDataset:
    return build_dataset()


@lru_cache(maxsize=8)
def cached_bridge(tenant_id: str, period: str) -> Bridge:
    return compute_bridge(build_dataset(), tenant_id, period)


def test_dataset_is_deterministic() -> None:
    first = build_dataset()
    second = build_dataset()
    assert len(first.orders) == len(second.orders)
    assert len(first.ledger) == len(second.ledger)
    assert first.orders[0] == second.orders[0]
    assert first.ledger[-1] == second.ledger[-1]
    assert first.app_meta == second.app_meta


def test_dataset_contains_both_tenants(dataset: SeedDataset) -> None:
    assert {tenant.tenant_id for tenant in dataset.tenants} == {
        DEMO_TENANT_ID,
        ISOLATION_TENANT_ID,
    }


def test_demo_tenant_has_about_fifty_thousand_orders(dataset: SeedDataset) -> None:
    demo_orders = [order for order in dataset.orders if order.tenant_id == DEMO_TENANT_ID]
    assert 45_000 <= len(demo_orders) <= 55_000


def test_isolation_tenant_is_smaller_but_non_empty(dataset: SeedDataset) -> None:
    globex_orders = [order for order in dataset.orders if order.tenant_id == ISOLATION_TENANT_ID]
    assert 500 <= len(globex_orders) <= 5_000


def test_calendar_covers_the_twelve_month_window(dataset: SeedDataset) -> None:
    periods = {row.period for row in dataset.calendar}
    expected = {
        f"{year}-{month:02d}"
        for year, month in [
            (2025, 11),
            (2025, 12),
            (2026, 1),
            (2026, 2),
            (2026, 3),
            (2026, 4),
            (2026, 5),
            (2026, 6),
            (2026, 7),
            (2026, 8),
            (2026, 9),
            (2026, 10),
        ]
    }
    assert expected <= periods


def test_all_timestamps_are_utc_aware(dataset: SeedDataset) -> None:
    for order in dataset.orders:
        assert order.order_ts.tzinfo is not None
        assert order.order_ts.utcoffset() == UTC.utcoffset(None)
    for entry in dataset.ledger:
        assert entry.recognized_ts.tzinfo is not None


def test_all_amounts_are_integer_cents(dataset: SeedDataset) -> None:
    for order in dataset.orders:
        assert isinstance(order.gross_amount_cents, int)
        assert order.gross_amount_cents > 0
    for entry in dataset.ledger:
        assert isinstance(entry.amount_cents, int)


def test_october_gross_bookings_hit_the_demo_target(dataset: SeedDataset) -> None:
    bridge = cached_bridge(DEMO_TENANT_ID, TARGET_PERIOD)
    assert bridge.gross_cents == TARGET_GROSS_BOOKINGS_CENTS


def test_october_recognized_revenue_hits_the_demo_target(dataset: SeedDataset) -> None:
    bridge = cached_bridge(DEMO_TENANT_ID, TARGET_PERIOD)
    assert bridge.recognized_cents == TARGET_RECOGNIZED_REVENUE_CENTS


@pytest.mark.parametrize(("bucket", "amount_cents"), TARGET_BUCKETS_CENTS.items())
def test_october_bucket_amounts_hit_the_demo_targets(
    dataset: SeedDataset, bucket: str, amount_cents: int
) -> None:
    bridge = cached_bridge(DEMO_TENANT_ID, TARGET_PERIOD)
    assert bridge.buckets[bucket][0] == amount_cents


@pytest.mark.parametrize(("bucket", "count"), TARGET_BUCKET_COUNTS.items())
def test_october_bucket_counts_hit_the_demo_targets(
    dataset: SeedDataset, bucket: str, count: int
) -> None:
    bridge = cached_bridge(DEMO_TENANT_ID, TARGET_PERIOD)
    assert bridge.buckets[bucket][1] == count


def test_bridge_is_additive_with_zero_residual(dataset: SeedDataset) -> None:
    bridge = cached_bridge(DEMO_TENANT_ID, TARGET_PERIOD)
    assert bridge.difference_cents == -37_200_000
    assert bridge.residual_cents == 0


def test_isolation_tenant_bridge_also_balances(dataset: SeedDataset) -> None:
    bridge = cached_bridge(ISOLATION_TENANT_ID, TARGET_PERIOD)
    assert bridge.gross_cents > 0
    assert bridge.residual_cents == 0


def test_every_order_has_exactly_one_payment(dataset: SeedDataset) -> None:
    order_ids = {order.id for order in dataset.orders}
    payments_by_order: dict[int, int] = defaultdict(int)
    for payment in dataset.payments:
        payments_by_order[payment.order_id] += 1
    assert set(payments_by_order) == order_ids
    assert all(count == 1 for count in payments_by_order.values())


def test_payment_amount_equals_order_gross(dataset: SeedDataset) -> None:
    gross = {order.id: order.gross_amount_cents for order in dataset.orders}
    for payment in dataset.payments:
        assert payment.amount_cents == gross[payment.order_id]


def test_october_orders_are_paid_by_cutoff_unless_they_are_timing(dataset: SeedDataset) -> None:
    payments = {payment.order_id: payment for payment in dataset.payments}
    timing_orders = 0
    for order in dataset.orders:
        if order.tenant_id != DEMO_TENANT_ID or period_of(order.order_ts) != TARGET_PERIOD:
            continue
        payment = payments[order.id]
        if payment.paid_ts > BUSINESS_CUTOFF:
            timing_orders += 1
            assert payment.paid_ts.astimezone(SHANGHAI).month == 11
        else:
            assert payment.paid_ts.astimezone(SHANGHAI).month == 10
    assert timing_orders == TARGET_BUCKET_COUNTS["timing"]


def test_timing_orders_are_recognized_in_november(dataset: SeedDataset) -> None:
    payments = {payment.order_id: payment for payment in dataset.payments}
    october_orders = {
        order.id
        for order in dataset.orders
        if order.tenant_id == DEMO_TENANT_ID and period_of(order.order_ts) == TARGET_PERIOD
    }
    late_orders = {
        order_id
        for order_id in october_orders
        if payments[order_id].paid_ts > BUSINESS_CUTOFF
    }
    november_revenue_orders = {
        entry.order_id
        for entry in dataset.ledger
        if entry.tenant_id == DEMO_TENANT_ID
        and entry.recognized_period == "2026-11"
        and entry.entry_type == "revenue"
    }
    assert late_orders <= november_revenue_orders


def test_duplicate_entries_share_the_original_batch_key(dataset: SeedDataset) -> None:
    duplicates = [
        entry
        for entry in dataset.ledger
        if entry.tenant_id == DEMO_TENANT_ID
        and entry.recognized_period == TARGET_PERIOD
        and entry.entry_type == "refund"
        and entry.source_batch_id is not None
        and entry.source_batch_id.startswith("RFB-DUP")
    ]
    assert len(duplicates) == 2 * TARGET_BUCKET_COUNTS["duplicate"]
    keys: dict[tuple[int, str, str], int] = defaultdict(int)
    for entry in duplicates:
        keys[(entry.order_id, entry.entry_type, entry.source_batch_id or "")] += 1
    assert set(keys.values()) == {2}


def test_reconciliation_rules_are_seeded_for_the_rule_version(dataset: SeedDataset) -> None:
    assert {rule.version for rule in dataset.rules} == {RULE_VERSION}
    assert {rule.bucket for rule in dataset.rules} == set(bucket_order())
    assert {rule.priority for rule in dataset.rules} == {1, 2, 3, 4, 5}


def test_data_version_is_a_stable_string(dataset: SeedDataset) -> None:
    assert dataset.app_meta["data_version"].startswith("seed-")
    assert dataset.app_meta["rule_version"] == RULE_VERSION
    assert dataset.app_meta["target_period"] == TARGET_PERIOD


def test_order_numbers_and_payment_numbers_are_unique_per_tenant(dataset: SeedDataset) -> None:
    for rows, attribute in [
        (dataset.orders, "order_no"),
        (dataset.payments, "payment_no"),
        (dataset.refunds, "refund_no"),
    ]:
        keys = {(row.tenant_id, getattr(row, attribute)) for row in rows}
        assert len(keys) == len(rows)


def test_settlements_net_equals_gross_minus_fee(dataset: SeedDataset) -> None:
    for settlement in dataset.settlements:
        assert settlement.net_cents == settlement.gross_cents - settlement.fee_cents
        assert 0 <= settlement.fee_cents < settlement.gross_cents


def test_fee_rate_is_a_plausible_fraction_of_gross(dataset: SeedDataset) -> None:
    demo = [s for s in dataset.settlements if s.tenant_id == DEMO_TENANT_ID]
    ratio = sum(s.fee_cents for s in demo) / sum(s.gross_cents for s in demo)
    assert 0.002 < ratio < 0.006
