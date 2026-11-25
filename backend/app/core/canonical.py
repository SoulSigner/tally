"""Canonical JSON and evidence hashing.

Every auditable number in Tally (SQL text, parameters, result rows, snapshot
metadata) is hashed with the same canonicalization rules so that two runs over
the same data produce the same digest. Floats are rejected on purpose: money is
stored as integer cents everywhere, so a float in evidence means a bug.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID


def to_jsonable(value: Any) -> Any:
    """Recursively convert a value into a deterministic JSON-compatible form."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        raise TypeError("float is not allowed in canonical evidence; use integer cents")
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise TypeError("naive datetime is not allowed; timestamps must carry a timezone")
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(item) for item in value]
    raise TypeError(f"value of type {type(value).__name__} is not canonical-JSON serializable")


def canonical_json(value: Any) -> str:
    """Serialize with sorted keys, compact separators and UTF-8 text kept readable."""
    return json.dumps(
        to_jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def result_hash(rows: Iterable[Mapping[str, Any]]) -> str:
    return sha256_hex(canonical_json([dict(row) for row in rows]))


def sql_hash(sql: str, params: Mapping[str, Any]) -> str:
    return sha256_hex(canonical_json({"sql": sql, "params": dict(params)}))


def evidence_hash(snapshot_id: str, sql_digest: str, result_digest: str) -> str:
    return sha256_hex(f"{snapshot_id}|{sql_digest}|{result_digest}")
