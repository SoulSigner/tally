"""Independent standard-answer oracle.

This script is deliberately outside the agent pipeline: it talks to PostgreSQL
with the admin connection, computes control totals and the five buckets with its
own SQL, and writes `eval/golden.json`. It must not import `app.domain`,
`app.seed`, `app.graph`, `app.services` or `app.api`, so a bug in the agent (or in
the generator's in-memory model) cannot silently become the "correct" answer.

    $env:PYTHONPATH="backend"
    python -m app.scripts.build_golden
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import psycopg

from app.config import get_settings

DEFAULT_PERIOD = "2026-10"
GOLDEN_PATH = Path(__file__).resolve().parents[3] / "eval" / "golden.json"

CONTROL_TOTALS_SQL = """
SELECT
    (
        SELECT COALESCE(SUM(o.gross_amount_cents), 0)::bigint
        FROM analytics.orders o
        JOIN analytics.dim_calendar d
          ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
        WHERE o.tenant_id = %(tenant_id)s
          AND d.period = %(period)s
    ) AS gross_bookings_cents,
    (
        SELECT COALESCE(SUM(l.amount_cents), 0)::bigint
        FROM analytics.finance_ledger l
        WHERE l.tenant_id = %(tenant_id)s
          AND l.recognized_period = %(period)s
    ) AS recognized_revenue_cents
"""


def bridge_sql() -> str:
    return """
WITH oct_orders AS (
    SELECT o.id, o.gross_amount_cents
    FROM analytics.orders o
    JOIN analytics.dim_calendar d
      ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
    WHERE o.tenant_id = %(tenant_id)s
      AND d.period = %(period)s
),
ledger AS (
    SELECT
        l.*,
        ROW_NUMBER() OVER (
            PARTITION BY l.order_id, l.entry_type, COALESCE(l.source_batch_id, '')
            ORDER BY l.id
        ) AS occurrence
    FROM analytics.finance_ledger l
    WHERE l.tenant_id = %(tenant_id)s
      AND l.recognized_period = %(period)s
),
timing AS (
    SELECT oo.id, oo.gross_amount_cents
    FROM oct_orders oo
    WHERE NOT EXISTS (
        SELECT 1 FROM ledger lg
        WHERE lg.order_id = oo.id
          AND lg.occurrence = 1
          AND lg.entry_type = 'revenue'
    )
),
attributed AS (
    SELECT lg.*
    FROM ledger lg
    WHERE lg.order_id IN (SELECT id FROM oct_orders)
      AND lg.order_id NOT IN (SELECT id FROM timing)
)
SELECT
    (SELECT COALESCE(-SUM(gross_amount_cents), 0)::bigint FROM timing) AS timing_cents,
    (SELECT COUNT(*) FROM timing) AS timing_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed WHERE occurrence > 1)
        AS duplicate_cents,
    (SELECT COUNT(*) FROM attributed WHERE occurrence > 1) AS duplicate_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'refund') AS refund_cents,
    (SELECT COUNT(*) FROM attributed WHERE occurrence = 1 AND entry_type = 'refund')
        AS refund_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'fee') AS fee_cents,
    (SELECT COUNT(*) FROM attributed WHERE occurrence = 1 AND entry_type = 'fee')
        AS fee_count,
    (SELECT COALESCE(SUM(amount_cents), 0)::bigint FROM attributed
        WHERE occurrence = 1 AND entry_type = 'adjustment') AS rounding_cents,
    (SELECT COUNT(*) FROM attributed WHERE occurrence = 1 AND entry_type = 'adjustment')
        AS rounding_count
"""


RULE_SQL = """
SELECT bucket, priority, owner
FROM analytics.reconciliation_rules
WHERE version = %(rule_version)s AND active
ORDER BY priority
"""

META_SQL = """
SELECT key, value FROM platform.app_meta WHERE key IN ('rule_version', 'data_version')
"""


def _dsn() -> str:
    url = get_settings().admin_database_url
    return url.replace("postgresql+psycopg://", "postgresql://")


def _scalars(conn: psycopg.Connection[Any], sql: str, params: dict[str, Any]) -> dict[str, Any]:
    cursor = conn.execute(sql, params)
    row = cursor.fetchone()
    assert row is not None
    return {description.name: value for description, value in zip(cursor.description, row, strict=True)}


def build_golden(period: str = DEFAULT_PERIOD) -> dict[str, Any]:
    """Compute the standard answer for every seeded tenant."""
    with psycopg.connect(_dsn()) as conn:
        meta = dict(conn.execute(META_SQL).fetchall())
        rule_version = meta.get("rule_version")
        if not rule_version:
            raise RuntimeError("platform.app_meta.rule_version is missing; run the seed first")
        rules = conn.execute(RULE_SQL, {"rule_version": rule_version}).fetchall()
        tenants = [row[0] for row in conn.execute("SELECT tenant_id FROM analytics.dim_tenant ORDER BY tenant_id").fetchall()]
        if not tenants:
            raise RuntimeError("no tenants found; run the seed first")

        golden: dict[str, Any] = {
            "period": period,
            "currency": "CNY",
            "rule_version": rule_version,
            "data_version": meta.get("data_version"),
            "source": "independent SQL over analytics.orders + analytics.finance_ledger (no app.domain imports)",
            "tenants": {},
        }
        for tenant_id in tenants:
            params = {"tenant_id": tenant_id, "period": period}
            totals = _scalars(conn, CONTROL_TOTALS_SQL, params)
            bridge = _scalars(conn, bridge_sql(), params)
            buckets = [
                {
                    "bucket": "timing",
                    "amount_cents": bridge["timing_cents"],
                    "count": bridge["timing_count"],
                },
                {
                    "bucket": "duplicate",
                    "amount_cents": bridge["duplicate_cents"],
                    "count": bridge["duplicate_count"],
                },
                {
                    "bucket": "refund",
                    "amount_cents": bridge["refund_cents"],
                    "count": bridge["refund_count"],
                },
                {
                    "bucket": "fee",
                    "amount_cents": bridge["fee_cents"],
                    "count": bridge["fee_count"],
                },
                {
                    "bucket": "rounding",
                    "amount_cents": bridge["rounding_cents"],
                    "count": bridge["rounding_count"],
                },
            ]
            owner_by_bucket = {bucket: owner for bucket, _priority, owner in rules}
            priority_by_bucket = {bucket: priority for bucket, priority, _owner in rules}
            for bucket in buckets:
                bucket["owner"] = owner_by_bucket[bucket["bucket"]]
                bucket["priority"] = priority_by_bucket[bucket["bucket"]]
            difference = totals["recognized_revenue_cents"] - totals["gross_bookings_cents"]
            bucket_total = sum(bucket["amount_cents"] for bucket in buckets)
            residual = difference - bucket_total
            golden["tenants"][tenant_id] = {
                "gross_bookings_cents": totals["gross_bookings_cents"],
                "recognized_revenue_cents": totals["recognized_revenue_cents"],
                "difference_cents": difference,
                "buckets": buckets,
                "bucket_total_cents": bucket_total,
                "residual_cents": residual,
            }
            if residual != 0:
                raise RuntimeError(
                    f"reconciliation residual for {tenant_id} is {residual} cents, expected 0"
                )
    return golden


def write_golden(golden: dict[str, Any], path: Path = GOLDEN_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(golden, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def summarize(golden: dict[str, Any]) -> str:
    lines: list[str] = []
    for tenant_id, payload in golden["tenants"].items():
        lines.append(
            f"{tenant_id}: gross={payload['gross_bookings_cents']} "
            f"recognized={payload['recognized_revenue_cents']} "
            f"difference={payload['difference_cents']} residual={payload['residual_cents']}"
        )
        for bucket in payload["buckets"]:
            lines.append(
                f"  {bucket['bucket']:<10} {bucket['amount_cents']:>12}  count={bucket['count']}"
            )
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build eval/golden.json from seeded data")
    parser.add_argument("--period", default=DEFAULT_PERIOD)
    args = parser.parse_args(list(argv) if argv is not None else None)
    golden = build_golden(period=args.period)
    path = write_golden(golden)
    print(summarize(golden))
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
