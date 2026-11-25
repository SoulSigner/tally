"""Evidence, claims and report persistence for the analysis pipeline."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import text

from app.core.canonical import canonical_json
from app.db.session import get_session_factory, session_scope
from app.domain.executor import QueryEvidence


class EvidenceService:
    def __init__(self, session_factory: Any | None = None) -> None:
        self._session_factory = session_factory or get_session_factory()

    def exists(self, run_id: str, query_key: str) -> bool:
        with self._session_factory() as session:
            return bool(
                session.execute(
                    text(
                        "SELECT 1 FROM platform.query_evidence"
                        " WHERE run_id = :run_id AND query_key = :query_key"
                    ),
                    {"run_id": run_id, "query_key": query_key},
                ).fetchone()
            )

    def save(self, run_id: str, evidence: QueryEvidence) -> None:
        with session_scope() as session:
            session.execute(
                text(
                    "INSERT INTO platform.query_evidence"
                    " (run_id, query_key, purpose, sql_text, params_json, sql_hash,"
                    "  result_json, result_hash, snapshot_id, cost_estimate, latency_ms, row_count)"
                    " VALUES (:run_id, :query_key, :purpose, :sql_text, CAST(:params AS jsonb),"
                    "  :sql_hash, CAST(:result AS jsonb), :result_hash, :snapshot_id,"
                    "  :cost_estimate, :latency_ms, :row_count)"
                    " ON CONFLICT (run_id, query_key) DO NOTHING"
                ),
                {
                    "run_id": run_id,
                    "query_key": evidence.query_key,
                    "purpose": evidence.purpose,
                    "sql_text": evidence.sql,
                    "params": canonical_json(evidence.params),
                    "sql_hash": evidence.sql_hash,
                    "result": canonical_json(evidence.result),
                    "result_hash": evidence.result_hash,
                    "snapshot_id": evidence.snapshot_id,
                    "cost_estimate": evidence.cost_estimate,
                    "latency_ms": evidence.latency_ms,
                    "row_count": evidence.row_count,
                },
            )

    def load(self, run_id: str) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    "SELECT query_key, purpose, result_json, result_hash, sql_hash,"
                    "       snapshot_id, row_count, cost_estimate, latency_ms"
                    " FROM platform.query_evidence WHERE run_id = :run_id"
                    " ORDER BY id"
                ),
                {"run_id": run_id},
            ).mappings().all()
        return [
            {
                "query_key": row["query_key"],
                "purpose": row["purpose"],
                "result": row["result_json"],
                "result_hash": row["result_hash"],
                "sql_hash": row["sql_hash"],
                "snapshot_id": row["snapshot_id"],
                "row_count": row["row_count"],
                "cost_estimate": float(row["cost_estimate"])
                if row["cost_estimate"] is not None
                else None,
                "latency_ms": row["latency_ms"],
            }
            for row in rows
        ]

    def load_detail(self, run_id: str, query_key: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "SELECT query_key, purpose, sql_text, params_json, sql_hash,"
                    "       result_json, result_hash, snapshot_id, cost_estimate,"
                    "       latency_ms, row_count"
                    " FROM platform.query_evidence"
                    " WHERE run_id = :run_id AND query_key = :query_key"
                ),
                {"run_id": run_id, "query_key": query_key},
            ).mappings().one_or_none()
        if row is None:
            return None
        return {
            "query_key": row["query_key"],
            "purpose": row["purpose"],
            "sql": row["sql_text"],
            "params": row["params_json"],
            "sql_hash": row["sql_hash"],
            "result": row["result_json"],
            "result_hash": row["result_hash"],
            "snapshot_id": row["snapshot_id"],
            "cost_estimate": float(row["cost_estimate"])
            if row["cost_estimate"] is not None
            else None,
            "latency_ms": row["latency_ms"],
            "row_count": row["row_count"],
        }


class ClaimService:
    def __init__(self, session_factory: Any | None = None) -> None:
        self._session_factory = session_factory or get_session_factory()

    def replace(self, run_id: str, claims: Sequence[Mapping[str, Any]]) -> None:
        with session_scope() as session:
            session.execute(
                text("DELETE FROM platform.claims WHERE run_id = :run_id"),
                {"run_id": run_id},
            )
            for claim in claims:
                session.execute(
                    text(
                        "INSERT INTO platform.claims"
                        " (run_id, claim_key, text, value_cents, unit, bucket, query_id,"
                        "  evidence_hash, verified)"
                        " VALUES (:run_id, :claim_key, :text, :value_cents, :unit, :bucket,"
                        "  :query_id, :evidence_hash, :verified)"
                    ),
                    {
                        "run_id": run_id,
                        "claim_key": claim["claim_key"],
                        "text": claim["text"],
                        "value_cents": claim.get("value_cents"),
                        "unit": claim.get("unit"),
                        "bucket": claim.get("bucket"),
                        "query_id": claim.get("query_id"),
                        "evidence_hash": claim.get("evidence_hash"),
                        "verified": bool(claim.get("verified", False)),
                    },
                )

    def load(self, run_id: str) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    "SELECT claim_key, text, value_cents, unit, bucket, query_id,"
                    "       evidence_hash, verified"
                    " FROM platform.claims WHERE run_id = :run_id ORDER BY id"
                ),
                {"run_id": run_id},
            ).mappings().all()
        return [dict(row) for row in rows]

    def mark_verified(self, run_id: str, claim_keys: Sequence[str]) -> None:
        if not claim_keys:
            return
        with session_scope() as session:
            session.execute(
                text(
                    "UPDATE platform.claims SET verified = true"
                    " WHERE run_id = :run_id AND claim_key = ANY(:keys)"
                ),
                {"run_id": run_id, "keys": list(claim_keys)},
            )


class ReportService:
    def __init__(self, session_factory: Any | None = None) -> None:
        self._session_factory = session_factory or get_session_factory()

    def save(self, run_id: str, markdown: str, structured: Mapping[str, Any]) -> None:
        with session_scope() as session:
            session.execute(
                text(
                    "INSERT INTO platform.reports (run_id, markdown, structured_json)"
                    " VALUES (:run_id, :markdown, CAST(:structured AS jsonb))"
                    " ON CONFLICT (run_id) DO UPDATE"
                    " SET markdown = EXCLUDED.markdown,"
                    "     structured_json = EXCLUDED.structured_json"
                ),
                {
                    "run_id": run_id,
                    "markdown": markdown,
                    "structured": canonical_json(dict(structured)),
                },
            )

    def load(self, run_id: str) -> dict[str, Any] | None:
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "SELECT markdown, structured_json FROM platform.reports"
                    " WHERE run_id = :run_id"
                ),
                {"run_id": run_id},
            ).mappings().one_or_none()
        if row is None:
            return None
        return {
            "markdown": row["markdown"],
            "structured": row["structured_json"],
        }
