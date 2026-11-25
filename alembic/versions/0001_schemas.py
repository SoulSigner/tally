"""create analytics and platform schemas

Revision ID: 0001_schemas
Revises:
Create Date: 2026-11-25
"""

from __future__ import annotations

from alembic import op

revision = "0001_schemas"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS analytics")
    op.execute("CREATE SCHEMA IF NOT EXISTS platform")


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS platform CASCADE")
    op.execute("DROP SCHEMA IF EXISTS analytics CASCADE")
