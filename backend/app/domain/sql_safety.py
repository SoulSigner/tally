"""Helpers for inspecting parameterized SQL without executing it.

The compiler emits psycopg named placeholders (``%(tenant_id)s``). sqlglot cannot
parse those, so the guard replaces them with type-matched literals for *analysis
only*. The substituted text is never executed: the executor always receives the
original SQL and the original parameter dictionary.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

PLACEHOLDER = re.compile(r"%\(([A-Za-z_][A-Za-z0-9_]*)\)s")


def sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=UTC)
        return f"'{moment.astimezone(UTC).isoformat()}'"
    return "'" + str(value).replace("'", "''") + "'"


def bind_for_parsing(sql: str, params: Mapping[str, Any]) -> tuple[str, set[str]]:
    """Return SQL with placeholders replaced by literals, plus missing param names."""
    missing: set[str] = set()

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in params:
            missing.add(name)
            return "NULL"
        value = params[name]
        if isinstance(value, (list, tuple)):
            value = value[0] if value else None
        return sql_literal(value)

    return PLACEHOLDER.sub(replace, sql), missing


def literal_matches(node: Any, value: Any) -> bool:
    """Check whether an AST node is a literal equal to ``value``."""
    from sqlglot import exp

    if not isinstance(node, exp.Literal):
        return False
    if node.is_string:
        return value is not None and node.this == str(value)
    try:
        return bool(int(node.this) == value)
    except (TypeError, ValueError):
        return False
