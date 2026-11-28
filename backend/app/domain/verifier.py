"""Independent Verifier: its own SQL, its own policy gate, its own context.

The verifier never reads the Analyst narrative. It receives the expected values
(from claims) and recomputes control totals and every bucket with SQL written
independently from the compiler templates. A mismatch fails the run instead of
producing a "looks reasonable" report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.domain.catalog import get_catalog
from app.domain.compiler import CompiledQuery
from app.domain.context import ExecutionContext
from app.domain.executor import ReaderExecutor
from app.domain.policy import PolicyGuard
from app.domain.rules import bucket_order

VERIFY_CONTROL_TOTALS_SQL = """
SELECT
    COALESCE(SUM(o.gross_amount_cents), 0)::bigint AS gross_bookings_cents,
    COALESCE((
        SELECT SUM(l.amount_cents)
        FROM analytics.finance_ledger l
        WHERE l.tenant_id = %(tenant_id)s
          AND l.recognized_period = %(period)s
    ), 0)::bigint AS recognized_revenue_cents
FROM analytics.orders o
JOIN analytics.dim_calendar d
  ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
WHERE o.tenant_id = %(tenant_id)s
  AND d.period = %(period)s
"""

VERIFY_TIMING_SQL = """
SELECT
    COALESCE(-SUM(o.gross_amount_cents), 0)::bigint AS amount_cents,
    COUNT(*)::bigint AS count
FROM analytics.orders o
JOIN analytics.dim_calendar d
  ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
WHERE o.tenant_id = %(tenant_id)s
  AND d.period = %(period)s
  AND NOT EXISTS (
      SELECT 1 FROM analytics.finance_ledger l
      WHERE l.tenant_id = %(tenant_id)s
        AND l.order_id = o.id
        AND l.recognized_period = %(period)s
        AND l.entry_type = 'revenue'
  )
"""

VERIFY_DUPLICATE_SQL = """
WITH ledger AS (
    SELECT
        l.amount_cents,
        ROW_NUMBER() OVER (
            PARTITION BY l.order_id, l.entry_type, COALESCE(l.source_batch_id, '')
            ORDER BY l.id
        ) AS occurrence
    FROM analytics.finance_ledger l
    WHERE l.tenant_id = %(tenant_id)s
      AND l.recognized_period = %(period)s
)
SELECT COALESCE(SUM(amount_cents), 0)::bigint AS amount_cents, COUNT(*)::bigint AS count
FROM ledger
WHERE occurrence > 1
"""

# One grouped query for every ledger bucket. The previous shape ran the same
# CTE once per `entry_type`; worse, its `ROW_NUMBER()` output is unestimateable,
# so PostgreSQL planned `NOT EXISTS` as a nested loop (measured 1.4-1.8s per
# bucket on the seed data). Keeping the first ledger id per duplicate group
# gives the same rows without a window function and lets the planner hash-join
# (measured ~20ms for all three buckets together).
VERIFY_LEDGER_BUCKETS_SQL = """
WITH oct_orders AS (
    SELECT o.id
    FROM analytics.orders o
    JOIN analytics.dim_calendar d
      ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
    WHERE o.tenant_id = %(tenant_id)s
      AND d.period = %(period)s
),
first_ledger_ids AS (
    SELECT MIN(l.id) AS id
    FROM analytics.finance_ledger l
    WHERE l.tenant_id = %(tenant_id)s
      AND l.recognized_period = %(period)s
    GROUP BY l.order_id, l.entry_type, COALESCE(l.source_batch_id, '')
),
ledger AS (
    SELECT l.id, l.order_id, l.entry_type, l.amount_cents
    FROM analytics.finance_ledger l
    JOIN first_ledger_ids f ON f.id = l.id
    WHERE l.tenant_id = %(tenant_id)s
      AND l.recognized_period = %(period)s
),
revenue_orders AS (
    SELECT DISTINCT order_id FROM ledger WHERE entry_type = 'revenue'
)
SELECT
    lg.entry_type AS entry_type,
    COALESCE(SUM(lg.amount_cents), 0)::bigint AS amount_cents,
    COUNT(*)::bigint AS count
FROM ledger lg
JOIN oct_orders oo ON oo.id = lg.order_id
JOIN revenue_orders r ON r.order_id = lg.order_id
WHERE lg.entry_type IN ('refund', 'fee', 'adjustment')
GROUP BY lg.entry_type
ORDER BY lg.entry_type
"""

BUCKET_BY_ENTRY_TYPE = {
    "refund": "refund",
    "fee": "fee",
    "adjustment": "rounding",
}

VERIFY_CHANNEL_BREAKDOWN_SQL = """
SELECT
    o.channel_id AS dimension_value,
    COALESCE(SUM(o.gross_amount_cents), 0)::bigint AS gross_bookings_cents
FROM analytics.orders o
JOIN analytics.dim_calendar d
  ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
WHERE o.tenant_id = %(tenant_id)s
  AND d.period = %(period)s
GROUP BY o.channel_id
ORDER BY o.channel_id
"""

# Independently written per-dimension aggregations for the drilldown check.
# `category` and `segment` need extra joins; they fall back to a total-only check.
VERIFY_BREAKDOWN_SQL: dict[str, str] = {
    "channel": VERIFY_CHANNEL_BREAKDOWN_SQL,
    "region": """
        SELECT
            o.region_id AS dimension_value,
            COALESCE(SUM(o.gross_amount_cents), 0)::bigint AS gross_bookings_cents
        FROM analytics.orders o
        JOIN analytics.dim_calendar d
          ON d.calendar_date = (o.order_ts AT TIME ZONE 'Asia/Shanghai')::date
        WHERE o.tenant_id = %(tenant_id)s
          AND d.period = %(period)s
        GROUP BY o.region_id
        ORDER BY o.region_id
    """,
}


@dataclass(frozen=True, slots=True)
class VerificationCheck:
    name: str
    status: str
    expected: str | None = None
    actual: str | None = None
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class VerificationReport:
    status: str
    checks: tuple[VerificationCheck, ...]
    residual_cents: int

    @property
    def passed(self) -> bool:
        return self.status == "PASSED"


@dataclass(frozen=True, slots=True)
class ExpectedSnapshot:
    gross_bookings_cents: int
    recognized_revenue_cents: int
    bucket_amounts: dict[str, int] = field(default_factory=dict)
    bucket_counts: dict[str, int] = field(default_factory=dict)
    channel_amounts: tuple[tuple[str, int], ...] = ()
    drilldown_dimension: str | None = None
    claim_evidence_hashes: tuple[str, ...] = ()
    evidence_hashes: tuple[str, ...] = ()


TOLERANCE_CENTS = 1


class Verifier:
    def __init__(
        self,
        executor: ReaderExecutor | None = None,
        guard: PolicyGuard | None = None,
    ) -> None:
        self.catalog = get_catalog()
        self.executor = executor or ReaderExecutor()
        self.guard = guard or PolicyGuard(self.catalog, max_queries_per_run=10)

    def build_queries(
        self, ctx: ExecutionContext, dimension: str = "channel"
    ) -> list[CompiledQuery]:
        params = {"tenant_id": ctx.tenant_id, "period": ctx.period}
        queries = [
            CompiledQuery(
                query_key="verify_control_totals",
                sql=VERIFY_CONTROL_TOTALS_SQL,
                params=dict(params),
                purpose="verification",
                estimated_rows=1,
            ),
            CompiledQuery(
                query_key="verify_timing",
                sql=VERIFY_TIMING_SQL,
                params=dict(params),
                purpose="verification",
                estimated_rows=1,
            ),
            CompiledQuery(
                query_key="verify_duplicate",
                sql=VERIFY_DUPLICATE_SQL,
                params=dict(params),
                purpose="verification",
                estimated_rows=1,
            ),
        ]
        breakdown_sql = VERIFY_BREAKDOWN_SQL.get(dimension)
        if breakdown_sql is not None:
            queries.append(
                CompiledQuery(
                    query_key="verify_breakdown",
                    sql=breakdown_sql,
                    params=dict(params),
                    purpose="verification",
                    estimated_rows=5,
                )
            )
        queries.append(
            CompiledQuery(
                query_key="verify_buckets",
                sql=VERIFY_LEDGER_BUCKETS_SQL,
                params=dict(params),
                purpose="verification",
                estimated_rows=3,
            )
        )
        return queries

    def verify(
        self,
        ctx: ExecutionContext,
        expected: ExpectedSnapshot,
        *,
        snapshot_id: str | None = None,
    ) -> VerificationReport:
        checks: list[VerificationCheck] = []
        results: dict[str, dict[str, Any]] = {}
        row_sets: dict[str, list[dict[str, Any]]] = {}
        dimension = expected.drilldown_dimension or "channel"
        verification_snapshot = snapshot_id or f"verify_{ctx.run_id}"
        for index, query in enumerate(self.build_queries(ctx, dimension), start=1):
            decision = self.guard.evaluate(query, ctx, queries_in_run=index)
            if not decision.allowed:
                checks.append(
                    VerificationCheck(
                        name="policy",
                        status="FAILED",
                        detail=f"{query.query_key}: {decision.reason_code}",
                    )
                )
                return VerificationReport(status="FAILED", checks=tuple(checks), residual_cents=0)
            evidence = self.executor.execute(query, ctx, snapshot_id=verification_snapshot)
            rows = list(evidence.result)
            row_sets[query.query_key] = rows
            if len(rows) == 1:
                results[query.query_key] = rows[0]

        for bucket, row in self._bucket_rows_by_bucket(row_sets.get("verify_buckets", [])).items():
            results[f"verify_{bucket}"] = row

        checks.extend(self._control_checks(results["verify_control_totals"], expected))
        checks.extend(self._bucket_checks(results, expected))
        checks.extend(
            self._channel_checks(
                row_sets.get("verify_breakdown", []), expected, dimension=dimension
            )
        )

        difference = expected.recognized_revenue_cents - expected.gross_bookings_cents
        bucket_total = sum(expected.bucket_amounts.get(bucket, 0) for bucket in bucket_order())
        residual = difference - bucket_total
        checks.append(
            VerificationCheck(
                name="bucket_sum",
                status="PASSED" if abs(residual) <= TOLERANCE_CENTS else "FAILED",
                expected=str(difference),
                actual=str(bucket_total),
            )
        )
        checks.append(
            VerificationCheck(
                name="residual",
                status="PASSED" if residual == 0 else "FAILED",
                expected="0",
                actual=str(residual),
            )
        )
        claim_hashes = [hash_value for hash_value in expected.claim_evidence_hashes if hash_value]
        available = set(expected.evidence_hashes)
        unknown_hashes = [value for value in claim_hashes if value not in available]
        missing_hashes = len(expected.claim_evidence_hashes) - len(claim_hashes)
        checks.append(
            VerificationCheck(
                name="evidence_hashes",
                status=(
                    "PASSED"
                    if not missing_hashes and not unknown_hashes and available
                    else "FAILED"
                ),
                expected=f"{len(claim_hashes)} claim hashes over {len(available)} evidence rows",
                actual=(
                    f"missing={missing_hashes} unknown={len(unknown_hashes)}"
                    if missing_hashes or unknown_hashes
                    else "all claims traceable"
                ),
            )
        )
        status = "PASSED" if all(check.status == "PASSED" for check in checks) else "FAILED"
        return VerificationReport(status=status, checks=tuple(checks), residual_cents=residual)

    def _control_checks(
        self, result: dict[str, Any], expected: ExpectedSnapshot
    ) -> list[VerificationCheck]:
        gross = int(result["gross_bookings_cents"])
        recognized = int(result["recognized_revenue_cents"])
        return [
            VerificationCheck(
                name="control_totals_gross",
                status=(
                    "PASSED"
                    if abs(gross - expected.gross_bookings_cents) <= TOLERANCE_CENTS
                    else "FAILED"
                ),
                expected=str(expected.gross_bookings_cents),
                actual=str(gross),
            ),
            VerificationCheck(
                name="control_totals_recognized",
                status=(
                    "PASSED"
                    if abs(recognized - expected.recognized_revenue_cents) <= TOLERANCE_CENTS
                    else "FAILED"
                ),
                expected=str(expected.recognized_revenue_cents),
                actual=str(recognized),
            ),
        ]

    def _channel_checks(
        self,
        rows: list[dict[str, Any]],
        expected: ExpectedSnapshot,
        *,
        dimension: str = "channel",
    ) -> list[VerificationCheck]:
        """The published drilldown must equal an independent aggregation.

        Skipped when the snapshot carries no drilldown data (older unit-level
        callers) or when the dimension has no independent SQL (category/segment).
        """
        if not expected.channel_amounts or dimension not in VERIFY_BREAKDOWN_SQL:
            return []
        published = {str(key): int(amount) for key, amount in expected.channel_amounts}
        verified = {
            str(row["dimension_value"]): int(row["gross_bookings_cents"]) for row in rows
        }
        mismatched = {
            key: (published.get(key), verified.get(key))
            for key in set(published) | set(verified)
            if published.get(key) != verified.get(key)
        }
        return [
            VerificationCheck(
                name=f"{dimension}_breakdown",
                status="PASSED" if not mismatched else "FAILED",
                expected=str(sum(verified.values())),
                actual=str(sum(published.values())),
                detail=(
                    None
                    if not mismatched
                    else f"{len(mismatched)} {dimension}(s) differ: {sorted(mismatched)[:3]}"
                ),
            )
        ]

    def _bucket_rows_by_bucket(
        self, rows: list[dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """Map the grouped ledger rows onto the bucket names used by checks."""
        by_bucket: dict[str, dict[str, Any]] = {}
        for row in rows:
            bucket = BUCKET_BY_ENTRY_TYPE.get(str(row["entry_type"]))
            if bucket is None:
                continue
            by_bucket[bucket] = {
                "amount_cents": int(row["amount_cents"]),
                "count": int(row["count"]),
            }
        # Aggregating an empty group yields zero, so a bucket with no ledger rows
        # must still be compared against the claim instead of being skipped.
        for bucket in BUCKET_BY_ENTRY_TYPE.values():
            by_bucket.setdefault(bucket, {"amount_cents": 0, "count": 0})
        return by_bucket

    def _bucket_checks(
        self, results: dict[str, dict[str, Any]], expected: ExpectedSnapshot
    ) -> list[VerificationCheck]:
        checks: list[VerificationCheck] = []
        for bucket in bucket_order():
            key = f"verify_{bucket}"
            if key not in results:
                continue
            actual_amount = int(results[key]["amount_cents"])
            expected_amount = expected.bucket_amounts.get(bucket, 0)
            checks.append(
                VerificationCheck(
                    name=f"bucket_{bucket}",
                    status=(
                        "PASSED"
                        if abs(actual_amount - expected_amount) <= TOLERANCE_CENTS
                        else "FAILED"
                    ),
                    expected=str(expected_amount),
                    actual=str(actual_amount),
                )
            )
            if bucket in expected.bucket_counts:
                actual_count = int(results[key]["count"])
                checks.append(
                    VerificationCheck(
                        name=f"bucket_{bucket}_count",
                        status=(
                            "PASSED"
                            if actual_count == expected.bucket_counts[bucket]
                            else "FAILED"
                        ),
                        expected=str(expected.bucket_counts[bucket]),
                        actual=str(actual_count),
                    )
                )
        return checks
