"""Keep the numbers in README in sync with the committed eval baseline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.scripts.check_doc_numbers import check_doc, check_portfolio, main

README_FIXTURE = """
# Tally

后端测试 **627 passed**（含 2 条真实 DeepSeek 用例；默认 pytest 以 marker 排除 llm → 625）。

| 指标 | 实测 |
|---|---|
| 标准题合计（18 完成 + 2 拒绝） | 20/20 |
| 完成类（对账完成，18 题） | 18/18 |
| 拒绝类（不支持期间 / 澄清，2 题） | 2/2 |
| 对抗用例拦截 | 12/12 |
| P95 端到端延迟 | 576 ms |
| LLM 调用次数 | 36（plan_spec 18 / report 18） |
| fallback 率 | 0%（0/18） |
"""

PORTFOLIO_FIXTURE = """
| 指标 | 实测 |
|---|---:|
| 真实 P50 | 7,197 ms |
| 真实 P90 | 12,427 ms |
| 真实 P95 | 13,649 ms |
| 真实 fallback | 3/18（16.7%） |
"""


def _real_report(**overrides: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "provider": "deepseek",
        "metrics": {
            "p50_latency_ms": 7197,
            "p90_latency_ms": 12427,
            "p95_latency_ms": 13649,
            "fallback_runs": 3,
            "positive_total": 18,
        },
    }
    for key, value in overrides.items():
        report[key] = value
    return report


def _report(**overrides: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "provider": "mock",
        "standard": {"total": 20, "passed": 20},
        "attacks": {"total": 12, "intercepted": 12},
        "metrics": {
            "positive_total": 18,
            "positive_passed": 18,
            "refusal_total": 2,
            "refusal_passed": 2,
            "p95_latency_ms": 576,
            "fallback_rate": 0.0,
        },
        "llm_calls": 36,
        "llm_calls_by_purpose": {"plan_spec": 18, "report": 18},
    }
    for key, value in overrides.items():
        report[key] = value
    return report


def test_the_readme_matches_the_committed_baseline() -> None:
    assert check_doc(README_FIXTURE, _report()) == []


def test_the_portfolio_real_numbers_match_the_real_report() -> None:
    assert check_portfolio(PORTFOLIO_FIXTURE, _report(), _real_report()) == []


def test_a_stale_portfolio_p95_is_reported() -> None:
    text = PORTFOLIO_FIXTURE.replace("| 真实 P95 | 13,649 ms |", "| 真实 P95 | 13,842 ms |")

    assert any("真实 P95" in item and "13,842" in item for item in check_portfolio(
        text, _report(), _real_report()
    ))


def test_a_stale_portfolio_fallback_is_reported() -> None:
    text = PORTFOLIO_FIXTURE.replace("| 真实 fallback | 3/18（16.7%） |", "| 真实 fallback | 4/18（22.2%） |")

    assert any("真实 fallback" in item for item in check_portfolio(
        text, _report(), _real_report()
    ))


def test_a_stale_standard_count_is_reported() -> None:
    readme = README_FIXTURE.replace("| 标准题合计（18 完成 + 2 拒绝） | 20/20 |", "| 标准题合计（18 完成 + 2 拒绝） | 19/20 |")

    failures = check_doc(readme, _report())

    assert any("标准题" in item and "19/20" in item and "20/20" in item for item in failures)


def test_a_stale_p95_is_reported() -> None:
    readme = README_FIXTURE.replace("| P95 端到端延迟 | 576 ms |", "| P95 端到端延迟 | 584 ms |")

    failures = check_doc(readme, _report())

    assert any("P95" in item and "584" in item and "576" in item for item in failures)


def test_a_stale_llm_call_count_is_reported() -> None:
    readme = README_FIXTURE.replace(
        "| LLM 调用次数 | 36（plan_spec 18 / report 18） |",
        "| LLM 调用次数 | 54（plan_spec 18 / report 18） |",
    )

    assert any("LLM" in item for item in check_doc(readme, _report()))


def test_a_missing_row_is_reported_instead_of_ignored() -> None:
    readme = README_FIXTURE.replace("| 对抗用例拦截 | 12/12 |\n", "")

    assert any("对抗用例拦截" in item for item in check_doc(readme, _report()))


def test_the_cli_prints_the_manual_test_count_hint(
    tmp_path: Path, capsys: Any
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(README_FIXTURE, encoding="utf-8")
    report = tmp_path / "report.json"
    report.write_text(json.dumps(_report()), encoding="utf-8")

    assert main(["--readme", str(readme), "--report", str(report)]) == 0

    output = capsys.readouterr().out
    assert "doc numbers: PASS" in output
    assert "627 passed" in output
    assert "手写" in output


def test_the_cli_exits_non_zero_on_a_mismatch(
    tmp_path: Path, capsys: Any
) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(
        README_FIXTURE.replace("| 对抗用例拦截 | 12/12 |", "| 对抗用例拦截 | 11/12 |"),
        encoding="utf-8",
    )
    report = tmp_path / "report.json"
    report.write_text(json.dumps(_report()), encoding="utf-8")

    assert main(["--readme", str(readme), "--report", str(report)]) == 1

    output = capsys.readouterr().out
    assert "doc numbers: FAIL" in output
    assert "对抗用例拦截" in output
