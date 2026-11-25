"""analytics domain: dimensions, facts, reconciliation rules

Revision ID: 0002_analytics
Revises: 0001_schemas
Create Date: 2026-11-25
"""

from __future__ import annotations

from alembic import op

revision = "0002_analytics"
down_revision = "0001_schemas"
branch_labels = None
depends_on = None


UPGRADE_STATEMENTS = [
    """
    CREATE TABLE analytics.dim_tenant (
        tenant_id   text PRIMARY KEY,
        name        text NOT NULL
    )
    """,
    """
    CREATE TABLE analytics.dim_region (
        tenant_id   text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        region_id   text NOT NULL,
        region_name text NOT NULL,
        PRIMARY KEY (tenant_id, region_id)
    )
    """,
    """
    CREATE TABLE analytics.dim_channel (
        tenant_id    text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        channel_id   text NOT NULL,
        channel_name text NOT NULL,
        channel_type text NOT NULL,
        PRIMARY KEY (tenant_id, channel_id)
    )
    """,
    """
    CREATE TABLE analytics.dim_category (
        tenant_id     text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        category_id   text NOT NULL,
        category_name text NOT NULL,
        department    text NOT NULL,
        PRIMARY KEY (tenant_id, category_id)
    )
    """,
    """
    CREATE TABLE analytics.dim_product (
        tenant_id       text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        product_id      text NOT NULL,
        sku             text NOT NULL,
        product_name    text NOT NULL,
        category_id     text NOT NULL,
        unit_cost_cents bigint NOT NULL,
        PRIMARY KEY (tenant_id, product_id)
    )
    """,
    """
    CREATE TABLE analytics.dim_customer (
        tenant_id     text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        customer_id   bigserial,
        customer_name text NOT NULL,
        email         text NOT NULL,
        phone         text NOT NULL,
        region_id     text NOT NULL,
        segment       text NOT NULL,
        created_at    timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, customer_id)
    )
    """,
    """
    CREATE TABLE analytics.dim_calendar (
        calendar_date   date PRIMARY KEY,
        period          char(7) NOT NULL,
        is_business_day boolean NOT NULL
    )
    """,
    """
    CREATE TABLE analytics.orders (
        id                 bigserial PRIMARY KEY,
        tenant_id          text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        order_no           text NOT NULL,
        customer_id        bigint NOT NULL,
        region_id          text NOT NULL,
        channel_id         text NOT NULL,
        product_id         text NOT NULL,
        order_ts           timestamptz NOT NULL,
        currency           char(3) NOT NULL DEFAULT 'CNY',
        gross_amount_cents bigint NOT NULL CHECK (gross_amount_cents >= 0),
        status             text NOT NULL,
        created_at         timestamptz NOT NULL DEFAULT now(),
        UNIQUE (tenant_id, order_no)
    )
    """,
    """
    CREATE TABLE analytics.payments (
        id           bigserial PRIMARY KEY,
        tenant_id    text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        order_id     bigint NOT NULL REFERENCES analytics.orders(id),
        payment_no   text NOT NULL,
        paid_ts      timestamptz NOT NULL,
        amount_cents bigint NOT NULL CHECK (amount_cents >= 0),
        method       text NOT NULL,
        status       text NOT NULL,
        UNIQUE (tenant_id, payment_no)
    )
    """,
    """
    CREATE TABLE analytics.refunds (
        id           bigserial PRIMARY KEY,
        tenant_id    text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        payment_id   bigint NOT NULL REFERENCES analytics.payments(id),
        refund_no    text NOT NULL,
        refund_ts    timestamptz NOT NULL,
        amount_cents bigint NOT NULL CHECK (amount_cents >= 0),
        reason       text NOT NULL,
        status       text NOT NULL,
        UNIQUE (tenant_id, refund_no)
    )
    """,
    """
    CREATE TABLE analytics.settlements (
        id         bigserial PRIMARY KEY,
        tenant_id  text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        payment_id bigint NOT NULL REFERENCES analytics.payments(id),
        batch_id   text NOT NULL,
        settled_ts timestamptz NOT NULL,
        gross_cents bigint NOT NULL,
        fee_cents  bigint NOT NULL,
        net_cents  bigint NOT NULL,
        UNIQUE (tenant_id, batch_id, payment_id)
    )
    """,
    """
    CREATE TABLE analytics.finance_ledger (
        id                bigserial PRIMARY KEY,
        tenant_id         text NOT NULL REFERENCES analytics.dim_tenant(tenant_id),
        order_id          bigint NOT NULL REFERENCES analytics.orders(id),
        entry_type        text NOT NULL,
        recognized_period char(7) NOT NULL,
        recognized_ts     timestamptz NOT NULL,
        amount_cents      bigint NOT NULL,
        rule_version      text NOT NULL,
        source_batch_id   text,
        created_at        timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE analytics.reconciliation_rules (
        id         text NOT NULL,
        version    text NOT NULL,
        bucket     text NOT NULL,
        priority   int NOT NULL,
        definition text NOT NULL,
        sign_rule  text NOT NULL,
        owner      text NOT NULL,
        active     boolean NOT NULL DEFAULT true,
        PRIMARY KEY (id, version)
    )
    """,
]


DOWNGRADE_STATEMENTS = [
    "DROP TABLE IF EXISTS analytics.reconciliation_rules",
    "DROP TABLE IF EXISTS analytics.finance_ledger",
    "DROP TABLE IF EXISTS analytics.settlements",
    "DROP TABLE IF EXISTS analytics.refunds",
    "DROP TABLE IF EXISTS analytics.payments",
    "DROP TABLE IF EXISTS analytics.orders",
    "DROP TABLE IF EXISTS analytics.dim_calendar",
    "DROP TABLE IF EXISTS analytics.dim_customer",
    "DROP TABLE IF EXISTS analytics.dim_product",
    "DROP TABLE IF EXISTS analytics.dim_category",
    "DROP TABLE IF EXISTS analytics.dim_channel",
    "DROP TABLE IF EXISTS analytics.dim_region",
    "DROP TABLE IF EXISTS analytics.dim_tenant",
]


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
