"""Operations metrics: queue depth, run outcomes, stage latency, LLM usage.

The snapshot is tenant-scoped for run-derived numbers (an admin must not see
another tenant's questions or run counts) and platform-wide for worker/reaper
liveness. A short in-process TTL cache keeps the aggregate queries off the hot
path; the endpoint never returns question text or other PII.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.db.session import get_session_factory
from app.services.audit import AuditService

DEFAULT_TTL_SECONDS = 10.0
LATENCY_WINDOW_HOURS = 24


class OpsMetricsService:
    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def clear(self) -> None:
        self._cache.clear()

    def snapshot(self, tenant_id: str) -> dict[str, Any]:
        now = self._clock()
        cached = self._cache.get(tenant_id)
        if cached is not None and now - cached[0] < self._ttl_seconds:
            return cached[1]
        payload = self._build(tenant_id)
        self._cache[tenant_id] = (now, payload)
        return payload

    def _build(self, tenant_id: str) -> dict[str, Any]:
        with get_session_factory()() as session:
            queue = (
                session.execute(
                    text(
                        "SELECT"
                        "  count(*) FILTER (WHERE available_at <= now()) AS queued,"
                        "  count(*) FILTER (WHERE available_at > now()) AS delayed,"
                        "  COALESCE(EXTRACT(EPOCH FROM ("
                        "    now() - min(created_at) FILTER (WHERE available_at <= now())"
                        "  )), 0) AS oldest_queued_age_s"
                        " FROM platform.analysis_runs"
                        " WHERE tenant_id = :tenant_id AND status = 'QUEUED'"
                    ),
                    {"tenant_id": tenant_id},
                )
                .mappings()
                .one()
            )
            status_rows = (
                session.execute(
                    text(
                        "SELECT status, count(*) AS count"
                        " FROM platform.analysis_runs"
                        " WHERE tenant_id = :tenant_id"
                        " GROUP BY status"
                    ),
                    {"tenant_id": tenant_id},
                )
                .mappings()
                .all()
            )
            latency = (
                session.execute(
                    text(
                        "SELECT"
                        "  COALESCE(percentile_cont(0.5) WITHIN GROUP"
                        "    (ORDER BY e.duration_ms), 0) AS p50,"
                        "  COALESCE(percentile_cont(0.95) WITHIN GROUP"
                        "    (ORDER BY e.duration_ms), 0) AS p95,"
                        "  count(*) AS samples"
                        " FROM platform.run_events e"
                        " JOIN platform.analysis_runs r ON r.id = e.run_id"
                        " WHERE r.tenant_id = :tenant_id"
                        "   AND e.event_type = 'stage_completed'"
                        "   AND e.duration_ms IS NOT NULL"
                        "   AND e.created_at > now() - make_interval(hours => :hours)"
                    ),
                    {"tenant_id": tenant_id, "hours": LATENCY_WINDOW_HOURS},
                )
                .mappings()
                .one()
            )
            llm = (
                session.execute(
                    text(
                        "SELECT"
                        "  count(*) FILTER"
                        "    (WHERE e.payload_json->>'model' IS NOT NULL) AS calls,"
                        "  COALESCE(sum("
                        "    (e.payload_json->>'prompt_tokens')::bigint), 0) AS prompt_tokens,"
                        "  COALESCE(sum("
                        "    (e.payload_json->>'completion_tokens')::bigint), 0) AS completion_tokens,"
                        "  COALESCE(avg(CASE"
                        "    WHEN e.payload_json->>'used_fallback' = 'true'"
                        "    THEN 1.0 ELSE 0.0 END), 0) AS fallback_rate"
                        " FROM platform.run_events e"
                        " JOIN platform.analysis_runs r ON r.id = e.run_id"
                        " WHERE r.tenant_id = :tenant_id"
                        "   AND e.stage IN ('plan', 'report')"
                        "   AND e.event_type = 'stage_completed'"
                        "   AND e.created_at > now() - make_interval(hours => :hours)"
                    ),
                    {"tenant_id": tenant_id, "hours": LATENCY_WINDOW_HOURS},
                )
                .mappings()
                .one()
            )

        workers, reaper = self._poll_markers()
        audit_ok = AuditService().verify_chain().ok
        return {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "queued": int(queue["queued"] or 0),
            "delayed": int(queue["delayed"] or 0),
            "oldest_queued_age_s": round(float(queue["oldest_queued_age_s"] or 0), 1),
            "runs_by_status": {str(row["status"]): int(row["count"]) for row in status_rows},
            "stage_latency_ms": {
                "p50": round(float(latency["p50"] or 0), 1),
                "p95": round(float(latency["p95"] or 0), 1),
                "samples": int(latency["samples"] or 0),
            },
            "llm_calls": int(llm["calls"] or 0),
            "prompt_tokens": int(llm["prompt_tokens"] or 0),
            "completion_tokens": int(llm["completion_tokens"] or 0),
            "fallback_rate": round(float(llm["fallback_rate"] or 0), 4),
            "workers": workers,
            "reaper": reaper,
            "audit_chain_ok": audit_ok,
        }

    def _poll_markers(self) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        moment = datetime.now(UTC)
        with get_session_factory()() as session:
            rows = (
                session.execute(
                    text(
                        "SELECT key, value FROM platform.app_meta"
                        " WHERE key = 'worker_last_poll'"
                        "    OR key LIKE 'worker_last_poll:%'"
                        "    OR key = 'reaper_last_poll'"
                    )
                )
                .mappings()
                .all()
            )
        workers: list[dict[str, Any]] = []
        reaper: dict[str, Any] | None = None
        for row in rows:
            entry = self._marker_entry(str(row["key"]), row["value"], moment)
            if entry is None:
                continue
            if row["key"] == "reaper_last_poll":
                reaper = entry
            else:
                workers.append(entry)
        workers.sort(key=lambda item: float(item["age_s"]))
        return workers, reaper

    @staticmethod
    def _marker_entry(key: str, raw: Any, moment: datetime) -> dict[str, Any] | None:
        try:
            parsed = json.loads(str(raw))
            at = datetime.fromisoformat(str(parsed["at"]))
        except (TypeError, ValueError, KeyError):
            return None
        if at.tzinfo is None:
            at = at.replace(tzinfo=UTC)
        return {
            "worker_id": parsed.get("worker_id") or key,
            "last_poll": at.isoformat(timespec="seconds"),
            "age_s": round((moment - at).total_seconds(), 1),
        }
