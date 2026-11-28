"""Audit log service (append-only for the app role).

Every append writes `prev_hash`/`entry_hash`, so the whole table forms a hash
chain that `verify_chain()` (and `python -m app.scripts.verify_audit_chain`) can
check row by row. A transaction-level advisory lock serializes appends: without
it two concurrent writers would read the same predecessor and fork the chain.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit_chain import (
    GENESIS_HASH,
    ChainVerification,
    compute_entry_hash,
    verify_entries,
)
from app.core.canonical import canonical_json
from app.db.session import get_session_factory, reset_tenant_id, set_tenant_id, worker_scope

AUDIT_CHAIN_LOCK_KEY = "platform.audit_events"


def _last_entry_hash(session: Session) -> str:
    return (
        session.execute(text("SELECT platform.last_audit_hash()")).scalar_one_or_none()
        or GENESIS_HASH
    )


def record_audit(
    session: Session,
    *,
    tenant_id: str,
    action: str,
    decision: str,
    actor_id: str | None = None,
    run_id: str | None = None,
    resource: str | None = None,
    detail: dict[str, Any] | None = None,
) -> str:
    """Append an audit row inside an existing transaction; returns its entry hash."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key)::bigint)"),
        {"key": AUDIT_CHAIN_LOCK_KEY},
    )
    detail_payload = dict(detail or {})
    created_at = datetime.now(UTC)
    previous = _last_entry_hash(session)
    entry_hash = compute_entry_hash(
        previous,
        tenant_id=tenant_id,
        actor_id=actor_id,
        run_id=run_id,
        action=action,
        resource=resource,
        decision=decision,
        detail=detail_payload,
        created_at=created_at,
    )
    session.execute(
        text(
            "INSERT INTO platform.audit_events"
            " (tenant_id, actor_id, run_id, action, resource, decision, detail_json,"
            "  created_at, prev_hash, entry_hash)"
            " VALUES (:tenant_id, CAST(:actor_id AS uuid), :run_id, :action,"
            "  :resource, :decision, CAST(:detail AS jsonb), :created_at,"
            "  :prev_hash, :entry_hash)"
        ),
        {
            "tenant_id": tenant_id,
            "actor_id": actor_id,
            "run_id": run_id,
            "action": action,
            "resource": resource,
            "decision": decision,
            "detail": canonical_json(detail_payload),
            "created_at": created_at,
            "prev_hash": previous,
            "entry_hash": entry_hash,
        },
    )
    return entry_hash


@dataclass(frozen=True, slots=True)
class AuditEventRecord:
    id: int
    tenant_id: str
    actor_id: str | None
    run_id: str | None
    action: str
    resource: str | None
    decision: str
    detail: dict[str, Any]
    created_at: datetime
    prev_hash: str | None = None
    entry_hash: str | None = None


class AuditService:
    def __init__(self, session_factory: Any | None = None) -> None:
        self._session_factory = session_factory or get_session_factory()

    def record(
        self,
        *,
        tenant_id: str,
        action: str,
        decision: str,
        actor_id: str | None = None,
        run_id: str | None = None,
        resource: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        token = set_tenant_id(tenant_id)
        try:
            with self._session_factory() as session:
                record_audit(
                    session,
                    tenant_id=tenant_id,
                    action=action,
                    decision=decision,
                    actor_id=actor_id,
                    run_id=run_id,
                    resource=resource,
                    detail=detail,
                )
                session.commit()
        finally:
            reset_tenant_id(token)

    def list(
        self,
        *,
        tenant_id: str | None = None,
        run_id: str | None = None,
        decision: str | None = None,
        action: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        before_id: int | None = None,
        limit: int = 50,
    ) -> list[AuditEventRecord]:
        clauses: list[str] = []
        params: dict[str, Any] = {"limit": limit}
        if tenant_id:
            clauses.append("tenant_id = :tenant_id")
            params["tenant_id"] = tenant_id
        if run_id:
            clauses.append("run_id = :run_id")
            params["run_id"] = run_id
        if decision:
            clauses.append("decision = :decision")
            params["decision"] = decision
        if action:
            clauses.append("action = :action")
            params["action"] = action
        if since:
            clauses.append("created_at >= :since")
            params["since"] = since
        if until:
            clauses.append("created_at <= :until")
            params["until"] = until
        if before_id:
            clauses.append("id < :before_id")
            params["before_id"] = before_id
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        if tenant_id is None:
            # No tenant filter means the caller is inspecting the global chain
            # (CLI/tests); use the trusted worker role for that cross-tenant read.
            with worker_scope(), self._session_factory() as session:
                rows = session.execute(
                    text(
                        "SELECT id, tenant_id, actor_id::text AS actor_id, run_id, action,"
                        "       resource, decision, detail_json, created_at, prev_hash, entry_hash"
                        " FROM platform.audit_events"
                        f"{where}"
                        " ORDER BY id DESC LIMIT :limit"
                    ),
                    params,
                ).mappings().all()
        else:
            token = set_tenant_id(tenant_id)
            try:
                with self._session_factory() as session:
                    rows = session.execute(
                        text(
                            "SELECT id, tenant_id, actor_id::text AS actor_id, run_id, action,"
                            "       resource, decision, detail_json, created_at, prev_hash, entry_hash"
                            " FROM platform.audit_events"
                            f"{where}"
                            " ORDER BY id DESC LIMIT :limit"
                        ),
                        params,
                    ).mappings().all()
            finally:
                reset_tenant_id(token)
        return [
            AuditEventRecord(
                id=int(row["id"]),
                tenant_id=str(row["tenant_id"]),
                actor_id=row["actor_id"],
                run_id=row["run_id"],
                action=str(row["action"]),
                resource=row["resource"],
                decision=str(row["decision"]),
                detail=row["detail_json"] or {},
                created_at=row["created_at"],
                prev_hash=row["prev_hash"],
                entry_hash=row["entry_hash"],
            )
            for row in rows
        ]

    def verify_chain(self) -> ChainVerification:
        """Verify every audit row in id order (worker-role cross-tenant read)."""
        with worker_scope(), self._session_factory() as session:
            rows = session.execute(
                text(
                    "SELECT id, tenant_id, actor_id::text AS actor_id, run_id, action,"
                    "       resource, decision, detail_json AS detail, created_at,"
                    "       prev_hash, entry_hash"
                    " FROM platform.audit_events ORDER BY id"
                )
            ).mappings().all()
        return verify_entries(rows)
