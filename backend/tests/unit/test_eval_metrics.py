"""Metrics for the evaluation report: completion vs refusal, kinds, fallbacks."""

from __future__ import annotations

from typing import Any

from app.scripts.run_eval import percentile, render_report, summarize_cases


def _case(
    case_id: str,
    kind: str,
    *,
    passed: bool = True,
    status: str | None = "COMPLETED",
    latency_ms: int | None = 100,
    failures: list[str] | None = None,
    fallback: dict[str, bool] | None = None,
    fallback_reason: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": case_id,
        "kind": kind,
        "passed": passed,
        "failures": failures or [],
    }
    if status is not None:
        item["status"] = status
    if latency_ms is not None:
        item["latency_ms"] = latency_ms
    if fallback is not None:
        item["fallback"] = fallback
    if fallback_reason is not None:
        item["fallback_reason"] = fallback_reason
    return item


def test_percentile_uses_the_nearest_rank() -> None:
    assert percentile([], 0.5) == 0
    assert percentile([10], 0.9) == 10
    values = list(range(1, 21))
    assert percentile(values, 0.50) == 10
    assert percentile(values, 0.90) == 18
    assert percentile(values, 0.95) == 19


def test_summary_separates_completion_cases_from_refusals() -> None:
    cases = [
        _case("Q01", "metrics", latency_ms=100),
        _case("Q02", "metrics", latency_ms=200),
        _case("Q12", "report", latency_ms=300),
        _case("Q13", "drilldown", passed=False, latency_ms=400, failures=["bucket mismatch"]),
        _case("Q19", "unsupported_period", status=None, latency_ms=None),
        _case("Q20", "clarification", status=None, latency_ms=None),
    ]

    summary = summarize_cases(cases)

    assert summary["completion_rate"] == 5 / 6
    assert summary["positive_total"] == 4
    assert summary["positive_passed"] == 3
    assert summary["refusal_total"] == 2
    assert summary["refusal_passed"] == 2
    assert summary["by_kind"]["metrics"] == {"total": 2, "passed": 2, "pass_rate": 1.0}
    assert summary["by_kind"]["drilldown"] == {"total": 1, "passed": 0, "pass_rate": 0.0}
    assert summary["by_kind"]["clarification"]["pass_rate"] == 1.0


def test_summary_reports_percentiles_over_completed_positive_runs_only() -> None:
    cases = [
        _case("Q01", "metrics", latency_ms=10),
        _case("Q02", "metrics", latency_ms=20),
        _case("Q03", "metrics", latency_ms=30),
        _case("Q04", "metrics", latency_ms=40),
        _case("Q05", "metrics", latency_ms=50),
        # A failed run still has a latency, but it is not part of the completed
        # latency distribution the latency target talks about.
        _case("Q06", "metrics", status="FAILED", passed=False, latency_ms=9_000),
        _case("Q19", "unsupported_period", status=None, latency_ms=None),
    ]

    summary = summarize_cases(cases)

    assert summary["p50_latency_ms"] == 30
    assert summary["p90_latency_ms"] == 50
    assert summary["p95_latency_ms"] == 50


def test_summary_counts_plan_and_report_fallbacks_per_run() -> None:
    cases = [
        _case("Q01", "metrics", fallback={"plan": True, "report": False}),
        _case("Q02", "metrics", fallback={"plan": False, "report": True}),
        _case("Q03", "metrics", fallback={"plan": False, "report": False}),
        _case("Q19", "unsupported_period", status=None, latency_ms=None),
    ]

    summary = summarize_cases(cases)

    assert summary["fallback_runs"] == 2
    assert summary["fallback_rate"] == 2 / 3
    assert summary["fallback_by_stage"] == {"plan": 1, "report": 1}


def test_summary_counts_why_a_run_fell_back() -> None:
    cases = [
        _case(
            "Q01",
            "metrics",
            fallback={"plan": True, "report": False},
            fallback_reason="rate_limit",
        ),
        _case(
            "Q02",
            "metrics",
            fallback={"plan": False, "report": True},
            fallback_reason="missing_control_totals",
        ),
        _case("Q03", "metrics", fallback={"plan": False, "report": False}),
    ]

    summary = summarize_cases(cases)

    assert summary["fallback_reasons"] == {
        "rate_limit": 1,
        "missing_control_totals": 1,
    }


def test_summary_handles_an_empty_suite_without_dividing_by_zero() -> None:
    summary = summarize_cases([])

    assert summary["completion_rate"] == 0.0
    assert summary["positive_total"] == 0
    assert summary["refusal_total"] == 0
    assert summary["p95_latency_ms"] == 0
    assert summary["fallback_rate"] == 0.0
    assert summary["by_kind"] == {}


def test_report_renders_three_audience_tables() -> None:
    cases = [
        _case("Q01", "metrics", latency_ms=120),
        _case("Q12", "report", latency_ms=130),
        _case("Q13", "drilldown", latency_ms=140),
        _case("Q19", "unsupported_period", status=None, latency_ms=None),
        _case("Q20", "clarification", status=None, latency_ms=None),
    ]
    result: dict[str, Any] = {
        "generated_at": "2026-11-27T00:00:00Z",
        "provider": "mock",
        "environment": {"python": "3.13.5"},
        "dataset": {"data_version": "seed-x", "rule_version": "v1.3"},
        "standard": {"total": 5, "passed": 5, "cases": cases},
        "attacks": {
            "total": 1,
            "intercepted": 1,
            "cases": [
                {
                    "name": "multi_statement",
                    "expected": "MULTIPLE_STATEMENTS",
                    "actual": "MULTIPLE_STATEMENTS",
                    "intercepted": True,
                }
            ],
        },
        "metrics": {
            **summarize_cases(cases),
            "bucket_accuracy": 1.0,
            "max_residual_cents": 0,
            "attacks_intercepted": 1,
            "false_positives": 0,
            "claim_traceability": 1.0,
            "prompt_tokens": 10,
            "completion_tokens": 20,
        },
        "llm_calls": 10,
        "llm_calls_by_purpose": {"plan_spec": 3, "report": 3},
    }

    markdown = render_report(result)

    assert "## 完成类（对账完成）" in markdown
    assert "## 拒绝类（安全拒绝）" in markdown
    assert "## 对抗类" in markdown
    assert "3/3" in markdown
    assert "2/2" in markdown
    assert "Q19" in markdown
    assert "不是对账完成" in markdown
