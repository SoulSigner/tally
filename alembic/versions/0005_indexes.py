"""query and queue indexes

Revision ID: 0005_indexes
Revises: 0004_grants_rls
Create Date: 2026-11-25
"""

from __future__ import annotations

from alembic import op

revision = "0005_indexes"
down_revision = "0004_grants_rls"
branch_labels = None
depends_on = None


UPGRADE_STATEMENTS = [
    "CREATE INDEX idx_orders_tenant_ts ON analytics.orders (tenant_id, order_ts)",
    "CREATE INDEX idx_payments_tenant_paid ON analytics.payments (tenant_id, paid_ts)",
    "CREATE INDEX idx_refunds_tenant_ts ON analytics.refunds (tenant_id, refund_ts)",
    "CREATE INDEX idx_settlements_tenant_batch ON analytics.settlements (tenant_id, batch_id)",
    "CREATE INDEX idx_ledger_tenant_period ON analytics.finance_ledger (tenant_id, recognized_period)",
    """
    CREATE INDEX idx_runs_queue ON platform.analysis_runs (status, available_at)
    WHERE status IN ('QUEUED', 'RUNNING')
    """,
    "CREATE INDEX idx_runs_tenant_created ON platform.analysis_runs (tenant_id, created_at)",
    "CREATE INDEX idx_audit_tenant_created ON platform.audit_events (tenant_id, created_at)",
    # Readiness checks read the migration version with the app role.
    "GRANT SELECT ON public.alembic_version TO tally_app",
]

DOWNGRADE_STATEMENTS = [
    "DROP INDEX IF EXISTS analytics.idx_orders_tenant_ts",
    "DROP INDEX IF EXISTS analytics.idx_payments_tenant_paid",
    "DROP INDEX IF EXISTS analytics.idx_refunds_tenant_ts",
    "DROP INDEX IF EXISTS analytics.idx_settlements_tenant_batch",
    "DROP INDEX IF EXISTS analytics.idx_ledger_tenant_period",
    "DROP INDEX IF EXISTS platform.idx_runs_queue",
    "DROP INDEX IF EXISTS platform.idx_runs_tenant_created",
    "DROP INDEX IF EXISTS platform.idx_audit_tenant_created",
]


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
