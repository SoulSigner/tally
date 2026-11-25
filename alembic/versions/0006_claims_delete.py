"""allow the app role to replace derived claims during re-analysis

Revision ID: 0006_claims_delete
Revises: 0005_indexes
Create Date: 2026-11-26

`platform.claims` is a derived artefact: the Analyst stage rewrites the claim set
for a run. The initial grant script only allowed SELECT/INSERT/UPDATE, so a
re-run could not remove stale claims. `audit_events` remains append-only.
"""

from __future__ import annotations

from alembic import op

revision = "0006_claims_delete"
down_revision = "0005_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT DELETE ON platform.claims TO tally_app")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON platform.claims FROM tally_app")
