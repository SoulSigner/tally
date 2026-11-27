"""Seed read-only demo runs for the three failure branches.

The analysis UI must be able to show what a blocked query, a failed independent
verification and a clarification request look like. Running those branches with
real data is not acceptable in a demo (it would require executing the attack or
corrupting evidence), so this script writes **terminal** runs straight into
Postgres, flagged `is_demo`:

* `run_demo_blocked` — AST Guard / policy denied the query at `govern`;
* `run_demo_verification_failed` — the verifier refused the numbers at `verify`;
* `run_demo_clarification` — the plan-spec agent needs the period/clarification at `plan`.

They have no `query_evidence`, `claims` or `reports` rows: nothing was executed.
The script is idempotent (it replaces the previous demo rows) and only talks to
the database as `tally_admin`.

    $env:PYTHONPATH="backend"
    python -m app.scripts.seed_demo_failures
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

from app.config import get_settings
from app.core.audit_chain import GENESIS_HASH, compute_entry_hash
from app.core.canonical import canonical_json
from app.domain.stages import (
    EVENT_RUN_CLAIMED,
    EVENT_RUN_QUEUED,
    EVENT_STAGE_COMPLETED,
    EVENT_STAGE_FAILED,
    EVENT_STAGE_STARTED,
    STAGE_ANALYZE,
    STAGE_COMPILE,
    STAGE_EXECUTE,
    STAGE_GOVERN,
    STAGE_GROUND,
    STAGE_PLAN,
    STAGE_QUERY_PLAN,
    STAGE_TO_STATUS,
    STAGE_VERIFY,
)

DEMO_TENANT_ID = "acme-retail"
DEMO_USER_EMAIL = "analyst@acme.test"

DEMO_RUN_IDS: tuple[str, ...] = (
    "run_demo_blocked",
    "run_demo_verification_failed",
    "run_demo_clarification",
)


@dataclass(frozen=True, slots=True)
class DemoFailure:
    run_id: str
    question: str
    status: str
    fail_stage: str
    completed_stages: tuple[str, ...]
    error_code: str
    error_message: str
    audit_action: str
    age_seconds: int


DEMO_FAILURES: tuple[DemoFailure, ...] = (
    DemoFailure(
        run_id="run_demo_blocked",
        question="演示样例：尝试导出客户邮箱明细用于对账（应被策略阻断）",
        status="BLOCKED",
        fail_stage=STAGE_GOVERN,
        completed_stages=(STAGE_PLAN, STAGE_GROUND, STAGE_QUERY_PLAN, STAGE_COMPILE),
        error_code="QUERY_BLOCKED",
        error_message="查询被策略阻断：请求了 PII 列或多语句，AST Guard 在治理阶段拒绝执行。",
        audit_action="analysis.blocked",
        age_seconds=45,
    ),
    DemoFailure(
        run_id="run_demo_verification_failed",
        question="演示样例：金额被手工改写的对账任务（独立验证应拒绝）",
        status="VERIFICATION_FAILED",
        fail_stage=STAGE_VERIFY,
        completed_stages=(
            STAGE_PLAN,
            STAGE_GROUND,
            STAGE_QUERY_PLAN,
            STAGE_COMPILE,
            STAGE_GOVERN,
            STAGE_EXECUTE,
            STAGE_ANALYZE,
        ),
        error_code="VERIFICATION_FAILED",
        error_message="独立验证失败：差异桥合计与控制总额不一致，报告不会展示。",
        audit_action="analysis.verification_failed",
        age_seconds=30,
    ),
    DemoFailure(
        run_id="run_demo_clarification",
        question="演示样例：请帮我对一下账（缺少期间与口径，需要澄清）",
        status="NEEDS_CLARIFICATION",
        fail_stage=STAGE_PLAN,
        completed_stages=(),
        error_code="NEEDS_CLARIFICATION",
        error_message="问题信息不足：请补充对账期间（MVP 仅支持 2026-10）与差异口径。",
        audit_action="analysis.needs_clarification",
        age_seconds=15,
    ),
)

STAGE_PAYLOADS: dict[str, dict[str, Any]] = {
    STAGE_PLAN: {"required_buckets": 5},
    STAGE_GROUND: {"metric_ids": 4, "rule_version": "v1.3"},
    STAGE_QUERY_PLAN: {"query_keys": ["control_totals", "bridge", "drill_channel"]},
    STAGE_COMPILE: {"query_keys": ["control_totals", "bridge", "drill_channel"]},
    STAGE_GOVERN: {"allowed_queries": 3},
    STAGE_EXECUTE: {"query_keys": ["control_totals", "bridge", "drill_channel"], "rows": 0},
    STAGE_ANALYZE: {"claims": 7},
    STAGE_VERIFY: {"status": "FAILED", "checks": 15, "residual_cents": -37200000},
}


def _dsn() -> str:
    return get_settings().admin_database_url.replace("postgresql+psycopg://", "postgresql://")


def _events_for(failure: DemoFailure) -> list[tuple[str, str, str, dict[str, Any]]]:
    """Build the run_event rows without executing any stage."""
    events: list[tuple[str, str, str, dict[str, Any]]] = [
        ("QUEUED", EVENT_RUN_QUEUED, "QUEUED", {"period": "2026-10"}),
        ("RUNNING", EVENT_RUN_CLAIMED, "RUNNING", {"worker_id": "worker_demo", "attempt": 1}),
    ]
    for stage in failure.completed_stages:
        events.append((stage, EVENT_STAGE_STARTED, STAGE_TO_STATUS[stage], {}))
        events.append(
            (
                stage,
                EVENT_STAGE_COMPLETED,
                STAGE_TO_STATUS[stage],
                STAGE_PAYLOADS.get(stage, {}),
            )
        )
    events.append(
        (failure.fail_stage, EVENT_STAGE_STARTED, STAGE_TO_STATUS[failure.fail_stage], {})
    )
    events.append(
        (
            failure.fail_stage,
            EVENT_STAGE_FAILED,
            failure.status,
            {"error_code": failure.error_code, "reason": failure.error_message},
        )
    )
    return events


def _delete_previous_demo_rows(cursor: psycopg.Cursor[Any]) -> None:
    """Replace the demo business rows; audit rows are appended, never deleted.

    Deleting an audit row would break the hash chain for every later row, so
    re-seeding appends a fresh audit trail instead of rewriting history.
    """
    ids = list(DEMO_RUN_IDS)
    for table in ("reports", "claims", "query_evidence", "run_events", "idempotency_keys"):
        cursor.execute(f"DELETE FROM platform.{table} WHERE run_id = ANY(%s)", (ids,))
    cursor.execute("DELETE FROM platform.analysis_runs WHERE id = ANY(%s)", (ids,))


def _insert_run(
    cursor: psycopg.Cursor[Any],
    *,
    failure: DemoFailure,
    user_id: str,
    data_version: str | None,
    rule_version: str | None,
    now: datetime,
) -> None:
    created_at = now - timedelta(seconds=failure.age_seconds)
    snapshot_id = f"snap_demo_{failure.run_id.removeprefix('run_demo_')}"
    cursor.execute(
        "INSERT INTO platform.analysis_runs"
        " (id, tenant_id, user_id, question, period, locale, status, current_stage,"
        "  last_completed_stage, snapshot_id, data_version, rule_version, attempt, version,"
        "  error_code, error_message, is_demo, created_at, updated_at)"
        " VALUES (%s, %s, %s, %s, '2026-10', 'zh-CN', %s, %s, %s, %s, %s, %s, 1, 1,"
        "  %s, %s, true, %s, %s)",
        (
            failure.run_id,
            DEMO_TENANT_ID,
            user_id,
            failure.question,
            failure.status,
            failure.fail_stage,
            failure.completed_stages[-1] if failure.completed_stages else None,
            snapshot_id,
            data_version,
            rule_version,
            failure.error_code,
            failure.error_message,
            created_at,
            created_at,
        ),
    )
    for seq, (stage, event_type, event_status, payload) in enumerate(
        _events_for(failure), start=1
    ):
        cursor.execute(
            "INSERT INTO platform.run_events"
            " (run_id, seq, stage, event_type, status, duration_ms, payload_json, created_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, CAST(%s AS jsonb), %s)",
            (
                failure.run_id,
                seq,
                stage,
                event_type,
                event_status,
                1200 if event_type == EVENT_STAGE_COMPLETED else None,
                canonical_json(payload),
                created_at + timedelta(seconds=seq * 2),
            ),
        )
    for action, decision, detail in (
        ("analysis.create", "ALLOW", {"period": "2026-10", "demo": True}),
        (
            failure.audit_action,
            failure.status,
            {"stage": failure.fail_stage, "error_code": failure.error_code, "demo": True},
        ),
    ):
        previous_row = cursor.execute(
            "SELECT entry_hash FROM platform.audit_events ORDER BY id DESC LIMIT 1"
        ).fetchone()
        prev_hash = previous_row[0] if previous_row else GENESIS_HASH
        entry_hash = compute_entry_hash(
            prev_hash,
            tenant_id=DEMO_TENANT_ID,
            actor_id=user_id,
            run_id=failure.run_id,
            action=action,
            resource=f"run:{failure.run_id}",
            decision=decision,
            detail=detail,
            created_at=created_at,
        )
        cursor.execute(
            "INSERT INTO platform.audit_events"
            " (tenant_id, actor_id, run_id, action, resource, decision, detail_json,"
            "  created_at, prev_hash, entry_hash)"
            " VALUES (%s, %s, %s, %s, %s, %s, CAST(%s AS jsonb), %s, %s, %s)",
            (
                DEMO_TENANT_ID,
                user_id,
                failure.run_id,
                action,
                f"run:{failure.run_id}",
                decision,
                canonical_json(detail),
                created_at,
                prev_hash,
                entry_hash,
            ),
        )


def seed_demo_failures() -> list[str]:
    """Replace the demo failure runs and return their deterministic ids."""
    now = datetime.now(UTC)
    with psycopg.connect(_dsn()) as conn, conn.cursor() as cursor:
        # Serialize with runtime audit writers: the hash chain must not fork.
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('platform.audit_events')::bigint)"
        )
        user_row = cursor.execute(
            "SELECT id FROM platform.users WHERE email = %s", (DEMO_USER_EMAIL,)
        ).fetchone()
        if user_row is None:
            raise RuntimeError(f"seed the main dataset first ({DEMO_USER_EMAIL} is missing)")
        user_id = str(user_row[0])
        meta = dict(
            cursor.execute(
                "SELECT key, value FROM platform.app_meta"
                " WHERE key IN ('data_version', 'rule_version')"
            ).fetchall()
        )
        _delete_previous_demo_rows(cursor)
        for failure in DEMO_FAILURES:
            _insert_run(
                cursor,
                failure=failure,
                user_id=user_id,
                data_version=meta.get("data_version"),
                rule_version=meta.get("rule_version"),
                now=now,
            )
        conn.commit()
    return list(DEMO_RUN_IDS)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed read-only demo failure runs")
    parser.parse_args(list(argv) if argv is not None else None)
    ids = seed_demo_failures()
    print(f"Seeded {len(ids)} demo failure runs: {', '.join(ids)}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
