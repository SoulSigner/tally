"""Retention cleanup: delete old terminal runs and idempotency keys.

Business rows age out, the audit trail does not. The script is idempotent and
supports `--dry-run` so an operator can see the blast radius first.

    $env:PYTHONPATH="backend"
    python -m app.scripts.purge_old_runs --days 30 --dry-run
    python -m app.scripts.purge_old_runs --days 30
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from app.services.runs import RunService


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Purge old terminal runs and idempotency keys")
    parser.add_argument("--days", type=int, default=30, help="retention window in days")
    parser.add_argument("--dry-run", action="store_true", help="report without deleting")
    args = parser.parse_args(list(argv) if argv is not None else None)

    report = RunService().purge_expired(retention_days=args.days, dry_run=args.dry_run)
    print(
        f"dry_run={report.dry_run} days={args.days} runs={report.runs}"
        f" events={report.events} evidence={report.evidence} claims={report.claims}"
        f" reports={report.reports} idempotency_keys={report.idempotency_keys}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
