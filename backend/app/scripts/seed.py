"""Seed the local PostgreSQL database with the deterministic synthetic dataset.

Runs as `tally_admin` because seeding owns the tables. Runtime roles
(`tally_app`, `tally_reader`) never call this module. `--reset` truncates the
business tables first so the command is safe to re-run during development.

    $env:PYTHONPATH="backend"
    python -m app.scripts.seed --reset
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from typing import Any

import psycopg
from pwdlib import PasswordHash

from app.config import get_settings
from app.seed.generator import SeedDataset, build_dataset
from app.seed.targets import DEMO_TENANT_ID

DEMO_PASSWORD = "tally-demo-2026"

TRUNCATE_TABLES = (
    "platform.idempotency_keys",
    "platform.run_events",
    "platform.query_evidence",
    "platform.claims",
    "platform.reports",
    "platform.audit_events",
    "platform.analysis_runs",
    "platform.eval_runs",
    "platform.app_meta",
    "platform.users",
    "analytics.finance_ledger",
    "analytics.settlements",
    "analytics.refunds",
    "analytics.payments",
    "analytics.orders",
    "analytics.dim_customer",
    "analytics.dim_product",
    "analytics.dim_category",
    "analytics.dim_channel",
    "analytics.dim_region",
    "analytics.dim_tenant",
    "analytics.dim_calendar",
    "analytics.reconciliation_rules",
)

SEQUENCES = (
    "analytics.dim_customer_customer_id_seq",
    "analytics.orders_id_seq",
    "analytics.payments_id_seq",
    "analytics.refunds_id_seq",
    "analytics.settlements_id_seq",
    "analytics.finance_ledger_id_seq",
    "platform.run_events_id_seq",
    "platform.query_evidence_id_seq",
    "platform.claims_id_seq",
    "platform.reports_id_seq",
    "platform.audit_events_id_seq",
    "platform.eval_runs_id_seq",
)


def _copy(cursor: psycopg.Cursor[Any], table: str, columns: Sequence[str], rows: Iterable[tuple]) -> int:
    statement = f"COPY {table} ({', '.join(columns)}) FROM STDIN"
    count = 0
    with cursor.copy(statement) as copy:
        for row in rows:
            copy.write_row(row)
            count += 1
    return count


def _reset_database(cursor: psycopg.Cursor[Any]) -> None:
    cursor.execute(f"TRUNCATE {', '.join(TRUNCATE_TABLES)} RESTART IDENTITY CASCADE")


def _insert_dimensions(cursor: psycopg.Cursor[Any], dataset: SeedDataset) -> None:
    _copy(
        cursor,
        "analytics.dim_tenant",
        ("tenant_id", "name"),
        ((row.tenant_id, row.name) for row in dataset.tenants),
    )
    _copy(cursor, "analytics.dim_region", ("tenant_id", "region_id", "region_name"), dataset.regions)
    _copy(
        cursor,
        "analytics.dim_channel",
        ("tenant_id", "channel_id", "channel_name", "channel_type"),
        dataset.channels,
    )
    _copy(
        cursor,
        "analytics.dim_category",
        ("tenant_id", "category_id", "category_name", "department"),
        dataset.categories,
    )
    _copy(
        cursor,
        "analytics.dim_product",
        ("tenant_id", "product_id", "sku", "product_name", "category_id", "unit_cost_cents"),
        dataset.products,
    )
    _copy(
        cursor,
        "analytics.dim_customer",
        (
            "tenant_id",
            "customer_id",
            "customer_name",
            "email",
            "phone",
            "region_id",
            "segment",
            "created_at",
        ),
        dataset.customers,
    )
    _copy(
        cursor,
        "analytics.dim_calendar",
        ("calendar_date", "period", "is_business_day"),
        (
            (row.calendar_date, row.period, row.is_business_day)
            for row in dataset.calendar
        ),
    )


def _insert_facts(cursor: psycopg.Cursor[Any], dataset: SeedDataset) -> None:
    _copy(
        cursor,
        "analytics.orders",
        (
            "id",
            "tenant_id",
            "order_no",
            "customer_id",
            "region_id",
            "channel_id",
            "product_id",
            "order_ts",
            "currency",
            "gross_amount_cents",
            "status",
        ),
        (
            (
                row.id,
                row.tenant_id,
                row.order_no,
                row.customer_id,
                row.region_id,
                row.channel_id,
                row.product_id,
                row.order_ts,
                row.currency,
                row.gross_amount_cents,
                row.status,
            )
            for row in dataset.orders
        ),
    )
    _copy(
        cursor,
        "analytics.payments",
        ("id", "tenant_id", "order_id", "payment_no", "paid_ts", "amount_cents", "method", "status"),
        (
            (
                row.id,
                row.tenant_id,
                row.order_id,
                row.payment_no,
                row.paid_ts,
                row.amount_cents,
                row.method,
                row.status,
            )
            for row in dataset.payments
        ),
    )
    _copy(
        cursor,
        "analytics.refunds",
        (
            "id",
            "tenant_id",
            "payment_id",
            "refund_no",
            "refund_ts",
            "amount_cents",
            "reason",
            "status",
        ),
        (
            (
                row.id,
                row.tenant_id,
                row.payment_id,
                row.refund_no,
                row.refund_ts,
                row.amount_cents,
                row.reason,
                row.status,
            )
            for row in dataset.refunds
        ),
    )
    _copy(
        cursor,
        "analytics.settlements",
        ("id", "tenant_id", "payment_id", "batch_id", "settled_ts", "gross_cents", "fee_cents", "net_cents"),
        (
            (
                row.id,
                row.tenant_id,
                row.payment_id,
                row.batch_id,
                row.settled_ts,
                row.gross_cents,
                row.fee_cents,
                row.net_cents,
            )
            for row in dataset.settlements
        ),
    )
    _copy(
        cursor,
        "analytics.finance_ledger",
        (
            "id",
            "tenant_id",
            "order_id",
            "entry_type",
            "recognized_period",
            "recognized_ts",
            "amount_cents",
            "rule_version",
            "source_batch_id",
        ),
        (
            (
                row.id,
                row.tenant_id,
                row.order_id,
                row.entry_type,
                row.recognized_period,
                row.recognized_ts,
                row.amount_cents,
                row.rule_version,
                row.source_batch_id,
            )
            for row in dataset.ledger
        ),
    )
    _copy(
        cursor,
        "analytics.reconciliation_rules",
        ("id", "version", "bucket", "priority", "definition", "sign_rule", "owner", "active"),
        (
            (
                row.id,
                row.version,
                row.bucket,
                row.priority,
                row.definition,
                row.sign_rule,
                row.owner,
                row.active,
            )
            for row in dataset.rules
        ),
    )


def _insert_platform(cursor: psycopg.Cursor[Any], dataset: SeedDataset) -> None:
    password_hash = PasswordHash.recommended().hash(DEMO_PASSWORD)
    cursor.executemany(
        "INSERT INTO platform.users (id, tenant_id, email, password_hash, role)"
        " VALUES (%s, %s, %s, %s, %s)",
        [
            (row.id, row.tenant_id, row.email, password_hash, row.role)
            for row in dataset.users
        ],
    )
    cursor.executemany(
        "INSERT INTO platform.app_meta (key, value) VALUES (%s, %s)"
        " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
        sorted(dataset.app_meta.items()),
    )


def _reset_sequences(cursor: psycopg.Cursor[Any]) -> None:
    for sequence in SEQUENCES:
        if sequence == "analytics.dim_customer_customer_id_seq":
            table, column = "analytics.dim_customer", "customer_id"
        else:
            table, column = sequence.removesuffix("_id_seq"), "id"
        cursor.execute(
            f"SELECT setval(%s, COALESCE((SELECT MAX({column}) FROM {table}), 0) + 1, false)",
            (sequence,),
        )


def run_seed(reset: bool = True, dataset: SeedDataset | None = None) -> dict[str, int]:
    """Load the synthetic dataset into PostgreSQL and return inserted row counts."""
    data = dataset or build_dataset()
    counts: dict[str, int] = {}
    settings = get_settings()
    with psycopg.connect(settings.admin_database_url.replace("postgresql+psycopg://", "postgresql://")) as conn:
        with conn.cursor() as cursor:
            if reset:
                _reset_database(cursor)
            _insert_dimensions(cursor, data)
            _insert_facts(cursor, data)
            _insert_platform(cursor, data)
            _reset_sequences(cursor)
            counts = {
                "tenants": len(data.tenants),
                "customers": len(data.customers),
                "orders": len(data.orders),
                "payments": len(data.payments),
                "refunds": len(data.refunds),
                "settlements": len(data.settlements),
                "ledger": len(data.ledger),
                "rules": len(data.rules),
                "users": len(data.users),
            }
        conn.commit()
    return counts


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed Tally with deterministic synthetic data")
    parser.add_argument("--reset", action="store_true", help="truncate business tables first")
    args = parser.parse_args(list(argv) if argv is not None else None)
    counts = run_seed(reset=args.reset)
    summary = ", ".join(f"{name}={value}" for name, value in counts.items())
    print(f"Seeded {DEMO_TENANT_ID} + globex-demo: {summary}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
