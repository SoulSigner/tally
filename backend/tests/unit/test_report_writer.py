"""Unit tests for the Report Writer."""

from __future__ import annotations

import pytest

from app.core.errors import VerificationFailed
from app.domain.analyst import Analyst
from app.domain.numbers import NumberWhitelist
from app.domain.report import ReportWriter, render_report_markdown
from app.llm.mock import MockLLMProvider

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
SNAPSHOT = "8f3a9b2c7d1e4f60a1b2c3d4e5f60718"


def analyst_result():
    return Analyst().build(
        control_row=CONTROL,
        bridge_row=BRIDGE,
        control_evidence_hash="hash-control",
        bridge_evidence_hash="hash-bridge",
    )


def write(provider: MockLLMProvider):
    result = analyst_result()
    return ReportWriter(provider).write(
        period="2026-10",
        question="财务确认收入比订单系统少 372,000，差异在哪里？",
        bridge=result.bridge,
        claims=list(result.claims),
        verification={"status": "PASSED"},
        rule_version="v1.3",
        snapshot_id=SNAPSHOT,
    )


def test_llm_report_with_verified_numbers_is_accepted() -> None:
    result = analyst_result()
    verified_text = render_report_markdown(
        period="2026-10", bridge=result.bridge, rule_version="v1.3", snapshot_id=SNAPSHOT
    )
    outcome = write(MockLLMProvider(responses={"report": verified_text}))
    assert outcome.used_fallback is False
    assert "¥8,792,000.00" in outcome.markdown
    assert outcome.usage is not None


def test_generic_llm_text_falls_back_to_the_deterministic_report() -> None:
    outcome = write(MockLLMProvider())
    assert outcome.used_fallback is True
    assert "¥8,792,000.00" in outcome.markdown
    assert "残差为 0 分" in outcome.markdown


def test_provider_failure_falls_back() -> None:
    outcome = write(MockLLMProvider(failing_purposes={"report"}))
    assert outcome.used_fallback is True
    assert outcome.llm_error == "LLM_UNAVAILABLE"


def test_hallucinated_number_rejects_the_report() -> None:
    with pytest.raises(VerificationFailed, match="999,999"):
        write(MockLLMProvider(responses={"report": "总差额 -¥372,000.00，另有 ¥999,999.99。"}))


def test_raw_html_rejects_the_report() -> None:
    text = "总差额 -¥372,000.00<script>alert(1)</script>"
    with pytest.raises(VerificationFailed, match="raw HTML"):
        write(MockLLMProvider(responses={"report": text}))


def test_fallback_report_is_whitelist_clean() -> None:
    result = analyst_result()
    markdown = render_report_markdown(
        period="2026-10", bridge=result.bridge, rule_version="v1.3", snapshot_id=SNAPSHOT
    )
    whitelist = NumberWhitelist.from_bridge(
        result.bridge, period="2026-10", rule_version="v1.3"
    )
    assert whitelist.unknown(markdown) == []
