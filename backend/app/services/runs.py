"""Run lifecycle service: creation, idempotency, queue claiming, stage events.

PostgreSQL owns the run state. Every mutation is a small transaction that writes
the row change and the matching `run_events` row together, which is what makes
stage-level recovery possible without a LangGraph checkpointer.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.backoff import retry_backoff_seconds
from app.core.canonical import canonical_json, sha256_hex
from app.core.errors import (
    IdempotencyConflict,
    RunNotFound,
    TenantMismatch,
    UnsupportedPeriod,
)
from app.db.session import get_worker_session_factory
from app.domain.catalog import get_catalog
from app.domain.stages import (
    EVENT_RUN_CLAIMED,
    EVENT_RUN_QUEUED,
    EVENT_RUN_REQUEUED,
    EVENT_STAGE_COMPLETED,
    EVENT_STAGE_FAILED,
    EVENT_STAGE_STARTED,
    STAGE_REPORT,
    STAGE_TO_STATUS,
    TERMINAL_STATUSES,
)
from app.services.audit import record_audit
from app.services.auth import AuthUser

RUN_COLUMN_EXPRESSIONS: tuple[str, ...] = (
    "id",
    "tenant_id",
    "user_id::text AS user_id",
    "question",
    "period",
    "locale",
    "status",
    "current_stage",
    "last_completed_stage",
    "plan_json",
    "snapshot_id",
    "data_version",
    "rule_version",
    "attempt",
    "version",
    "error_code",
    "error_message",
    "parent_run_id",
    "is_demo",
    "locked_by",
    "heartbeat_at",
    "created_at",
    "updated_at",
)
RUN_COLUMNS = ",\n    ".join(RUN_COLUMN_EXPRESSIONS)
RUN_COLUMNS_R = ",\n    ".join(f"r.{expression}" for expression in RUN_COLUMN_EXPRESSIONS)


@dataclass(frozen=True, slots=True)
class RunRecord:
    id: str
    tenant_id: str
    user_id: str
    question: str
    period: str | None
    locale: str
    status: str
    current_stage: str | None
    last_completed_stage: str | None
    plan_json: dict[str, Any] | None
    snapshot_id: str | None
    data_version: str | None
    rule_version: str | None
    attempt: int
    version: int
    error_code: str | None
    error_message: str | None
    parent_run_id: str | None
    is_demo: bool
    locked_by: str | None
    heartbeat_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class RunEventRecord:
    seq: int
    stage: str
    event_type: str
    status: str
    duration_ms: int | None
    payload: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PurgeReport:
    idempotency_keys: int = 0
    runs: int = 0
    events: int = 0
    evidence: int = 0
    claims: int = 0
    reports: int = 0
    dry_run: bool = False


def _to_run(row: Mapping[str, Any]) -> RunRecord:
    return RunRecord(
        id=str(row["id"]),
        tenant_id=str(row["tenant_id"]),
        user_id=str(row["user_id"]),
        question=str(row["question"]),
        period=str(row["period"]) if row["period"] is not None else None,
        locale=str(row["locale"]),
        status=str(row["status"]),
        current_stage=row["current_stage"],
        last_completed_stage=row["last_completed_stage"],
        plan_json=row["plan_json"],
        snapshot_id=row["snapshot_id"],
        data_version=row["data_version"],
        rule_version=row["rule_version"],
        attempt=int(row["attempt"]),
        version=int(row["version"]),
        error_code=row["error_code"],
        error_message=row["error_message"],
        parent_run_id=row["parent_run_id"],
        is_demo=bool(row["is_demo"]),
        locked_by=row["locked_by"],
        heartbeat_at=row["heartbeat_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class RunService:
    def __init__(
        self,
        session_factory: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._session_factory = session_factory or get_worker_session_factory()
        self._settings = settings or get_settings()
        self._catalog = get_catalog()

    @contextmanager
    def _scope(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # ------------------------------------------------------------------ read
    def _fetch(self, session: Session, run_id: str) -> RunRecord | None:
        row = session.execute(
            text(f"SELECT {RUN_COLUMNS} FROM platform.analysis_runs WHERE id = :run_id"),
            {"run_id": run_id},
        ).mappings().one_or_none()
        return None if row is None else _to_run(row)

    def _require(self, session: Session, run_id: str) -> RunRecord:
        run = self._fetch(session, run_id)
        if run is None:
            raise RunNotFound()
        return run

    def get_run(self, user: AuthUser, run_id: str) -> RunRecord:
        with self._session_factory() as session:
            run = self._require(session, run_id)
        if run.tenant_id != user.tenant_id:
            raise TenantMismatch()
        return run

    def get_run_internal(self, run_id: str) -> RunRecord:
        with self._session_factory() as session:
            return self._require(session, run_id)

    def list_runs(
        self,
        user: AuthUser,
        *,
        limit: int = 20,
        before_created_at: datetime | None = None,
        before_id: str | None = None,
    ) -> list[RunRecord]:
        """Recent runs of the caller's tenant, newest first.

        The tenant filter is mandatory: the history list must never reveal
        another tenant's runs, even when the caller knows a run id. The cursor is
        the composite `(created_at, id)` so runs sharing a timestamp are neither
        skipped nor repeated between pages.
        """
        clauses = ["tenant_id = :tenant_id"]
        params: dict[str, Any] = {"tenant_id": user.tenant_id, "limit": int(limit)}
        if before_created_at is not None and before_id is not None:
            clauses.append(
                "(created_at, id) < (:before_created_at, :before_id)"
            )
            params["before_created_at"] = before_created_at
            params["before_id"] = before_id
        elif before_created_at is not None:
            clauses.append("created_at < :before_created_at")
            params["before_created_at"] = before_created_at
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    f"SELECT {RUN_COLUMNS} FROM platform.analysis_runs"
                    f" WHERE {' AND '.join(clauses)}"
                    " ORDER BY created_at DESC, id DESC"
                    " LIMIT :limit"
                ),
                params,
            ).mappings().all()
        return [_to_run(row) for row in rows]

    def list_events(self, user: AuthUser, run_id: str, after_seq: int = 0) -> list[RunEventRecord]:
        self.get_run(user, run_id)
        return self.events(run_id, after_seq)

    def events(self, run_id: str, after_seq: int = 0) -> list[RunEventRecord]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    "SELECT seq, stage, event_type, status, duration_ms, payload_json, created_at"
                    " FROM platform.run_events"
                    " WHERE run_id = :run_id AND seq > :after_seq"
                    " ORDER BY seq"
                ),
                {"run_id": run_id, "after_seq": after_seq},
            ).mappings().all()
        return [
            RunEventRecord(
                seq=int(row["seq"]),
                stage=str(row["stage"]),
                event_type=str(row["event_type"]),
                status=str(row["status"]),
                duration_ms=row["duration_ms"],
                payload=row["payload_json"] or {},
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def latest_stage_payload(self, run_id: str, stage: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "SELECT payload_json FROM platform.run_events"
                    " WHERE run_id = :run_id AND stage = :stage"
                    "   AND event_type = 'stage_completed'"
                    " ORDER BY seq DESC LIMIT 1"
                ),
                {"run_id": run_id, "stage": stage},
            ).scalar_one_or_none()
        return row if isinstance(row, dict) else None

    # ---------------------------------------------------------------- create
    def create_run(
        self,
        *,
        user: AuthUser,
        question: str,
        period: str | None,
        locale: str,
        parent_run_id: str | None,
        clarification: str | None,
        idempotency_key: str | None,
    ) -> RunRecord:
        period_value = period or self._catalog.supported_periods[0]
        if not self._catalog.supports_period(period_value):
            raise UnsupportedPeriod(f"period {period_value!r} is not supported")
        request_hash = sha256_hex(
            canonical_json(
                {
                    "question": question,
                    "period": period_value,
                    "locale": locale,
                    "parent_run_id": parent_run_id,
                    "clarification": clarification,
                }
            )
        )
        run_id = f"run_{uuid4().hex}"
        with self._scope() as session:
            if idempotency_key:
                existing = self._find_idempotent(session, user.tenant_id, idempotency_key)
                if existing is not None:
                    if existing["request_hash"] != request_hash:
                        raise IdempotencyConflict()
                    return self._require(session, str(existing["run_id"]))

            meta = dict(
                session.execute(
                    text(
                        "SELECT key, value FROM platform.app_meta"
                        " WHERE key IN ('data_version', 'rule_version')"
                    )
                ).fetchall()
            )
            data_version = meta.get("data_version")
            rule_version = meta.get("rule_version")
            snapshot_id = self._snapshot_id(
                tenant_id=user.tenant_id,
                data_version=data_version,
                rule_version=rule_version,
                period=period_value,
            )
            if parent_run_id:
                parent = self._fetch(session, parent_run_id)
                if parent is None or parent.tenant_id != user.tenant_id:
                    raise RunNotFound("parent_run_id does not exist for this tenant")

            try:
                session.execute(
                    text(
                        "INSERT INTO platform.analysis_runs"
                        " (id, tenant_id, user_id, question, period, locale, status,"
                        "  current_stage, snapshot_id, data_version, rule_version, parent_run_id)"
                        " VALUES (:id, :tenant_id, CAST(:user_id AS uuid), :question, :period,"
                        "  :locale, 'QUEUED', 'QUEUED', :snapshot_id, :data_version,"
                        "  :rule_version, :parent_run_id)"
                    ),
                    {
                        "id": run_id,
                        "tenant_id": user.tenant_id,
                        "user_id": user.id,
                        "question": question,
                        "period": period_value,
                        "locale": locale,
                        "snapshot_id": snapshot_id,
                        "data_version": data_version,
                        "rule_version": rule_version,
                        "parent_run_id": parent_run_id,
                    },
                )
                self._append_event(
                    session,
                    run_id=run_id,
                    stage="QUEUED",
                    event_type=EVENT_RUN_QUEUED,
                    status="QUEUED",
                    payload={"period": period_value},
                )
                if idempotency_key:
                    session.execute(
                        text(
                            "INSERT INTO platform.idempotency_keys"
                            " (tenant_id, key, request_hash, run_id)"
                            " VALUES (:tenant_id, :key, :request_hash, :run_id)"
                        ),
                        {
                            "tenant_id": user.tenant_id,
                            "key": idempotency_key,
                            "request_hash": request_hash,
                            "run_id": run_id,
                        },
                    )
                record_audit(
                    session,
                    tenant_id=user.tenant_id,
                    actor_id=user.id,
                    action="analysis.create",
                    resource=f"run:{run_id}",
                    decision="ALLOW",
                    run_id=run_id,
                    detail={"period": period_value},
                )
            except IntegrityError as exc:
                session.rollback()
                if idempotency_key:
                    existing = self._find_idempotent(
                        session, user.tenant_id, idempotency_key
                    )
                    if existing is not None and existing["request_hash"] == request_hash:
                        return self._require(session, str(existing["run_id"]))
                raise IdempotencyConflict() from exc
            run = self._require(session, run_id)
        return run

    def _find_idempotent(
        self, session: Session, tenant_id: str, key: str
    ) -> Mapping[str, Any] | None:
        return session.execute(
            text(
                "SELECT key, request_hash, run_id FROM platform.idempotency_keys"
                " WHERE tenant_id = :tenant_id AND key = :key"
            ),
            {"tenant_id": tenant_id, "key": key},
        ).mappings().one_or_none()

    @staticmethod
    def _snapshot_id(
        *, tenant_id: str, data_version: str | None, rule_version: str | None, period: str
    ) -> str:
        """Stable identity for the data/rule/tenant/period combination.

        `as_of` is deliberately excluded: the identity describes the snapshot
        contents, so retrying or re-creating the same analysis keeps the same
        id. The executor's REPEATABLE READ transaction provides the
        point-in-time read consistency.
        """
        payload = "|".join(
            [
                tenant_id,
                data_version or "unknown-data",
                rule_version or "unknown-rule",
                period,
            ]
        )
        return sha256(payload.encode("utf-8")).hexdigest()

    # ----------------------------------------------------------------- queue
    def claim_next(self, worker_id: str) -> RunRecord | None:
        with self._scope() as session:
            row = session.execute(
                text(
                    "WITH next AS ("
                    "  SELECT id FROM platform.analysis_runs"
                    "  WHERE status = 'QUEUED' AND available_at <= now()"
                    "  ORDER BY created_at"
                    "  FOR UPDATE SKIP LOCKED"
                    "  LIMIT 1"
                    ")"
                    " UPDATE platform.analysis_runs r"
                    " SET status = 'RUNNING', current_stage = 'RUNNING',"
                    "     locked_by = :worker_id, heartbeat_at = now(),"
                    "     attempt = attempt + 1, version = version + 1, updated_at = now()"
                    " FROM next WHERE r.id = next.id"
                    f" RETURNING {RUN_COLUMNS_R}"
                ),
                {"worker_id": worker_id},
            ).mappings().one_or_none()
            if row is None:
                return None
            run = _to_run(row)
            self._append_event(
                session,
                run_id=run.id,
                stage="RUNNING",
                event_type=EVENT_RUN_CLAIMED,
                status="RUNNING",
                payload={"worker_id": worker_id, "attempt": run.attempt},
            )
        return run

    def heartbeat(self, run_id: str, worker_id: str) -> bool:
        """Refresh `heartbeat_at` while this worker still owns a non-terminal run.

        A run spends most of its life inside a stage status (PLANNING,
        EXECUTING, ...), so ownership - not `status = 'RUNNING'` - is the
        contract the keepalive relies on.
        """
        with self._scope() as session:
            result = session.execute(
                text(
                    "UPDATE platform.analysis_runs"
                    " SET heartbeat_at = now(), updated_at = now()"
                    " WHERE id = :run_id AND locked_by = :worker_id"
                    "   AND status <> ALL(:terminal_statuses)"
                ),
                {
                    "run_id": run_id,
                    "worker_id": worker_id,
                    "terminal_statuses": sorted(TERMINAL_STATUSES),
                },
            )
            return bool(result.rowcount)

    # ---------------------------------------------------------------- stages
    def mark_stage_started(self, run_id: str, stage: str) -> None:
        status = STAGE_TO_STATUS[stage]
        with self._scope() as session:
            self._require(session, run_id)
            session.execute(
                text(
                    "UPDATE platform.analysis_runs"
                    " SET status = :status, current_stage = :stage, updated_at = now(),"
                    "     heartbeat_at = now(), version = version + 1"
                    " WHERE id = :run_id"
                ),
                {"status": status, "stage": stage, "run_id": run_id},
            )
            self._append_event(
                session,
                run_id=run_id,
                stage=stage,
                event_type=EVENT_STAGE_STARTED,
                status=status,
            )

    def mark_stage_complete(
        self,
        run_id: str,
        stage: str,
        *,
        duration_ms: int | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> None:
        terminal = stage == STAGE_REPORT
        with self._scope() as session:
            run = self._require(session, run_id)
            if terminal:
                session.execute(
                    text(
                        "UPDATE platform.analysis_runs"
                        " SET status = 'COMPLETED', current_stage = 'COMPLETED',"
                        "     last_completed_stage = :stage, locked_by = NULL,"
                        "     heartbeat_at = NULL, updated_at = now(),"
                        "     version = version + 1"
                        " WHERE id = :run_id"
                    ),
                    {"stage": stage, "run_id": run_id},
                )
            else:
                session.execute(
                    text(
                        "UPDATE platform.analysis_runs"
                        " SET last_completed_stage = :stage, updated_at = now(),"
                        "     version = version + 1"
                        " WHERE id = :run_id"
                    ),
                    {"stage": stage, "run_id": run_id},
                )
            self._append_event(
                session,
                run_id=run_id,
                stage=stage,
                event_type=EVENT_STAGE_COMPLETED,
                status="COMPLETED" if terminal else STAGE_TO_STATUS[stage],
                duration_ms=duration_ms,
                payload=payload,
            )
            if terminal:
                record_audit(
                    session,
                    tenant_id=run.tenant_id,
                    action="analysis.complete",
                    decision="ALLOW",
                    run_id=run_id,
                    resource=f"run:{run_id}",
                    detail={"stage": stage},
                )

    def mark_stage_failed(
        self,
        run_id: str,
        stage: str,
        *,
        code: str,
        message: str,
        status: str = "FAILED",
        duration_ms: int | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> None:
        if status not in TERMINAL_STATUSES:
            raise ValueError(f"{status} is not a terminal status")
        with self._scope() as session:
            run = self._require(session, run_id)
            session.execute(
                text(
                    "UPDATE platform.analysis_runs"
                    " SET status = :status, current_stage = :stage, error_code = :code,"
                    "     error_message = :message, locked_by = NULL, heartbeat_at = NULL,"
                    "     updated_at = now(), version = version + 1"
                    " WHERE id = :run_id"
                ),
                {
                    "status": status,
                    "stage": stage,
                    "code": code,
                    "message": message,
                    "run_id": run_id,
                },
            )
            self._append_event(
                session,
                run_id=run_id,
                stage=stage,
                event_type=EVENT_STAGE_FAILED,
                status=status,
                duration_ms=duration_ms,
                payload={"error_code": code, **(payload or {})},
            )
            record_audit(
                session,
                tenant_id=run.tenant_id,
                action=f"analysis.{status.lower()}",
                decision=status,
                run_id=run_id,
                resource=f"run:{run_id}",
                detail={"stage": stage, "error_code": code},
            )

    def store_plan(self, run_id: str, plan: Mapping[str, Any]) -> None:
        with self._scope() as session:
            self._require(session, run_id)
            session.execute(
                text(
                    "UPDATE platform.analysis_runs SET plan_json = CAST(:plan AS jsonb),"
                    " updated_at = now() WHERE id = :run_id"
                ),
                {"plan": canonical_json(dict(plan)), "run_id": run_id},
            )

    # -------------------------------------------------------------- retention
    DEPENDENT_TABLES: tuple[str, ...] = ("reports", "claims", "query_evidence", "run_events")

    def _dependent_counts(
        self, session: Session, run_ids: Sequence[str]
    ) -> dict[str, int]:
        if not run_ids:
            return dict.fromkeys(self.DEPENDENT_TABLES, 0)
        counts: dict[str, int] = {}
        for table in self.DEPENDENT_TABLES:
            counts[table] = int(
                session.execute(
                    text(f"SELECT COUNT(*) FROM platform.{table} WHERE run_id = ANY(:run_ids)"),
                    {"run_ids": list(run_ids)},
                ).scalar_one()
            )
        return counts

    def _expired_run_ids(
        self, session: Session, retention_days: int, limit: int | None = None
    ) -> list[str]:
        sql = (
            "SELECT id FROM platform.analysis_runs"
            " WHERE status = ANY(:terminal_statuses)"
            "   AND updated_at < now() - make_interval(days => :days)"
            "   AND id NOT IN ("
            "     SELECT parent_run_id FROM platform.analysis_runs"
            "     WHERE parent_run_id IS NOT NULL"
            "   )"
            " ORDER BY updated_at"
            " FOR UPDATE SKIP LOCKED"
        )
        params: dict[str, Any] = {
            "terminal_statuses": sorted(TERMINAL_STATUSES),
            "days": retention_days,
        }
        if limit is not None:
            sql += " LIMIT :batch_size"
            params["batch_size"] = int(limit)
        rows = session.execute(text(sql), params).scalars().all()
        return [str(run_id) for run_id in rows]

    def purge_expired(
        self, *, retention_days: int = 30, dry_run: bool = False, batch_size: int = 500
    ) -> PurgeReport:
        """Delete terminal runs and idempotency keys older than `retention_days`.

        In-progress runs, runs with a child run and audit rows are never removed.
        """
        if retention_days < 1:
            raise ValueError("retention_days must be at least 1")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        if dry_run:
            with self._scope() as session:
                run_ids = self._expired_run_ids(session, retention_days)
                dependent = self._dependent_counts(session, run_ids)
                return PurgeReport(
                    idempotency_keys=self._count_expired_keys(
                        session, retention_days, run_ids
                    ),
                    runs=len(run_ids),
                    events=dependent.get("run_events", 0),
                    evidence=dependent.get("query_evidence", 0),
                    claims=dependent.get("claims", 0),
                    reports=dependent.get("reports", 0),
                    dry_run=True,
                )

        totals = {
            "runs": 0,
            "events": 0,
            "evidence": 0,
            "claims": 0,
            "reports": 0,
            "idempotency_keys": 0,
        }
        while True:
            with self._scope() as session:
                run_ids = self._expired_run_ids(
                    session, retention_days, limit=batch_size
                )
                if not run_ids:
                    break
                deleted = self._delete_runs_batch(session, run_ids)
            totals["runs"] += deleted.get("runs", 0)
            totals["events"] += deleted.get("run_events", 0)
            totals["evidence"] += deleted.get("query_evidence", 0)
            totals["claims"] += deleted.get("claims", 0)
            totals["reports"] += deleted.get("reports", 0)
            totals["idempotency_keys"] += deleted.get("idempotency_keys", 0)

        # Keys that never belonged to a purged run still age out by themselves.
        with self._scope() as session:
            result = session.execute(
                text(
                    "DELETE FROM platform.idempotency_keys"
                    " WHERE created_at < now() - make_interval(days => :days)"
                ),
                {"days": retention_days},
            )
            totals["idempotency_keys"] += int(result.rowcount)
        return PurgeReport(
            idempotency_keys=totals["idempotency_keys"],
            runs=totals["runs"],
            events=totals["events"],
            evidence=totals["evidence"],
            claims=totals["claims"],
            reports=totals["reports"],
            dry_run=False,
        )

    def _count_expired_keys(
        self, session: Session, retention_days: int, run_ids: Sequence[str]
    ) -> int:
        clause = "created_at < now() - make_interval(days => :days)"
        params: dict[str, Any] = {"days": retention_days}
        if run_ids:
            clause += " OR run_id = ANY(:run_ids)"
            params["run_ids"] = list(run_ids)
        return int(
            session.execute(
                text(f"SELECT COUNT(*) FROM platform.idempotency_keys WHERE {clause}"),
                params,
            ).scalar_one()
        )

    def _delete_runs_batch(
        self, session: Session, run_ids: Sequence[str]
    ) -> dict[str, int]:
        """Delete one batch; the caller owns the transaction/commit."""
        deleted: dict[str, int] = {}
        for table in self.DEPENDENT_TABLES:
            result = session.execute(
                text(f"DELETE FROM platform.{table} WHERE run_id = ANY(:run_ids)"),
                {"run_ids": list(run_ids)},
            )
            deleted[table] = int(result.rowcount)
        key_result = session.execute(
            text("DELETE FROM platform.idempotency_keys WHERE run_id = ANY(:run_ids)"),
            {"run_ids": list(run_ids)},
        )
        deleted["idempotency_keys"] = int(key_result.rowcount)
        run_result = session.execute(
            text("DELETE FROM platform.analysis_runs WHERE id = ANY(:run_ids)"),
            {"run_ids": list(run_ids)},
        )
        deleted["runs"] = int(run_result.rowcount)
        return deleted

    # -------------------------------------------------------------- recovery
    def recover_stale(
        self, older_than_seconds: int | None = None, max_attempts: int | None = None
    ) -> int:
        seconds = older_than_seconds or self._settings.stale_heartbeat_seconds
        attempts = max_attempts or self._settings.max_attempts
        recovered = 0
        with self._scope() as session:
            rows = session.execute(
                text(
                    "SELECT id, tenant_id, attempt FROM platform.analysis_runs"
                    " WHERE status <> ALL(:terminal_statuses)"
                    "   AND locked_by IS NOT NULL"
                    "   AND heartbeat_at IS NOT NULL"
                    "   AND heartbeat_at < now() - make_interval(secs => :seconds)"
                    " FOR UPDATE SKIP LOCKED"
                ),
                {
                    "seconds": seconds,
                    "terminal_statuses": sorted(TERMINAL_STATUSES),
                },
            ).mappings().all()
            for row in rows:
                run_id = str(row["id"])
                if int(row["attempt"]) >= attempts:
                    session.execute(
                        text(
                            "UPDATE platform.analysis_runs"
                            " SET status = 'FAILED', error_code = 'MAX_ATTEMPTS',"
                            "     error_message = 'Worker heartbeat expired too many times',"
                            "     locked_by = NULL, heartbeat_at = NULL, updated_at = now(),"
                            "     version = version + 1"
                            " WHERE id = :run_id"
                        ),
                        {"run_id": run_id},
                    )
                    self._append_event(
                        session,
                        run_id=run_id,
                        stage="RUNNING",
                        event_type=EVENT_STAGE_FAILED,
                        status="FAILED",
                        payload={"error_code": "MAX_ATTEMPTS"},
                    )
                else:
                    backoff = retry_backoff_seconds(
                        int(row["attempt"]),
                        base_seconds=self._settings.retry_backoff_seconds,
                        max_seconds=self._settings.retry_backoff_max_seconds,
                    )
                    session.execute(
                        text(
                            "UPDATE platform.analysis_runs"
                            " SET status = 'QUEUED', current_stage = 'QUEUED',"
                            "     locked_by = NULL, heartbeat_at = NULL,"
                            "     available_at = now() + make_interval(secs => :backoff),"
                            "     updated_at = now(), version = version + 1"
                            " WHERE id = :run_id"
                        ),
                        {"run_id": run_id, "backoff": backoff},
                    )
                    self._append_event(
                        session,
                        run_id=run_id,
                        stage="RUNNING",
                        event_type=EVENT_RUN_REQUEUED,
                        status="QUEUED",
                        payload={
                            "reason": "stale_heartbeat",
                            "attempt": int(row["attempt"]),
                            "backoff_seconds": backoff,
                        },
                    )
                    record_audit(
                        session,
                        tenant_id=str(row["tenant_id"]),
                        action="analysis.requeued",
                        decision="QUEUED",
                        run_id=run_id,
                        resource=f"run:{run_id}",
                        detail={
                            "reason": "stale_heartbeat",
                            "attempt": int(row["attempt"]),
                            "backoff_seconds": backoff,
                        },
                    )
                recovered += 1
        return recovered

    # ---------------------------------------------------------------- events
    def _append_event(
        self,
        session: Session,
        *,
        run_id: str,
        stage: str,
        event_type: str,
        status: str,
        duration_ms: int | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> int:
        seq = session.execute(
            text(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM platform.run_events"
                " WHERE run_id = :run_id"
            ),
            {"run_id": run_id},
        ).scalar_one()
        session.execute(
            text(
                "INSERT INTO platform.run_events"
                " (run_id, seq, stage, event_type, status, duration_ms, payload_json)"
                " VALUES (:run_id, :seq, :stage, :event_type, :status, :duration_ms,"
                " CAST(:payload AS jsonb))"
            ),
            {
                "run_id": run_id,
                "seq": int(seq),
                "stage": stage,
                "event_type": event_type,
                "status": status,
                "duration_ms": duration_ms,
                "payload": canonical_json(dict(payload or {})),
            },
        )
        return int(seq)
