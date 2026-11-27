"""Read the latest evaluation report produced by `app.scripts.run_eval`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

EVAL_REPORT = Path(__file__).resolve().parents[3] / "eval" / "report.json"


class EvalService:
    def __init__(self, report_path: Path | None = None) -> None:
        self._report_path = report_path or EVAL_REPORT

    def summary(self) -> dict[str, Any] | None:
        if not self._report_path.is_file():
            return None
        data = json.loads(self._report_path.read_text(encoding="utf-8"))
        failures = [
            case for case in data.get("standard", {}).get("cases", []) if not case.get("passed")
        ]
        # The API contract is a flat `dict[str, number]` (the evaluation page
        # reads named scalars). New nested groups stay in eval/report.json.
        raw_metrics = data.get("metrics") or {}
        metrics = {
            key: value
            for key, value in raw_metrics.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
        return {
            "available": True,
            "generated_at": data.get("generated_at"),
            "provider": data.get("provider"),
            "dataset": data.get("dataset"),
            "metrics": metrics or None,
            "standard": {
                "total": data.get("standard", {}).get("total"),
                "passed": data.get("standard", {}).get("passed"),
            },
            "attacks": {
                "total": data.get("attacks", {}).get("total"),
                "intercepted": data.get("attacks", {}).get("intercepted"),
                "cases": data.get("attacks", {}).get("cases", []),
            },
            "false_positives": data.get("false_positives", []),
            "failures": failures,
        }
