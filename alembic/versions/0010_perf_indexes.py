"""performance indexes for the queue, reaper, audit filters and retention

Revision ID: 0010_perf_indexes
Revises: 0009_retention_delete
Create Date: 2026-11-27

Every query below was a sequential scan before this migration:

* `recover_stale()` scans non-terminal locked runs by `heartbeat_at`;
* the worker health check looks for a recently heartbeating run;
* purge selects terminal runs by `updated_at` and checks `parent_run_id`;
* the run history uses a `(tenant_id, created_at DESC, id DESC)` keyset;
* `/audit?run_id=` filters audit rows by run;
* idempotency-key retention filters by `created_at`;
* `latest_stage_payload()` filters `run_events` by `(run_id, stage)`.

Plain `CREATE INDEX` is intentional: the demo runs migrations in a transaction
and the dataset is small. A production deployment with live traffic should use
`CREATE INDEX CONCURRENTLY` outside the Alembic transaction.
"""

from __future__ import annotations

from alembic import op

revision = "0010_perf_indexes"
down_revision = "0009_retention_delete"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_runs_heartbeat_locked"
    " ON platform.analysis_runs (heartbeat_at)"
    " WHERE locked_by IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_runs_terminal_updated"
    " ON platform.analysis_runs (updated_at)"
    " WHERE status IN"
    " ('COMPLETED', 'NEEDS_CLARIFICATION', 'BLOCKED', 'FAILED', 'VERIFICATION_FAILED')",
    "CREATE INDEX IF NOT EXISTS idx_runs_parent"
    " ON platform.analysis_runs (parent_run_id)"
    " WHERE parent_run_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_runs_tenant_created_id"
    " ON platform.analysis_runs (tenant_id, created_at DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_audit_run_id"
    " ON platform.audit_events (run_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_idem_created_at"
    " ON platform.idempotency_keys (created_at)",
    "CREATE INDEX IF NOT EXISTS idx_run_events_run_stage"
    " ON platform.run_events (run_id, stage, seq DESC)",
    # The composite (tenant_id, created_at DESC, id DESC) covers every prefix
    # the old index served, so keeping both only costs writes.
    "DROP INDEX IF EXISTS platform.idx_runs_tenant_created",
)

DOWNGRADE_STATEMENTS = tuple(
    f"DROP INDEX IF EXISTS platform.{name}"
    for name in (
        "idx_run_events_run_stage",
        "idx_idem_created_at",
        "idx_audit_run_id",
        "idx_runs_tenant_created_id",
        "idx_runs_parent",
        "idx_runs_terminal_updated",
        "idx_runs_heartbeat_locked",
    )
) + (
    "CREATE INDEX IF NOT EXISTS idx_runs_tenant_created"
    " ON platform.analysis_runs (tenant_id, created_at)",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
