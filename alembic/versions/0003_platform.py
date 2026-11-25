"""platform domain: users, runs, events, evidence, claims, reports, audit

Revision ID: 0003_platform
Revises: 0002_analytics
Create Date: 2026-11-25
"""

from __future__ import annotations

from alembic import op

revision = "0003_platform"
down_revision = "0002_analytics"
branch_labels = None
depends_on = None


RUN_STATUSES = (
    "'QUEUED','RUNNING','PLANNING','GROUNDING','QUERY_PLANNING',"
    "'COMPILING','GOVERNING','EXECUTING','ANALYZING','VERIFYING',"
    "'REPORTING','COMPLETED','NEEDS_CLARIFICATION','BLOCKED','FAILED',"
    "'VERIFICATION_FAILED'"
)

UPGRADE_STATEMENTS = [
    """
    CREATE TABLE platform.users (
        id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id     text NOT NULL,
        email         text NOT NULL,
        password_hash text NOT NULL,
        role          text NOT NULL CHECK (role IN ('analyst', 'admin')),
        active        boolean NOT NULL DEFAULT true,
        created_at    timestamptz NOT NULL DEFAULT now(),
        UNIQUE (email)
    )
    """,
    f"""
    CREATE TABLE platform.analysis_runs (
        id                   text PRIMARY KEY,
        tenant_id            text NOT NULL,
        user_id              uuid NOT NULL REFERENCES platform.users(id),
        question             text NOT NULL,
        period               char(7),
        locale               text NOT NULL DEFAULT 'zh-CN',
        status               text NOT NULL CHECK (status IN ({RUN_STATUSES})),
        current_stage        text,
        last_completed_stage text,
        plan_json            jsonb,
        snapshot_id          text,
        data_version         text,
        rule_version         text,
        attempt              int NOT NULL DEFAULT 0,
        version              int NOT NULL DEFAULT 0,
        available_at         timestamptz NOT NULL DEFAULT now(),
        locked_by            text,
        heartbeat_at         timestamptz,
        error_code           text,
        error_message        text,
        parent_run_id        text REFERENCES platform.analysis_runs(id),
        created_at           timestamptz NOT NULL DEFAULT now(),
        updated_at           timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE platform.run_events (
        id           bigserial PRIMARY KEY,
        run_id       text NOT NULL REFERENCES platform.analysis_runs(id),
        seq          int NOT NULL,
        stage        text NOT NULL,
        event_type   text NOT NULL,
        status       text NOT NULL,
        duration_ms  int,
        payload_json jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at   timestamptz NOT NULL DEFAULT now(),
        UNIQUE (run_id, seq)
    )
    """,
    """
    CREATE TABLE platform.query_evidence (
        id            bigserial PRIMARY KEY,
        run_id        text NOT NULL REFERENCES platform.analysis_runs(id),
        query_key     text NOT NULL,
        purpose       text NOT NULL,
        sql_text      text NOT NULL,
        params_json   jsonb NOT NULL,
        sql_hash      text NOT NULL,
        result_json   jsonb NOT NULL,
        result_hash   text NOT NULL,
        snapshot_id   text NOT NULL,
        cost_estimate numeric(12,2),
        latency_ms    int,
        row_count     int,
        created_at    timestamptz NOT NULL DEFAULT now(),
        UNIQUE (run_id, query_key)
    )
    """,
    """
    CREATE TABLE platform.claims (
        id            bigserial PRIMARY KEY,
        run_id        text NOT NULL REFERENCES platform.analysis_runs(id),
        claim_key     text NOT NULL,
        text          text NOT NULL,
        value_cents   bigint,
        unit          text,
        bucket        text,
        query_id      text,
        evidence_hash text,
        verified      boolean NOT NULL DEFAULT false,
        created_at    timestamptz NOT NULL DEFAULT now(),
        UNIQUE (run_id, claim_key)
    )
    """,
    """
    CREATE TABLE platform.reports (
        id              bigserial PRIMARY KEY,
        run_id          text NOT NULL UNIQUE REFERENCES platform.analysis_runs(id),
        markdown        text NOT NULL,
        structured_json jsonb NOT NULL,
        created_at      timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE platform.audit_events (
        id          bigserial PRIMARY KEY,
        tenant_id   text NOT NULL,
        actor_id    uuid,
        run_id      text,
        action      text NOT NULL,
        resource    text,
        decision    text NOT NULL,
        detail_json jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE platform.idempotency_keys (
        tenant_id    text NOT NULL,
        key          text NOT NULL,
        request_hash text NOT NULL,
        run_id       text NOT NULL REFERENCES platform.analysis_runs(id),
        created_at   timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, key)
    )
    """,
    """
    CREATE TABLE platform.eval_runs (
        id           bigserial PRIMARY KEY,
        suite        text NOT NULL,
        status       text NOT NULL,
        metrics_json jsonb NOT NULL DEFAULT '{}'::jsonb,
        started_at   timestamptz NOT NULL DEFAULT now(),
        finished_at  timestamptz
    )
    """,
    """
    CREATE TABLE platform.app_meta (
        key        text PRIMARY KEY,
        value      text NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
]


DOWNGRADE_STATEMENTS = [
    "DROP TABLE IF EXISTS platform.app_meta",
    "DROP TABLE IF EXISTS platform.eval_runs",
    "DROP TABLE IF EXISTS platform.idempotency_keys",
    "DROP TABLE IF EXISTS platform.audit_events",
    "DROP TABLE IF EXISTS platform.reports",
    "DROP TABLE IF EXISTS platform.claims",
    "DROP TABLE IF EXISTS platform.query_evidence",
    "DROP TABLE IF EXISTS platform.run_events",
    "DROP TABLE IF EXISTS platform.analysis_runs",
    "DROP TABLE IF EXISTS platform.users",
]


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
