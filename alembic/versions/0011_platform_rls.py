"""platform row-level security and the worker role

Revision ID: 0011_platform_rls
Revises: 0004_grants_rls
Create Date: 2026-11-28

The API role (`tally_app`) is request-scoped: middleware puts the JWT tenant
into `app.tenant_id`, and every platform policy compares against it. The worker
is a separate BYPASSRLS role because it must claim and scan runs across tenants.

Directly tenant-scoped tables use `tenant_id`; child tables inherit the tenant
through `analysis_runs.run_id`. Global tables (`app_meta`, `eval_runs`) stay
unfiltered on purpose.
"""

from __future__ import annotations

from alembic import op

revision = "0011_platform_rls"
down_revision = "0010_perf_indexes"
branch_labels = None
depends_on = None

DIRECT_TENANT_TABLES = [
    "users",
    "analysis_runs",
    "audit_events",
    "idempotency_keys",
]

CHILD_TENANT_TABLES = [
    "run_events",
    "query_evidence",
    "claims",
    "reports",
]

CHILD_POLICY = (
    "EXISTS ("
    " SELECT 1 FROM platform.analysis_runs r"
    " WHERE r.id = run_id"
    "   AND r.tenant_id = current_setting('app.tenant_id', true)"
    ")"
)


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tally_worker') THEN
                CREATE ROLE tally_worker LOGIN PASSWORD 'dev_worker_password';
            END IF;
        END
        $$;
        """
    )
    op.execute(
        "ALTER ROLE tally_worker NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS"
    )
    op.execute("GRANT USAGE ON SCHEMA platform TO tally_worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA platform"
        " TO tally_worker"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA platform TO tally_worker")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON platform.audit_events FROM tally_worker")
    op.execute("GRANT INSERT, SELECT ON platform.audit_events TO tally_worker")

    for table in DIRECT_TENANT_TABLES:
        op.execute(f"ALTER TABLE platform.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON platform.{table}"
            " FOR ALL"
            " USING (tenant_id = current_setting('app.tenant_id', true))"
            " WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
        )

    for table in CHILD_TENANT_TABLES:
        op.execute(f"ALTER TABLE platform.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON platform.{table}"
            " FOR ALL"
            f" USING ({CHILD_POLICY})"
            f" WITH CHECK ({CHILD_POLICY})"
        )


def downgrade() -> None:
    for table in CHILD_TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON platform.{table}")
        op.execute(f"ALTER TABLE platform.{table} DISABLE ROW LEVEL SECURITY")

    for table in DIRECT_TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON platform.{table}")
        op.execute(f"ALTER TABLE platform.{table} DISABLE ROW LEVEL SECURITY")

    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA platform FROM tally_worker")
    op.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA platform FROM tally_worker")
    op.execute("REVOKE ALL ON SCHEMA platform FROM tally_worker")
    op.execute("DROP ROLE IF EXISTS tally_worker")
