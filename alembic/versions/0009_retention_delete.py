"""allow the app role to purge derived runtime tables

Revision ID: 0009_retention_delete
Revises: 0008_audit_chain
Create Date: 2026-11-26

Retention cleanup (`app.scripts.purge_old_runs`) deletes terminal runs together
with their derived artefacts. The app role previously had no DELETE grant on
`reports`, `query_evidence`, `run_events` and `idempotency_keys`. `audit_events`
stays append-only and is intentionally not granted.
"""

from __future__ import annotations

from alembic import op

revision = "0009_retention_delete"
down_revision = "0008_audit_chain"
branch_labels = None
depends_on = None

PURGEABLE_TABLES = (
    "reports",
    "query_evidence",
    "run_events",
    "idempotency_keys",
)


def upgrade() -> None:
    for table in PURGEABLE_TABLES:
        op.execute(f"GRANT DELETE ON platform.{table} TO tally_app")
    op.execute("GRANT SELECT, DELETE ON platform.analysis_runs TO tally_app")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON platform.analysis_runs FROM tally_app")
    for table in PURGEABLE_TABLES:
        op.execute(f"REVOKE DELETE ON platform.{table} FROM tally_app")
