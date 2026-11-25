"""Unit tests for canonical JSON and evidence hashing.

These functions are the fragile core of auditability: if hashing is not
canonical, the same query can produce different evidence hashes on different
runs and every claim reference breaks.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.canonical import (
    canonical_json,
    evidence_hash,
    result_hash,
    sha256_hex,
    sql_hash,
    to_jsonable,
)


def test_canonical_json_sorts_keys_and_uses_compact_separators() -> None:
    assert canonical_json({"b": 2, "a": 1}) == '{"a":1,"b":2}'


def test_canonical_json_keeps_unicode_readable() -> None:
    assert canonical_json({"bucket": "时间性"}) == '{"bucket":"时间性"}'


def test_canonical_json_does_not_reformat_integer_cents() -> None:
    assert canonical_json({"amount_cents": 879200000}) == '{"amount_cents":879200000}'


def test_canonical_json_rejects_float_amounts() -> None:
    with pytest.raises(TypeError, match="float"):
        canonical_json({"amount_cents": 1.5})


def test_canonical_json_is_independent_of_dict_insertion_order() -> None:
    left = {"run_id": "run_1", "rows": [{"a": 1, "b": 2}]}
    right = {"rows": [{"b": 2, "a": 1}], "run_id": "run_1"}
    assert canonical_json(left) == canonical_json(right)


def test_to_jsonable_normalizes_utc_timestamps_to_iso8601_z() -> None:
    value = datetime(2026, 10, 31, 15, 59, 59, tzinfo=UTC)
    assert to_jsonable(value) == "2026-10-31T15:59:59.000000Z"


def test_to_jsonable_converts_non_utc_timestamps_to_utc() -> None:
    shanghai = timezone(timedelta(hours=8))
    value = datetime(2026, 10, 31, 23, 59, 59, tzinfo=shanghai)
    assert to_jsonable(value) == "2026-10-31T15:59:59.000000Z"


def test_to_jsonable_rejects_naive_timestamps() -> None:
    with pytest.raises(TypeError, match="timezone"):
        to_jsonable(datetime(2026, 10, 31, 23, 59, 59))


def test_to_jsonable_normalizes_dates() -> None:
    assert to_jsonable(date(2026, 10, 31)) == "2026-10-31"


def test_to_jsonable_keeps_decimal_exact_as_string() -> None:
    assert to_jsonable(Decimal("0.3948")) == "0.3948"


def test_to_jsonable_walks_nested_containers() -> None:
    value = {"rows": [{"ts": datetime(2026, 10, 1, tzinfo=UTC)}], "n": 2}
    assert to_jsonable(value) == {"rows": [{"ts": "2026-10-01T00:00:00.000000Z"}], "n": 2}


def test_sha256_hex_matches_known_vector() -> None:
    assert sha256_hex("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_result_hash_is_stable_when_row_key_order_changes() -> None:
    rows_a = [{"bucket": "timing", "amount_cents": -18000000}]
    rows_b = [{"amount_cents": -18000000, "bucket": "timing"}]
    assert result_hash(rows_a) == result_hash(rows_b)


def test_result_hash_changes_when_a_value_changes() -> None:
    assert result_hash([{"amount_cents": -18000000}]) != result_hash([{"amount_cents": -18000001}])


def test_sql_hash_is_independent_of_param_dict_order() -> None:
    sql = "SELECT 1 WHERE tenant_id = %(tenant_id)s"
    assert sql_hash(sql, {"tenant_id": "a", "period": "2026-10"}) == sql_hash(
        sql, {"period": "2026-10", "tenant_id": "a"}
    )


def test_sql_hash_changes_when_sql_changes() -> None:
    first = sql_hash("SELECT 1 WHERE tenant_id = %(tenant_id)s", {"tenant_id": "a"})
    second = sql_hash("SELECT 2 WHERE tenant_id = %(tenant_id)s", {"tenant_id": "a"})
    assert first != second


def test_evidence_hash_combines_snapshot_sql_and_result() -> None:
    snapshot = "snap-1"
    sql = sql_hash("SELECT 1", {})
    result = result_hash([{"n": 1}])
    digest = evidence_hash(snapshot, sql, result)
    assert digest == sha256_hex("snap-1|" + sql + "|" + result)
    assert evidence_hash("snap-2", sql, result) != digest
