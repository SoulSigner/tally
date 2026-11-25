"""Audit log service (append-only for the app role)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.canonical import canonical_json
from app.db.session import get_session_factory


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
) -> None:
    """Append an audit row inside an existing transaction."""
    session.execute(
        text(
            "INSERT INTO platform.audit_events"
            " (tenant_id, actor_id, run_id, action, resource, decision, detail_json)"
            " VALUES (:tenant_id, CAST(:actor_id AS uuid), :run_id, :action,"
            "  :resource, :decision, CAST(:detail AS jsonb))"
        ),
        {
            "tenant_id": tenant_id,
            "actor_id": actor_id,
            "run_id": run_id,
            "action": action,
            "resource": resource,
            "decision": decision,
            "detail": canonical_json(detail or {}),
        },
    )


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
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    "SELECT id, tenant_id, actor_id::text AS actor_id, run_id, action,"
                    "       resource, decision, detail_json, created_at"
                    " FROM platform.audit_events"
                    f"{where}"
                    " ORDER BY id DESC LIMIT :limit"
                ),
                params,
            ).mappings().all()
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
            )
            for row in rows
        ]
