"""Unit tests for the PII output scanner.

The database already hides PII columns and the guard blocks PII queries, but an
LLM-authored report or claim can still echo an email/phone/id back to the user.
This scanner is the last gate before anything is published.
"""

from __future__ import annotations

import pytest

from app.domain.pii import contains_pii, mask_pii, scan_pii


def test_detects_an_email_address() -> None:
    matches = scan_pii("请联系 analyst@acme.test 获取客户明细。")

    assert [match.kind for match in matches] == ["email"]
    assert "analyst@acme.test" not in matches[0].masked


def test_detects_a_cn_mobile_number() -> None:
    matches = scan_pii("客户电话 13800138000，请勿外传。")

    assert [match.kind for match in matches] == ["cn_mobile"]
    assert "13800138000" not in matches[0].masked


def test_detects_a_cn_id_card_number() -> None:
    matches = scan_pii("身份证 110101199003071234 已脱敏。")

    assert [match.kind for match in matches] == ["cn_id_card"]
    assert "110101199003071234" not in matches[0].masked


def test_detects_a_mobile_glued_to_chinese_text() -> None:
    assert [match.kind for match in scan_pii("联系电话13800138000请勿外传")] == ["cn_mobile"]


def test_does_not_flag_a_digit_run_inside_a_snapshot_hash() -> None:
    snapshot = "a251fb686d7ea19180195249bfe10af5ca62c426c003b28c8679ea308c9ab50c"

    assert scan_pii(snapshot) == []
    assert scan_pii(f"- 快照：{snapshot}") == []


def test_does_not_flag_a_digit_run_inside_a_longer_identifier() -> None:
    assert scan_pii("f110101199003071234f") == []


def test_finds_every_kind_in_one_text() -> None:
    text = "邮箱 a.b@example.com，手机 13912345678，证件 11010119900307123X。"

    kinds = [match.kind for match in scan_pii(text)]

    assert kinds == ["email", "cn_mobile", "cn_id_card"]


@pytest.mark.parametrize(
    "text",
    [
        "订单系统成交额 ¥8,792,000.00，差额 ¥372,000.00。",
        "期间 2026-10，规则版本 v1.3，快照 snap_9f2a。",
        "记录数 4325，占比 48.4%，残差 0 分。",
        "ORDER-20261001 与 batch 2026-10-31 均不是个人信息。",
    ],
)
def test_does_not_flag_financial_text(text: str) -> None:
    assert scan_pii(text) == []
    assert contains_pii(text) is False


def test_contains_pii_is_a_cheap_boolean_gate() -> None:
    assert contains_pii("发到 boss@globex.test") is True
    assert contains_pii("") is False


def test_masked_sample_keeps_ends_only() -> None:
    match = scan_pii("a@b.co")[0]

    assert match.masked.startswith("a")
    assert match.masked.endswith("o")
    assert len(match.masked) < len("a@b.co")


def test_mask_pii_rewrites_values_in_place() -> None:
    masked = mask_pii("联系 analyst@acme.test，电话 13800138000。")

    assert "analyst@acme.test" not in masked
    assert "13800138000" not in masked
    assert "a***t" in masked
    assert "1***0" in masked


def test_mask_pii_leaves_financial_text_untouched() -> None:
    text = "成交额 ¥8,792,000.00，期间 2026-10。"

    assert mask_pii(text) == text
