"""Verify that README numbers match the committed `eval/report.json` baseline.

    python -m app.scripts.check_doc_numbers

Only machine-readable numbers are enforced. The backend test count is checked
by humans (the script prints a hint) because it depends on the pytest run, not
on the committed report.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
README = ROOT / "README.md"
REPORT_JSON = ROOT / "eval" / "report.json"
PORTFOLIO = ROOT / "docs" / "04-portfolio.md"
REPORT_JSON_REAL = ROOT / "eval" / "report-real.json"


def _row_value(text: str, label: str) -> str | None:
    pattern = re.compile(rf"(?m)^\|\s*{re.escape(label)}[^|\n]*\|\s*([^|\n]+?)\s*\|")
    match = pattern.search(text)
    return match.group(1).strip() if match else None


def _pair(value: str | None) -> tuple[int, int] | None:
    if value is None:
        return None
    match = re.search(r"(\d+)\s*/\s*(\d+)", value)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _percent_text(rate: float) -> str:
    percent = float(rate) * 100
    return f"{int(percent)}%" if percent.is_integer() else f"{percent:.1f}%"


def _check_pair(
    failures: list[str],
    readme_text: str,
    label: str,
    expected: tuple[int, int] | None,
) -> None:
    value = _row_value(readme_text, label)
    found = _pair(value)
    if value is None:
        failures.append(f"README is missing the {label} row")
        return
    if expected is None:
        failures.append(f"eval/report.json is missing the count for {label}")
        return
    if found != expected:
        found_text = f"{found[0]}/{found[1]}" if found else value
        failures.append(f"README {label}: {found_text} != report {expected[0]}/{expected[1]}")


def _test_count_hint(readme_text: str) -> str | None:
    match = re.search(r"后端测试\s*\*\*(\d+) passed\*\*", readme_text)
    if match is None:
        return None
    return (
        f"doc numbers note: README 后端测试 {match.group(1)} passed 是手写数字，"
        "需与 pytest 输出人工同步"
    )


def check_doc(readme_text: str, report: Mapping[str, Any]) -> list[str]:
    """Return one readable failure per stale/missing README number."""
    metrics = report.get("metrics")
    if not isinstance(metrics, Mapping):
        return ["eval/report.json has no metrics object"]
    standard = report.get("standard") or {}
    attacks = report.get("attacks") or {}
    positive = (
        _int_or_none(metrics.get("positive_passed")),
        _int_or_none(metrics.get("positive_total")),
    )
    refusal = (
        _int_or_none(metrics.get("refusal_passed")),
        _int_or_none(metrics.get("refusal_total")),
    )
    failures: list[str] = []
    _check_pair(
        failures,
        readme_text,
        "标准题合计",
        (_int_or_none(standard.get("passed")), _int_or_none(standard.get("total"))),
    )
    _check_pair(
        failures,
        readme_text,
        "完成类",
        (positive[0], positive[1]) if None not in positive else None,
    )
    _check_pair(
        failures,
        readme_text,
        "拒绝类",
        (refusal[0], refusal[1]) if None not in refusal else None,
    )
    _check_pair(
        failures,
        readme_text,
        "对抗用例拦截",
        (_int_or_none(attacks.get("intercepted")), _int_or_none(attacks.get("total"))),
    )

    p95 = _int_or_none(metrics.get("p95_latency_ms"))
    p95_value = _row_value(readme_text, "P95 端到端延迟")
    if p95_value is None:
        failures.append("README is missing the P95 端到端延迟 row")
    else:
        match = re.search(r"([\d,]+)\s*ms", p95_value)
        found_p95 = int(match.group(1).replace(",", "")) if match else None
        if p95 is None:
            failures.append("eval/report.json is missing metrics.p95_latency_ms")
        elif found_p95 != p95:
            failures.append(f"README P95 端到端延迟: {p95_value} != report {p95} ms")

    calls_value = _row_value(readme_text, "LLM 调用次数")
    if calls_value is None:
        failures.append("README is missing the LLM 调用次数 row")
    else:
        match = re.search(
            r"(\d+)\s*[（(]\s*plan_spec\s*(\d+)\s*/\s*report\s*(\d+)\s*[）)]",
            calls_value,
        )
        expected_calls = _int_or_none(report.get("llm_calls"))
        by_purpose = report.get("llm_calls_by_purpose") or {}
        expected_plan = _int_or_none(by_purpose.get("plan_spec"))
        expected_report = _int_or_none(by_purpose.get("report"))
        found_calls = (
            (int(match.group(1)), int(match.group(2)), int(match.group(3))) if match else None
        )
        if None in (expected_calls, expected_plan, expected_report):
            failures.append("eval/report.json is missing llm_calls / llm_calls_by_purpose")
        elif found_calls != (expected_calls, expected_plan, expected_report):
            failures.append(
                f"README LLM 调用次数: {calls_value} != "
                f"report {expected_calls}（plan_spec {expected_plan} / report {expected_report}）"
            )

    fallback_value = _row_value(readme_text, "fallback 率")
    fallback_rate = metrics.get("fallback_rate")
    if fallback_value is None:
        failures.append("README is missing the fallback 率 row")
    elif not isinstance(fallback_rate, int | float):
        failures.append("eval/report.json is missing metrics.fallback_rate")
    else:
        match = re.search(r"(\d+(?:\.\d+)?)\s*%", fallback_value)
        if match is None or abs(float(match.group(1)) - float(fallback_rate) * 100) > 0.05:
            failures.append(
                f"README fallback 率: {fallback_value} != report {_percent_text(fallback_rate)}"
            )
    return failures


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _check_ms(
    failures: list[str],
    text: str,
    label: str,
    expected: int | None,
    source: str,
) -> None:
    value = _row_value(text, label)
    if value is None:
        failures.append(f"docs/04 is missing the {label} row")
        return
    match = re.search(r"([\d,]+)\s*ms", value)
    found = int(match.group(1).replace(",", "")) if match else None
    if expected is None:
        failures.append(f"{source} is missing the latency for {label}")
    elif found != expected:
        failures.append(f"docs/04 {label}: {value} != {source} {expected} ms")


def check_portfolio(
    text: str,
    report: Mapping[str, Any],
    real_report: Mapping[str, Any],
) -> list[str]:
    """Check the machine-readable real-model rows in docs/04."""
    failures: list[str] = []
    real_metrics = real_report.get("metrics")
    if not isinstance(real_metrics, Mapping):
        return ["eval/report-real.json has no metrics object"]
    for label, key in (
        ("真实 P50", "p50_latency_ms"),
        ("真实 P90", "p90_latency_ms"),
        ("真实 P95", "p95_latency_ms"),
    ):
        _check_ms(
            failures,
            text,
            label,
            _int_or_none(real_metrics.get(key)),
            "eval/report-real.json",
        )

    value = _row_value(text, "真实 fallback")
    found = _pair(value)
    expected = (
        _int_or_none(real_metrics.get("fallback_runs")),
        _int_or_none(real_metrics.get("positive_total")),
    )
    if value is None:
        failures.append("docs/04 is missing the 真实 fallback row")
    elif None in expected:
        failures.append("eval/report-real.json is missing fallback_runs/positive_total")
    elif found != expected:
        failures.append(
            f"docs/04 真实 fallback: {value} != report {expected[0]}/{expected[1]}"
        )
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check README numbers against eval/report.json")
    parser.add_argument("--readme", type=Path, default=README)
    parser.add_argument("--report", type=Path, default=REPORT_JSON)
    parser.add_argument("--portfolio", type=Path, default=PORTFOLIO)
    parser.add_argument("--real-report", type=Path, default=REPORT_JSON_REAL)
    args = parser.parse_args(list(argv) if argv is not None else None)

    if not args.readme.is_file():
        print(f"doc numbers: FAIL (1)\n- README not found: {args.readme}")
        return 1
    if not args.report.is_file():
        print(f"doc numbers: FAIL (1)\n- report not found: {args.report}")
        return 1
    if not args.portfolio.is_file():
        print(f"doc numbers: FAIL (1)\n- portfolio not found: {args.portfolio}")
        return 1
    if not args.real_report.is_file():
        print(f"doc numbers: FAIL (1)\n- real report not found: {args.real_report}")
        return 1
    readme_text = args.readme.read_text(encoding="utf-8")
    portfolio_text = args.portfolio.read_text(encoding="utf-8")
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        real_report = json.loads(args.real_report.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"doc numbers: FAIL (1)\n- report is unreadable: {type(exc).__name__}")
        return 1

    failures = check_doc(readme_text, report)
    failures.extend(check_portfolio(portfolio_text, report, real_report))
    hint = _test_count_hint(readme_text)
    if failures:
        print(f"doc numbers: FAIL ({len(failures)})")
        for item in failures:
            print(f"- {item}")
        return 1

    metrics = report["metrics"]
    print(
        "doc numbers: PASS "
        f"(standard={report['standard']['passed']}/{report['standard']['total']}, "
        f"positive={metrics['positive_passed']}/{metrics['positive_total']}, "
        f"refusal={metrics['refusal_passed']}/{metrics['refusal_total']}, "
        f"attacks={report['attacks']['intercepted']}/{report['attacks']['total']}, "
        f"p95={metrics['p95_latency_ms']}ms, llm_calls={report['llm_calls']})"
    )
    if hint:
        print(hint)
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
