"""Live DeepSeek smoke tests (local only, excluded from CI).

Run with a configured key:

    $env:PYTHONPATH="backend"; $env:LLM_PROVIDER="deepseek"
    pytest -m llm -q

Each test makes one real call and asserts the provider's contract: schema-valid
output, no silent fallback, and the report still passes the number whitelist.
"""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.core.errors import VerificationFailed
from app.domain.analyst import Analyst
from app.domain.catalog import get_catalog
from app.domain.numbers import NumberWhitelist
from app.domain.plan_spec_agent import PlanSpecAgent
from app.domain.report import ReportWriter
from app.llm import build_llm_provider
from app.llm.base import LLMProvider

pytestmark = pytest.mark.llm

QUESTION = "2026 年 10 月，财务确认收入比订单系统成交额少 372,000 元，差额在哪里？"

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


def live_provider() -> LLMProvider:
    settings = get_settings()
    if not settings.deepseek_api_key.get_secret_value():
        pytest.skip("DEEPSEEK_API_KEY is not configured")
    return build_llm_provider(settings)


def test_live_plan_spec_agent_returns_plan_and_specs() -> None:
    outcome = PlanSpecAgent(live_provider(), get_catalog()).plan(
        question=QUESTION, period="2026-10", locale="zh-CN"
    )

    assert outcome.used_fallback is False, outcome.llm_error
    assert outcome.plan.period == "2026-10"
    assert set(outcome.plan.required_buckets) == {
        "timing",
        "duplicate",
        "refund",
        "fee",
        "rounding",
    }
    assert {"control_totals", "difference_bridge"} <= {
        item.intent for item in outcome.specs
    }
    assert all(item.period == "2026-10" for item in outcome.specs)
    assert outcome.usage is not None
    assert outcome.usage.model
    assert outcome.usage.latency_ms >= 0


def test_live_report_writer_keeps_the_number_whitelist() -> None:
    result = Analyst().build(
        control_row=CONTROL,
        bridge_row=BRIDGE,
        control_evidence_hash="h1",
        bridge_evidence_hash="h2",
    )
    bridge = result.bridge
    whitelist = NumberWhitelist.from_bridge(bridge, period="2026-10", rule_version="v1.3")
    writer = ReportWriter(live_provider())

    try:
        outcome = writer.write(
            period="2026-10",
            question=QUESTION,
            bridge=bridge,
            claims=list(result.claims),
            verification={"status": "PASSED", "checks": [], "residual_cents": 0},
            rule_version="v1.3",
            snapshot_id="snap_live",
        )
    except VerificationFailed as exc:
        # Numeric slips now fall back; only an explicit injection attempt (raw
        # HTML) still hard-fails the draft.
        assert "raw HTML" in exc.public_message
        return

    assert whitelist.unknown(outcome.markdown) == []
    assert "8,792,000.00" in outcome.markdown.replace("¥", "")
    if outcome.used_fallback:
        assert outcome.rejected_numbers or outcome.llm_error is not None
    else:
        assert outcome.usage is not None
