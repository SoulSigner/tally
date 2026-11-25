"""Unit tests for the Analyst bridge and claims."""

from __future__ import annotations

from app.domain.analyst import Analyst, format_cents
from app.domain.rules import bucket_order

CONTROL = {"gross_bookings_cents": 879_200_000, "recognized_revenue_cents": 842_000_000}
BRIDGE = {
    "timing_cents": -18_000_000,
    "timing_count": 25,
    "duplicate_cents": -6_100_000,
    "duplicate_count": 20,
    "refund_cents": -9_200_000,
    "refund_count": 120,
    "fee_cents": -3_400_000,
    "fee_count": 4_325,
    "rounding_cents": -500_000,
    "rounding_count": 204,
}


def build_result():
    return Analyst().build(
        control_row=CONTROL,
        bridge_row=BRIDGE,
        control_evidence_hash="hash-control",
        bridge_evidence_hash="hash-bridge",
    )


def test_format_cents_keeps_two_decimals_and_sign() -> None:
    assert format_cents(879_200_000) == "¥8,792,000.00"
    assert format_cents(-37_200_000) == "-¥372,000.00"
    assert format_cents(5) == "¥0.05"
    assert format_cents(0) == "¥0.00"


def test_bridge_is_ordered_by_rule_priority() -> None:
    bridge = build_result().bridge
    assert [row.bucket for row in bridge.rows] == list(bucket_order())


def test_bridge_is_additive_with_zero_residual() -> None:
    bridge = build_result().bridge
    assert bridge.gross_bookings_cents == 879_200_000
    assert bridge.recognized_revenue_cents == 842_000_000
    assert bridge.difference_cents == -37_200_000
    assert bridge.bucket_total_cents == -37_200_000
    assert bridge.residual_cents == 0


def test_bucket_shares_are_derived_from_the_difference() -> None:
    bridge = build_result().bridge
    timing = bridge.rows[0]
    assert timing.bucket == "timing"
    assert timing.share_basis_points == 4839
    assert timing.share_text == "48.4%"
    fee = next(row for row in bridge.rows if row.bucket == "fee")
    assert fee.share_text == "9.1%"


def test_claims_reference_evidence_and_cover_every_bucket() -> None:
    result = build_result()
    claims = list(result.claims)
    assert len(claims) == 7
    assert claims[0]["claim_key"] == "C0"
    assert claims[0]["value_cents"] == -37_200_000
    assert claims[0]["query_id"] == "control_totals"
    assert claims[0]["evidence_hash"] == "hash-control"
    bucket_claims = [claim for claim in claims if claim["bucket"]]
    assert {claim["bucket"] for claim in bucket_claims} == set(bucket_order())
    assert all(claim["query_id"] == "bridge" for claim in bucket_claims)
    assert all(claim["evidence_hash"] == "hash-bridge" for claim in bucket_claims)


def test_largest_bucket_claim_mentions_timing() -> None:
    claims = build_result().claims
    largest = claims[-1]
    assert "最大差异" in largest["text"]
    assert "时间性差异" in largest["text"]
    assert largest["value_cents"] == -18_000_000


def test_zero_bridge_has_no_largest_claim() -> None:
    zero_control = {"gross_bookings_cents": 0, "recognized_revenue_cents": 0}
    zero_bridge = {
        f"{bucket}_{suffix}": 0
        for bucket in bucket_order()
        for suffix in ("cents", "count")
    }
    result = Analyst().build(
        control_row=zero_control,
        bridge_row=zero_bridge,
        control_evidence_hash="h1",
        bridge_evidence_hash="h2",
    )
    assert result.bridge.residual_cents == 0
    assert len(result.claims) == 6
    assert all(row.share_basis_points is None for row in result.bridge.rows)
