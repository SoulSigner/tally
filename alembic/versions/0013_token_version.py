"""add users.token_version for JWT revocation

Revision ID: 0013_token_version
Revises: 0012_audit_hash_fn
Create Date: 2026-11-29

A JWT carries the user's current `token_version`. Logout increments the column,
so every token issued before the logout is rejected on the next validation
window. Role/active changes are also rechecked from this row.
"""

from __future__ import annotations

from alembic import op

revision = "0013_token_version"
down_revision = "0012_audit_hash_fn"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE platform.users"
        " ADD COLUMN IF NOT EXISTS token_version integer NOT NULL DEFAULT 0"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE platform.users DROP COLUMN IF EXISTS token_version")
