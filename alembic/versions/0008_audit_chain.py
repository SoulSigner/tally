"""audit hash chain columns

Revision ID: 0008_audit_chain
Revises: 0007_demo_runs
Create Date: 2026-11-26

Adds `prev_hash`/`entry_hash` to `platform.audit_events` and backfills the
existing rows so the chain is complete from the first event. The hash algorithm
lives in `app/core/audit_chain.py` and is shared with the runtime writer and the
verification script; a migration importing it is deliberate, because the chain
must stay byte-for-byte reproducible.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

from app.core.audit_chain import GENESIS_HASH, compute_entry_hash

revision = "0008_audit_chain"
down_revision = "0007_demo_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE platform.audit_events ADD COLUMN prev_hash text")
    op.execute("ALTER TABLE platform.audit_events ADD COLUMN entry_hash text")

    connection = op.get_bind()
    rows = connection.execute(
        text(
            "SELECT id, tenant_id, actor_id::text AS actor_id, run_id, action, resource,"
            "       decision, detail_json, created_at"
            " FROM platform.audit_events ORDER BY id"
        )
    ).mappings().all()
    previous = GENESIS_HASH
    for row in rows:
        digest = compute_entry_hash(
            previous,
            tenant_id=row["tenant_id"],
            actor_id=row["actor_id"],
            run_id=row["run_id"],
            action=row["action"],
            resource=row["resource"],
            decision=row["decision"],
            detail=row["detail_json"],
            created_at=row["created_at"],
        )
        connection.execute(
            text(
                "UPDATE platform.audit_events"
                " SET prev_hash = :prev_hash, entry_hash = :entry_hash"
                " WHERE id = :id"
            ),
            {"prev_hash": previous, "entry_hash": digest, "id": row["id"]},
        )
        previous = digest

    op.execute("ALTER TABLE platform.audit_events ALTER COLUMN prev_hash SET NOT NULL")
    op.execute("ALTER TABLE platform.audit_events ALTER COLUMN entry_hash SET NOT NULL")
    op.execute(
        "CREATE INDEX ix_audit_events_entry_hash ON platform.audit_events (entry_hash)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS platform.ix_audit_events_entry_hash")
    op.execute("ALTER TABLE platform.audit_events DROP COLUMN IF EXISTS entry_hash")
    op.execute("ALTER TABLE platform.audit_events DROP COLUMN IF EXISTS prev_hash")
