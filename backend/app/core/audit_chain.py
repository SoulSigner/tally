"""Audit hash chain: every entry binds to its predecessor.

`platform.audit_events` is append-only for the application role, but a table
owner (or a compromised migration) could still rewrite history. Each row carries
`prev_hash` and `entry_hash`: the entry hash is the SHA-256 of the canonical
field payload plus the previous hash, so editing or deleting a row breaks every
later link and the verifier can name the first broken row.

Concurrency is handled in `record_audit` with a transaction-level advisory lock,
so two writers cannot read the same predecessor and fork the chain.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from app.core.canonical import canonical_json

GENESIS_HASH = "0" * 64


@dataclass(frozen=True, slots=True)
class ChainVerification:
    ok: bool
    checked: int
    broken_at: int | None = None
    reason: str | None = None


def _created_at_text(value: Any) -> str:
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return moment.astimezone(UTC).isoformat(timespec="microseconds")
    return str(value)


def entry_payload(
    *,
    tenant_id: str,
    actor_id: str | None,
    run_id: str | None,
    action: str,
    resource: str | None,
    decision: str,
    detail: Mapping[str, Any] | None,
    created_at: Any,
) -> str:
    return canonical_json(
        {
            "tenant_id": tenant_id,
            "actor_id": actor_id,
            "run_id": run_id,
            "action": action,
            "resource": resource,
            "decision": decision,
            "detail": dict(detail or {}),
            "created_at": _created_at_text(created_at),
        }
    )


def compute_entry_hash(prev_hash: str, **fields: Any) -> str:
    payload = entry_payload(**fields)
    return sha256(f"{prev_hash}\n{payload}".encode()).hexdigest()


def _row_fields(row: Mapping[str, Any]) -> dict[str, Any]:
    detail = row.get("detail", row.get("detail_json"))
    return {
        "tenant_id": str(row["tenant_id"]),
        "actor_id": row.get("actor_id"),
        "run_id": row.get("run_id"),
        "action": str(row["action"]),
        "resource": row.get("resource"),
        "decision": str(row["decision"]),
        "detail": detail,
        "created_at": row["created_at"],
    }


def verify_entries(rows: Iterable[Mapping[str, Any]]) -> ChainVerification:
    """Walk rows ordered by id and verify every hash link."""
    previous = GENESIS_HASH
    checked = 0
    for row in rows:
        checked += 1
        row_id = int(row["id"])
        stored_prev = row.get("prev_hash")
        stored_hash = row.get("entry_hash")
        if not stored_prev or not stored_hash:
            return ChainVerification(
                ok=False,
                checked=checked,
                broken_at=row_id,
                reason="missing prev_hash/entry_hash",
            )
        if stored_prev != previous:
            return ChainVerification(
                ok=False,
                checked=checked,
                broken_at=row_id,
                reason="prev_hash does not link to the previous entry",
            )
        expected = compute_entry_hash(stored_prev, **_row_fields(row))
        if expected != stored_hash:
            return ChainVerification(
                ok=False,
                checked=checked,
                broken_at=row_id,
                reason="entry hash mismatch (row was modified)",
            )
        previous = stored_hash
    return ChainVerification(ok=True, checked=checked)
