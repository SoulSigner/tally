"""Integration tests for the independent Verifier against real PostgreSQL."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.domain.compiler import CONTROL_TOTALS_SQL
from app.domain.context import ExecutionContext
from app.domain.policy import PolicyGuard
from app.domain.verifier import (
    VERIFY_CONTROL_TOTALS_SQL,
    VERIFY_DUPLICATE_SQL,
    ExpectedSnapshot,
    Verifier,
)
from app.seed.targets import (
    TARGET_DUPLICATE_CENTS,
    TARGET_FEE_CENTS,
    TARGET_GROSS_BOOKINGS_CENTS,
    TARGET_RECOGNIZED_REVENUE_CENTS,
    TARGET_REFUND_CENTS,
    TARGET_ROUNDING_CENTS,
    TARGET_TIMING_CENTS,
)

pytestmark = pytest.mark.integration

ACME = ExpectedSnapshot(
    gross_bookings_cents=TARGET_GROSS_BOOKINGS_CENTS,
    recognized_revenue_cents=TARGET_RECOGNIZED_REVENUE_CENTS,
    bucket_amounts={
        "timing": TARGET_TIMING_CENTS,
        "duplicate": TARGET_DUPLICATE_CENTS,
        "refund": TARGET_REFUND_CENTS,
        "fee": TARGET_FEE_CENTS,
        "rounding": TARGET_ROUNDING_CENTS,
    },
    bucket_counts={"timing": 25, "duplicate": 20, "refund": 120, "fee": 4_325, "rounding": 204},
    claim_evidence_hashes=("hash-control", "hash-bridge"),
    evidence_hashes=("hash-control", "hash-bridge"),
)

GLOBEX = ExpectedSnapshot(
    gross_bookings_cents=38_020_346,
    recognized_revenue_cents=37_871_885,
    bucket_amounts={
        "timing": 0,
        "duplicate": 0,
        "refund": 0,
        "fee": -148_279,
        "rounding": -182,
    },
    bucket_counts={"timing": 0, "duplicate": 0, "refund": 0, "fee": 170, "rounding": 2},
    claim_evidence_hashes=("hash-control",),
    evidence_hashes=("hash-control",),
)


def make_ctx(tenant_id: str = "acme-retail") -> ExecutionContext:
    return ExecutionContext(
        run_id="run_verify",
        tenant_id=tenant_id,
        user_id="user_1",
        period="2026-10",
        request_id="req_verify",
    )


def test_verifier_recomputes_every_bucket_from_independent_sql(
    seeded_database: None,
) -> None:
    report = Verifier().verify(make_ctx(), ACME)
    assert report.status == "PASSED"
    assert report.residual_cents == 0
    names = {check.name for check in report.checks}
    assert {
        "control_totals_gross",
        "control_totals_recognized",
        "bucket_timing",
        "bucket_duplicate",
        "bucket_refund",
        "bucket_fee",
        "bucket_rounding",
        "bucket_sum",
        "residual",
        "evidence_hashes",
    } <= names
    assert all(check.status == "PASSED" for check in report.checks)


def test_verifier_works_for_the_isolation_tenant(seeded_database: None) -> None:
    report = Verifier().verify(make_ctx("globex-demo"), GLOBEX)
    assert report.status == "PASSED"
    assert report.residual_cents == 0


def test_verifier_checks_a_bucket_that_has_no_ledger_rows(
    seeded_database: None,
) -> None:
    """A zero bucket must still be compared, not silently skipped."""
    buckets = dict(GLOBEX.bucket_amounts)
    buckets["refund"] = 100
    drifted = ExpectedSnapshot(
        gross_bookings_cents=GLOBEX.gross_bookings_cents,
        recognized_revenue_cents=GLOBEX.recognized_revenue_cents,
        bucket_amounts=buckets,
        bucket_counts=GLOBEX.bucket_counts,
        claim_evidence_hashes=GLOBEX.claim_evidence_hashes,
        evidence_hashes=GLOBEX.evidence_hashes,
    )
    report = Verifier().verify(make_ctx("globex-demo"), drifted)
    assert report.status == "FAILED"
    assert {check.name for check in report.checks if check.status == "FAILED"} >= {
        "bucket_refund"
    }


def test_verifier_detects_control_total_drift(seeded_database: None) -> None:
    drifted = ExpectedSnapshot(
        gross_bookings_cents=TARGET_GROSS_BOOKINGS_CENTS + 2,
        recognized_revenue_cents=TARGET_RECOGNIZED_REVENUE_CENTS + 2,
        bucket_amounts=ACME.bucket_amounts,
        bucket_counts=ACME.bucket_counts,
        claim_evidence_hashes=ACME.claim_evidence_hashes,
        evidence_hashes=ACME.evidence_hashes,
    )
    report = Verifier().verify(make_ctx(), drifted)
    assert report.status == "FAILED"
    failed = {check.name for check in report.checks if check.status == "FAILED"}
    assert "control_totals_gross" in failed
    assert "control_totals_recognized" in failed


def test_verifier_tolerates_one_cent_of_rounding(seeded_database: None) -> None:
    drifted = ExpectedSnapshot(
        gross_bookings_cents=TARGET_GROSS_BOOKINGS_CENTS + 1,
        recognized_revenue_cents=TARGET_RECOGNIZED_REVENUE_CENTS + 1,
        bucket_amounts=ACME.bucket_amounts,
        bucket_counts=ACME.bucket_counts,
        claim_evidence_hashes=ACME.claim_evidence_hashes,
        evidence_hashes=ACME.evidence_hashes,
    )
    assert Verifier().verify(make_ctx(), drifted).status == "PASSED"


def test_verifier_detects_bucket_drift(seeded_database: None) -> None:
    buckets = dict(ACME.bucket_amounts)
    buckets["timing"] += 2
    drifted = ExpectedSnapshot(
        gross_bookings_cents=ACME.gross_bookings_cents,
        recognized_revenue_cents=ACME.recognized_revenue_cents,
        bucket_amounts=buckets,
        bucket_counts=ACME.bucket_counts,
        claim_evidence_hashes=ACME.claim_evidence_hashes,
        evidence_hashes=ACME.evidence_hashes,
    )
    report = Verifier().verify(make_ctx(), drifted)
    assert report.status == "FAILED"
    assert {check.name for check in report.checks if check.status == "FAILED"} >= {
        "bucket_timing",
        "bucket_sum",
        "residual",
    }


def test_verifier_detects_untraceable_claim_hashes(seeded_database: None) -> None:
    drifted = ExpectedSnapshot(
        gross_bookings_cents=ACME.gross_bookings_cents,
        recognized_revenue_cents=ACME.recognized_revenue_cents,
        bucket_amounts=ACME.bucket_amounts,
        bucket_counts=ACME.bucket_counts,
        claim_evidence_hashes=("hash-control", "hash-unknown"),
        evidence_hashes=("hash-control",),
    )
    report = Verifier().verify(make_ctx(), drifted)
    assert report.status == "FAILED"
    assert any(
        check.name == "evidence_hashes" and check.status == "FAILED"
        for check in report.checks
    )


def test_verifier_fails_closed_when_policy_denies_its_queries(
    seeded_database: None,
) -> None:
    report = Verifier(guard=PolicyGuard(max_cost_units=0.0001)).verify(make_ctx(), ACME)
    assert report.status == "FAILED"
    assert report.checks[0].name == "policy"


def test_verifier_sql_is_written_independently_from_the_compiler() -> None:
    assert VERIFY_CONTROL_TOTALS_SQL.strip() != CONTROL_TOTALS_SQL.strip()
    assert "PARTITION BY" in VERIFY_DUPLICATE_SQL
    source = Path(__file__).resolve().parents[2] / "app" / "domain" / "verifier.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert "app.domain.analyst" not in imported
    assert "app.domain.numbers" not in imported
