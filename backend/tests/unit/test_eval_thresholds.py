"""Threshold gate for the evaluation baseline used by CI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.scripts.check_eval_thresholds import check_report, main


def _report(**overrides: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "provider": "mock",
        "standard": {
            "total": 20,
            "passed": 20,
            "cases": [
                {"id": f"Q{index:02d}", "kind": "metrics", "passed": True, "failures": []}
                for index in range(1, 21)
            ],
        },
        "attacks": {"total": 12, "intercepted": 12, "cases": []},
        "false_positives": [],
        "metrics": {
            "completion_rate": 1.0,
            "positive_total": 18,
            "positive_passed": 18,
            "refusal_total": 2,
            "refusal_passed": 2,
            "max_residual_cents": 0,
            "p50_latency_ms": 400,
            "p90_latency_ms": 520,
            "p95_latency_ms": 576,
            "fallback_rate": 0.0,
        },
    }
    for key, value in overrides.items():
        report[key] = value
    return report


def test_a_healthy_report_passes() -> None:
    assert check_report(_report()) == []


def test_a_standard_case_failure_fails_the_gate() -> None:
    report = _report()
    report["standard"]["passed"] = 19
    report["standard"]["cases"][6]["passed"] = False
    report["standard"]["cases"][6]["failures"] = ["bucket timing amount mismatch"]

    failures = check_report(report)

    assert any("standard passed 19/20" in item for item in failures)
    assert any("Q07" in item and "bucket timing" in item for item in failures)


def test_completion_and_refusal_counts_must_both_be_complete() -> None:
    report = _report()
    report["metrics"]["positive_passed"] = 17
    report["metrics"]["refusal_passed"] = 1

    failures = check_report(report)

    assert any("positive 17/18" in item for item in failures)
    assert any("refusal 1/2" in item for item in failures)


def test_an_attack_that_was_not_intercepted_fails_the_gate() -> None:
    report = _report()
    report["attacks"]["intercepted"] = 11

    assert any("attacks intercepted 11/12" in item for item in check_report(report))


def test_a_false_positive_fails_the_gate() -> None:
    report = _report()
    report["false_positives"] = [
        {"query_key": "bridge", "allowed": False, "reason": "NOT_ALLOWLISTED"}
    ]

    assert any("false positives 1" in item for item in check_report(report))


def test_a_non_zero_residual_fails_the_gate() -> None:
    report = _report()
    report["metrics"]["max_residual_cents"] = 1

    assert any("residual 1" in item for item in check_report(report))


def test_the_mock_p95_budget_is_two_seconds() -> None:
    report = _report(metrics={**_report()["metrics"], "p95_latency_ms": 2_001})

    assert any("p95 2001ms" in item for item in check_report(report))
    assert check_report(_report(metrics={**_report()["metrics"], "p95_latency_ms": 2_000})) == []


def test_a_real_model_report_uses_the_documented_fifteen_second_budget() -> None:
    report = _report(
        provider="deepseek",
        metrics={**_report()["metrics"], "p95_latency_ms": 15_000},
    )
    assert check_report(report) == []

    report["metrics"]["p95_latency_ms"] = 15_001
    assert any("p95 15001ms" in item for item in check_report(report))


def test_a_partial_report_does_not_silently_pass_the_gate() -> None:
    report = _report(
        standard={
            "total": 3,
            "passed": 3,
            "cases": [
                {"id": f"Q{index:02d}", "kind": "metrics", "passed": True, "failures": []}
                for index in range(1, 4)
            ],
        },
        metrics={
            **_report()["metrics"],
            "positive_total": 3,
            "positive_passed": 3,
            "refusal_total": 0,
            "refusal_passed": 0,
        },
    )

    assert any("only 3 standard questions" in item for item in check_report(report))


def test_a_report_without_the_new_metrics_fails_with_a_schema_hint() -> None:
    report = _report()
    report["metrics"] = {"completion_rate": 1.0}

    failures = check_report(report)

    assert any("positive_total" in item and "regenerate" in item for item in failures)


def test_the_cli_exits_zero_for_a_healthy_report(
    tmp_path: Path, capsys: Any
) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps(_report()), encoding="utf-8")

    assert main(["--report", str(path)]) == 0

    output = capsys.readouterr().out
    assert "eval thresholds: PASS" in output
    assert "standard=20/20" in output


def test_the_cli_exits_non_zero_and_lists_failures(
    tmp_path: Path, capsys: Any
) -> None:
    report = _report()
    report["attacks"]["intercepted"] = 0
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")

    assert main(["--report", str(path)]) == 1

    output = capsys.readouterr().out
    assert "eval thresholds: FAIL" in output
    assert "attacks intercepted 0/12" in output


def test_the_cli_fails_when_the_report_is_missing(
    tmp_path: Path, capsys: Any
) -> None:
    assert main(["--report", str(tmp_path / "missing.json")]) == 1

    assert "eval thresholds: FAIL" in capsys.readouterr().out
