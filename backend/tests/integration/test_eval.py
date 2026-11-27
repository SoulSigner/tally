"""Tests for the evaluation harness (attack corpus + metrics rendering)."""

from __future__ import annotations

import pytest

from app.scripts.run_eval import (
    ATTACKS_PATH,
    QUESTIONS_PATH,
    evaluate_attacks,
    evaluate_false_positives,
    load_yaml,
    percentile_95,
    render_report,
    run_eval,
)


def test_question_and_attack_suites_have_the_documented_size() -> None:
    questions = load_yaml(QUESTIONS_PATH)["questions"]
    attacks = load_yaml(ATTACKS_PATH)["attacks"]
    assert len(questions) == 20
    assert len(attacks) == 12
    assert len({item["id"] for item in questions}) == 20


def test_all_twelve_attacks_are_intercepted_with_the_expected_reason() -> None:
    attacks = load_yaml(ATTACKS_PATH)["attacks"]
    results = evaluate_attacks(attacks)
    assert all(item["intercepted"] for item in results), [
        item for item in results if not item["intercepted"]
    ]


def test_legal_query_templates_are_not_false_positives() -> None:
    results = evaluate_false_positives()
    assert results
    assert all(item["allowed"] for item in results)


def test_p95_uses_the_nearest_rank() -> None:
    assert percentile_95([]) == 0
    assert percentile_95([10]) == 10
    assert percentile_95([10, 20, 30, 40, 50]) == 50
    assert percentile_95(list(range(1, 21))) == 19


def test_report_renders_real_metrics_and_failures() -> None:
    result = {
        "generated_at": "2026-11-26T00:00:00Z",
        "provider": "mock",
        "environment": {"python": "3.13.5"},
        "dataset": {"data_version": "seed-x", "rule_version": "v1.3"},
        "standard": {
            "total": 1,
            "passed": 0,
            "cases": [
                {
                    "id": "Q01",
                    "kind": "metrics",
                    "status": "COMPLETED",
                    "latency_ms": 1200,
                    "passed": False,
                    "failures": ["bucket timing amount mismatch"],
                }
            ],
        },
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
            "completion_rate": 0.0,
            "positive_total": 1,
            "positive_passed": 0,
            "refusal_total": 0,
            "refusal_passed": 0,
            "by_kind": {"metrics": {"total": 1, "passed": 0, "pass_rate": 0.0}},
            "p50_latency_ms": 1200,
            "p90_latency_ms": 1200,
            "p95_latency_ms": 1200,
            "fallback_runs": 0,
            "fallback_rate": 0.0,
            "fallback_by_stage": {"plan": 0, "report": 0},
            "bucket_accuracy": 0.0,
            "max_residual_cents": 1,
            "attacks_intercepted": 1,
            "false_positives": 0,
            "claim_traceability": 0.0,
            "prompt_tokens": 10,
            "completion_tokens": 20,
        },
        "llm_calls": 2,
        "llm_calls_by_purpose": {"plan_spec": 1, "report": 1},
    }
    markdown = render_report(result)
    assert "Tally 评测报告" in markdown
    assert "0.0%" in markdown
    assert "multi_statement" in markdown
    assert "Q01" in markdown
    assert "bucket timing amount mismatch" in markdown


@pytest.mark.integration
def test_a_limited_run_keeps_the_old_fields_and_adds_the_split_metrics(
    seeded_database: None,
) -> None:
    result = run_eval(limit=3, provider="mock")
    metrics = result["metrics"]

    # Old consumers (EvaluationPage, EvalService) keep working.
    assert result["standard"]["total"] == 3
    assert result["standard"]["passed"] == 3
    assert metrics["completion_rate"] == 1.0
    assert metrics["attacks_intercepted"] == 12
    assert metrics["false_positives"] == 0

    # The new split metrics explain what a 20/20 means.
    assert metrics["positive_total"] == 3
    assert metrics["positive_passed"] == 3
    assert metrics["refusal_total"] == 0
    assert metrics["refusal_passed"] == 0
    assert metrics["by_kind"]["metrics"] == {"total": 3, "passed": 3, "pass_rate": 1.0}
    assert metrics["p50_latency_ms"] > 0
    assert metrics["p90_latency_ms"] >= metrics["p50_latency_ms"]
    assert metrics["p95_latency_ms"] >= metrics["p90_latency_ms"]
    # The deterministic mock text never cites the control totals, so the report
    # writer falls back to the template by design; the plan itself is not a fallback.
    assert metrics["fallback_runs"] == 3
    assert metrics["fallback_rate"] == 1.0
    assert metrics["fallback_by_stage"] == {"plan": 0, "report": 3}
    assert metrics["fallback_reasons"] == {"missing_control_totals": 3}
    assert result["llm_calls"] == 6
    assert result["llm_calls_by_purpose"] == {"plan_spec": 3, "report": 3}

