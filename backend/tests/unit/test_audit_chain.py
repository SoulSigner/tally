"""Unit tests for the audit hash chain.

`audit_events` is append-only at the SQL level, but a table owner could still
rewrite a row. Chaining each entry to the previous hash makes any edit or
deletion detectable; the verifier can say exactly which row broke the chain.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.core.audit_chain import GENESIS_HASH, compute_entry_hash, verify_entries

CREATED_AT = datetime(2026, 11, 26, 1, 30, tzinfo=UTC)


def fields(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "tenant_id": "acme-retail",
        "actor_id": "00000000-0000-0000-0000-000000000001",
        "run_id": "run_chain",
        "action": "analysis.create",
        "resource": "run:run_chain",
        "decision": "ALLOW",
        "detail": {"period": "2026-10"},
        "created_at": CREATED_AT,
    }
    base.update(overrides)
    return base


def build_chain(count: int = 3) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    previous = GENESIS_HASH
    for index in range(count):
        entry_fields = fields(detail={"index": index})
        digest = compute_entry_hash(previous, **entry_fields)
        rows.append(
            {
                "id": index + 1,
                **entry_fields,
                "prev_hash": previous,
                "entry_hash": digest,
            }
        )
        previous = digest
    return rows


def test_entry_hash_is_deterministic() -> None:
    first = compute_entry_hash(GENESIS_HASH, **fields())
    second = compute_entry_hash(GENESIS_HASH, **fields())

    assert first == second
    assert len(first) == 64
    assert first != GENESIS_HASH


def test_entry_hash_depends_on_the_previous_hash() -> None:
    body = fields()

    assert compute_entry_hash(GENESIS_HASH, **body) != compute_entry_hash("a" * 64, **body)


def test_verify_entries_accepts_a_valid_chain() -> None:
    result = verify_entries(build_chain(3))

    assert result.ok is True
    assert result.checked == 3
    assert result.broken_at is None


def test_tampered_detail_is_detected_at_that_row() -> None:
    rows = build_chain(3)
    rows[1]["detail"] = {"index": 999}

    result = verify_entries(rows)

    assert result.ok is False
    assert result.broken_at == 2
    assert "hash" in (result.reason or "")


def test_tampered_action_is_detected() -> None:
    rows = build_chain(2)
    rows[0]["action"] = "analysis.delete"

    assert verify_entries(rows).ok is False


def test_deleted_entry_breaks_the_next_link() -> None:
    rows = build_chain(3)
    del rows[1]

    result = verify_entries(rows)

    assert result.ok is False
    assert result.broken_at == 3


def test_missing_hashes_are_reported_as_broken() -> None:
    rows = build_chain(2)
    rows[0]["entry_hash"] = None

    result = verify_entries(rows)

    assert result.ok is False
    assert result.broken_at == 1
