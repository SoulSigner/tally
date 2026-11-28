"""Contract tests for the CI quality gates.

The thresholds live in two config files; these tests keep them close to the
measured baseline so a regression cannot silently pass CI.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CI = ROOT / ".github" / "workflows" / "ci.yml"
VITE = ROOT / "frontend" / "vite.config.ts"


def test_backend_coverage_gate_is_at_least_93_percent() -> None:
    match = re.search(r"--cov-fail-under=(\d+)", CI.read_text(encoding="utf-8"))
    assert match is not None
    assert int(match.group(1)) >= 93


def test_frontend_coverage_thresholds_are_close_to_the_measured_baseline() -> None:
    config = VITE.read_text(encoding="utf-8")
    values = {
        key: int(value)
        for key, value in re.findall(
            r"(lines|statements|functions|branches):\s*(\d+)", config
        )
    }

    assert values["lines"] >= 72
    assert values["statements"] >= 72
    assert values["branches"] >= 74
    assert values["functions"] >= 75
