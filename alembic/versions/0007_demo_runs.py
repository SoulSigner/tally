"""flag read-only demo runs for the failure branches

Revision ID: 0007_demo_runs
Revises: 0006_claims_delete
Create Date: 2026-11-26

`platform.analysis_runs.is_demo` marks seeded terminal runs that demonstrate
BLOCKED / VERIFICATION_FAILED / NEEDS_CLARIFICATION in the UI. Demo runs are
never queued, never locked and never carry query evidence, so the browser can
open them without executing any SQL.
"""

from __future__ import annotations

from alembic import op

revision = "0007_demo_runs"
down_revision = "0006_claims_delete"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE platform.analysis_runs"
        " ADD COLUMN is_demo boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "CREATE INDEX ix_analysis_runs_demo"
        " ON platform.analysis_runs (tenant_id, is_demo)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS platform.ix_analysis_runs_demo")
    op.execute("ALTER TABLE platform.analysis_runs DROP COLUMN IF EXISTS is_demo")
