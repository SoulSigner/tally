"""grants, row-level security and append-only audit

Revision ID: 0004_grants_rls
Revises: 0003_platform
Create Date: 2026-11-25

Layer 2 of SQL governance: even if the application-level policy guard misses a
query, the database itself must stop cross-tenant reads, PII access and writes.

* `tally_reader` can only SELECT analytics tables, has no PII columns on
  `dim_customer`, and every tenant-scoped table enforces
  `tenant_id = current_setting('app.tenant_id', true)` (NULL when unset -> 0 rows).
* `tally_app` owns platform tables at the SQL level but can only append to
  `audit_events`.
"""

from __future__ import annotations

from alembic import op

revision = "0004_grants_rls"
down_revision = "0003_platform"
branch_labels = None
depends_on = None

TENANT_SCOPED_TABLES = [
    "dim_tenant",
    "dim_region",
    "dim_channel",
    "dim_category",
    "dim_product",
    "dim_customer",
    "orders",
    "payments",
    "refunds",
    "settlements",
    "finance_ledger",
]

READER_GRANTED_TABLES = [
    "dim_tenant",
    "dim_region",
    "dim_channel",
    "dim_category",
    "dim_product",
    "dim_calendar",
    "orders",
    "payments",
    "refunds",
    "settlements",
    "finance_ledger",
    "reconciliation_rules",
]


def _quoted(values: list[str]) -> str:
    return ", ".join(f"analytics.{value}" for value in values)


def upgrade() -> None:
    # --- schema usage -------------------------------------------------------
    op.execute("GRANT USAGE ON SCHEMA analytics TO tally_reader")
    op.execute("GRANT USAGE ON SCHEMA analytics TO tally_app")
    op.execute("GRANT USAGE ON SCHEMA platform TO tally_app")
    op.execute("REVOKE CREATE ON SCHEMA analytics FROM tally_app, tally_reader")
    op.execute("REVOKE CREATE ON SCHEMA platform FROM tally_app, tally_reader")
    op.execute("REVOKE ALL ON SCHEMA platform FROM tally_reader")

    # --- reader: analytics read-only, no PII --------------------------------
    op.execute(f"GRANT SELECT ON {_quoted(READER_GRANTED_TABLES)} TO tally_reader")
    op.execute(
        "GRANT SELECT (tenant_id, customer_id, region_id, segment, created_at)"
        " ON analytics.dim_customer TO tally_reader"
    )
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA platform FROM tally_reader")

    # --- app: platform read/write, analytics metadata read ------------------
    op.execute("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA platform TO tally_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA platform TO tally_app")
    op.execute("GRANT SELECT ON analytics.reconciliation_rules TO tally_app")

    # --- audit is append-only for the application role ---------------------
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON platform.audit_events FROM tally_app")
    op.execute("GRANT INSERT, SELECT ON platform.audit_events TO tally_app")

    # --- row level security -------------------------------------------------
    for table in TENANT_SCOPED_TABLES:
        op.execute(f"ALTER TABLE analytics.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON analytics.{table}"
            " FOR SELECT"
            " USING (tenant_id = current_setting('app.tenant_id', true))"
        )


def downgrade() -> None:
    for table in TENANT_SCOPED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON analytics.{table}")
        op.execute(f"ALTER TABLE analytics.{table} DISABLE ROW LEVEL SECURITY")

    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA platform FROM tally_app")
    op.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA platform FROM tally_app")
    op.execute("REVOKE ALL ON SCHEMA platform FROM tally_app")

    op.execute(f"REVOKE ALL ON {_quoted(READER_GRANTED_TABLES)} FROM tally_reader")
    op.execute("REVOKE ALL ON analytics.dim_customer FROM tally_reader")
    op.execute("REVOKE ALL ON SCHEMA analytics FROM tally_reader")
    op.execute("REVOKE ALL ON SCHEMA analytics FROM tally_app")
