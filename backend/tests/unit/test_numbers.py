"""Unit tests for the numeric whitelist used to validate written reports."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

import pytest

from app.domain.analyst import Analyst
from app.domain.numbers import NumberWhitelist, extract_number_tokens, normalize_number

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


def build_whitelist() -> NumberWhitelist:
    bridge = (
        Analyst()
        .build(
            control_row=CONTROL,
            bridge_row=BRIDGE,
            control_evidence_hash="h1",
            bridge_evidence_hash="h2",
        )
        .bridge
    )
    return NumberWhitelist.from_bridge(bridge, period="2026-10", rule_version="v1.3")


def test_extract_numbers_handles_yuan_commas_and_percentages() -> None:
    tokens = extract_number_tokens("成交额 ¥8,792,000.00，差额 -¥372,000.00，占 48.4%。")
    assert tokens == ["¥8,792,000.00", "-¥372,000.00", "48.4%"]


def test_extract_numbers_ignores_hex_snapshots_and_rule_versions() -> None:
    text = "快照 8f3a9b2c7d1e4f60a1b2c3d4e5f60718，规则 v1.3，期间 2026-10"
    tokens = extract_number_tokens(text)
    assert "8f3a9b2c7d1e4f60a1b2c3d4e5f60718" not in tokens
    assert "1.3" not in tokens
    assert "2026" in tokens
    assert "10" in tokens


def test_extract_numbers_handles_chinese_adjacent_numbers() -> None:
    assert extract_number_tokens("差额为8792000.00元") == ["8792000.00"]
    assert extract_number_tokens("少372万元") == ["372万"]
    assert extract_number_tokens("成交额为8,792,000元") == ["8,792,000"]


def test_extract_numbers_normalizes_full_width_digits() -> None:
    assert extract_number_tokens("成交额 ８７９２０００ 元") == ["8792000"]


def test_normalize_number_understands_chinese_units() -> None:
    assert normalize_number("372万") == Decimal(3_720_000)
    assert normalize_number("3.72亿") == Decimal(372_000_000)
    assert normalize_number("1.2千") == Decimal(1_200)


def test_whitelist_rejects_a_tampered_decimal_next_to_chinese() -> None:
    whitelist = build_whitelist()

    assert whitelist.unknown("订单成交额为8792000.99元") == ["8792000.99"]


def test_whitelist_accepts_the_difference_written_as_wan() -> None:
    whitelist = build_whitelist()

    # 37.2 万元 == 372,000 元, the verified absolute difference.
    assert whitelist.unknown("财务确认收入比订单系统少37.2万元。") == []


def test_whitelist_rejects_a_wrong_magnitude_in_wan() -> None:
    whitelist = build_whitelist()

    # 372 万元 is ten times the verified difference; the old regex could not see
    # the number at all and silently passed it.
    assert whitelist.unknown("财务确认收入比订单系统少372万元。") == ["372万"]


def test_whitelist_rejects_scientific_notation() -> None:
    whitelist = build_whitelist()

    assert whitelist.unknown("另有 9.99e6 元未解释。") == ["9.99e6"]


def test_normalize_number_matches_yuan_and_cents_display() -> None:
    assert normalize_number("¥8,792,000.00") == normalize_number("8792000")
    assert normalize_number("-¥372,000.00") == normalize_number("-372000")


def test_whitelist_accepts_a_report_built_from_claims() -> None:
    report = (
        "# 2026-10 收入对账报告\n\n"
        "订单成交额 ¥8,792,000.00，财务确认收入 ¥8,420,000.00，总差额 -¥372,000.00。\n"
        "时间性差异为 -¥180,000.00，涉及 25 条记录，占差额 48.4%。\n"
        "退款确认差异 -¥92,000.00，涉及 120 条；手续费净额 -¥34,000.00，涉及 4,325 条。\n"
        "五类差异合计 -¥372,000.00，残差 0 分。规则版本 v1.3，快照 8f3a9b2c7d1e4f60。\n"
    )
    whitelist = build_whitelist()
    assert whitelist.unknown(report) == []


def test_whitelist_rejects_a_hallucinated_amount() -> None:
    whitelist = build_whitelist()
    unknown = whitelist.unknown("订单成交额 ¥8,792,000.00，另外还有 ¥999,999.99 未解释。")
    assert unknown == ["¥999,999.99"]


def test_whitelist_rejects_an_unknown_percentage() -> None:
    whitelist = build_whitelist()
    assert whitelist.unknown("时间性差异占差额 77.7%。") == ["77.7%"]


def test_whitelist_accepts_padded_zero_values() -> None:
    whitelist = build_whitelist()
    assert whitelist.unknown("残差为 0 分，占比 0.0%。") == []


def test_normalize_number_rejects_symbol_only_tokens() -> None:
    with pytest.raises(InvalidOperation):
        normalize_number("¥")


def test_whitelist_coerces_ints_and_strings() -> None:
    whitelist = NumberWhitelist([2, "3.5"])

    assert whitelist.allows_all("2 3.5") is True
    assert whitelist.allows_all("42") is False


def test_allows_all_is_the_inverse_of_unknown() -> None:
    whitelist = build_whitelist()

    assert whitelist.allows_all("成交额 ¥8,792,000.00") is True
    assert whitelist.unknown("成交额 ¥99.00") == ["¥99.00"]


def test_verified_amounts_are_allowed_as_magnitudes() -> None:
    whitelist = build_whitelist()

    # The report may phrase the signed difference as "少 372,000 元".
    assert whitelist.unknown("财务确认收入比订单系统少 372,000.00 元。") == []


def test_the_bucket_count_is_allowed() -> None:
    whitelist = build_whitelist()

    assert whitelist.unknown("差异拆成 5 类 bucket。") == []


def test_small_ordinals_are_treated_as_formatting() -> None:
    whitelist = build_whitelist()

    assert whitelist.unknown("1. 时间性差异\n2. 重复结算\n3. 退款") == []


def test_large_unverified_numbers_are_still_rejected() -> None:
    whitelist = build_whitelist()

    assert whitelist.unknown("另有 999,999.99 元未解释。") == ["999,999.99"]
    assert whitelist.unknown("占比 77.7%。") == ["77.7%"]
