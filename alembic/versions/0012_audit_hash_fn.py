"""security-definer helper for the global audit hash chain

Revision ID: 0012_audit_hash_fn
Revises: 0011_platform_rls
Create Date: 2026-11-28

`record_audit()` needs the previous global entry hash even though the app role
is tenant-scoped by RLS. A SECURITY DEFINER function exposes only that one hash,
not the audit rows, so the chain stays global without weakening tenant reads.
"""

from __future__ import annotations

from alembic import op

revision = "0012_audit_hash_fn"
down_revision = "0011_platform_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION platform.last_audit_hash()
        RETURNS text
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog, platform
        AS $$
            SELECT entry_hash
            FROM platform.audit_events
            ORDER BY id DESC
            LIMIT 1
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION platform.last_audit_hash() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION platform.last_audit_hash() TO tally_app")
    op.execute("GRANT EXECUTE ON FUNCTION platform.last_audit_hash() TO tally_worker")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS platform.last_audit_hash()")
