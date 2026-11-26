"""Unit tests for the single grouped SQL that recomputes the ledger buckets.

The verifier used to issue one identical query per ledger bucket, differing only
in the `entry_type` parameter. That made the verification stage re-run the same
CTE three times. The behaviour under test here is the replacement contract: one
round trip covers every ledger bucket, and a bucket without rows is verified as
zero instead of being skipped.
"""

from __future__ import annotations

from app.domain.context import ExecutionContext
from app.domain.verifier import Verifier


def make_ctx() -> ExecutionContext:
    return ExecutionContext(
        run_id="run_verify",
        tenant_id="acme-retail",
        user_id="user_1",
        period="2026-10",
        request_id="req_verify",
    )


def test_ledger_buckets_are_recomputed_in_one_grouped_query() -> None:
    queries = Verifier().build_queries(make_ctx())
    keys = [query.query_key for query in queries]

    assert "verify_buckets" in keys
    assert {"verify_refund", "verify_fee", "verify_rounding"}.isdisjoint(keys)

    bucket_query = next(query for query in queries if query.query_key == "verify_buckets")
    assert set(bucket_query.params) == {"tenant_id", "period"}


def test_a_bucket_without_ledger_rows_is_verified_as_zero() -> None:
    rows = [{"entry_type": "fee", "amount_cents": -3_400_000, "count": 4_325}]

    by_bucket = Verifier()._bucket_rows_by_bucket(rows)  # noqa: SLF001 - unit-level check

    assert by_bucket["refund"] == {"amount_cents": 0, "count": 0}
    assert by_bucket["rounding"] == {"amount_cents": 0, "count": 0}
    assert by_bucket["fee"] == {"amount_cents": -3_400_000, "count": 4_325}
