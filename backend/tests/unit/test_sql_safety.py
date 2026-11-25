"""Unit tests for the SQL-safety helpers used by the policy guard.

The helpers only prepare SQL *for parsing*; the substituted text is never
executed. Tests cover literal formatting, placeholder binding and the literal
comparison used for tenant/period checks.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlglot import exp, parse_one

from app.domain.sql_safety import bind_for_parsing, literal_matches, sql_literal


def test_sql_literal_formats_scalars() -> None:
    assert sql_literal(None) == "NULL"
    assert sql_literal(True) == "TRUE"
    assert sql_literal(False) == "FALSE"
    assert sql_literal(42) == "42"
    assert sql_literal(1.5) == "1.5"
    assert sql_literal(Decimal("12.30")) == "12.30"
    assert sql_literal("acme-retail") == "'acme-retail'"


def test_sql_literal_escapes_quotes() -> None:
    assert sql_literal("O'Brien") == "'O''Brien'"


def test_sql_literal_normalizes_datetimes_to_utc() -> None:
    naive = datetime(2026, 10, 1, 12, 0)
    aware = datetime(
        2026, 10, 1, 20, 0, tzinfo=timezone(timedelta(hours=8))
    )

    assert sql_literal(naive) == "'2026-10-01T12:00:00+00:00'"
    assert sql_literal(aware) == "'2026-10-01T12:00:00+00:00'"


def test_bind_for_parsing_replaces_named_placeholders() -> None:
    sql = "SELECT 1 WHERE tenant_id = %(tenant_id)s AND period = %(period)s"

    bound, missing = bind_for_parsing(sql, {"tenant_id": "acme-retail", "period": "2026-10"})

    assert "acme-retail" in bound
    assert "2026-10" in bound
    assert missing == set()


def test_bind_for_parsing_reports_missing_parameters_as_null() -> None:
    bound, missing = bind_for_parsing("SELECT %(a)s, %(b)s", {"a": 1})

    assert missing == {"b"}
    assert "NULL" in bound


def test_bind_for_parsing_unwraps_list_parameters() -> None:
    bound, missing = bind_for_parsing(
        "SELECT * FROM t WHERE x = ANY(%(keys)s)", {"keys": ["a", "b"]}
    )
    empty, empty_missing = bind_for_parsing("SELECT %(keys)s", {"keys": []})

    assert "'a'" in bound
    assert "NULL" in empty
    assert missing == empty_missing == set()


@pytest.mark.parametrize(
    ("sql", "value", "expected"),
    [
        ("SELECT 1 WHERE x = 'acme'", "acme", True),
        ("SELECT 1 WHERE x = 'acme'", "globex", False),
        ("SELECT 1 WHERE x = 7", 7, True),
        ("SELECT 1 WHERE x = 7", 8, False),
    ],
)
def test_literal_matches_reads_literal_nodes(sql: str, value: object, expected: bool) -> None:
    literals = list(parse_one(sql).find_all(exp.Literal))
    node = literals[-1]

    assert literal_matches(node, value) is expected


def test_literal_matches_rejects_non_literals_and_bad_numbers() -> None:
    column = parse_one("SELECT tenant_id FROM t").find(exp.Column)
    numeric_literal = exp.Literal.number("abc")

    assert literal_matches(column, "acme") is False
    assert literal_matches(exp.Literal.number("5"), "not-a-number") is False
    assert literal_matches(numeric_literal, 5) is False
