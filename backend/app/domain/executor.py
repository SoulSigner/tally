"""Read-only query executor.

Every analysis query runs as the `tally_reader` role inside a REPEATABLE READ
READ ONLY transaction with a transaction-local tenant setting and statement
timeout. A run can hold one reader session while its queries execute, so two
queries in the same stage observe the same database snapshot; the session is
closed before the report LLM call.

Results are normalized to canonical JSON and hashed so the report can cite
`evidence_hash` later.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from time import perf_counter
from typing import Any

import psycopg

from app.config import get_settings
from app.core.canonical import result_hash, sql_hash, to_jsonable
from app.core.errors import QueryExecutionError, QueryTimeout, RowLimitExceeded
from app.domain.compiler import CompiledQuery
from app.domain.context import ExecutionContext


@dataclass(frozen=True, slots=True)
class QueryEvidence:
    query_key: str
    purpose: str
    sql: str
    params: dict[str, Any]
    sql_hash: str
    result: list[dict[str, Any]]
    result_hash: str
    snapshot_id: str
    cost_estimate: float | None
    latency_ms: int
    row_count: int


def _to_dsn(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


class ReaderExecutor:
    def __init__(
        self,
        reader_dsn: str | None = None,
        *,
        timeout_ms: int | None = None,
        max_rows: int | None = None,
    ) -> None:
        settings = get_settings()
        self.reader_dsn = reader_dsn or _to_dsn(settings.reader_database_url)
        self.timeout_ms = timeout_ms if timeout_ms is not None else settings.query_timeout_ms
        self.max_rows = max_rows if max_rows is not None else settings.max_rows
        self._sessions: dict[str, psycopg.Connection[Any]] = {}

    # --------------------------------------------------------------- sessions
    def _open(self, ctx: ExecutionContext) -> psycopg.Connection[Any]:
        conn = psycopg.connect(self.reader_dsn)
        try:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (ctx.tenant_id,))
            conn.execute(
                "SELECT set_config('statement_timeout', %s, true)",
                (f"{self.timeout_ms}ms",),
            )
        except Exception:
            conn.close()
            raise
        return conn

    def begin(self, ctx: ExecutionContext, snapshot_id: str) -> None:  # noqa: ARG002
        """Open or reuse the run-scoped reader transaction."""
        if ctx.run_id not in self._sessions:
            self._sessions[ctx.run_id] = self._open(ctx)

    def close(self, run_id: str) -> None:
        """Roll back and forget the run-scoped transaction, if any."""
        conn = self._sessions.pop(run_id, None)
        if conn is not None:
            conn.close()

    @contextmanager
    def _session(
        self, ctx: ExecutionContext, snapshot_id: str
    ) -> Iterator[psycopg.Connection[Any]]:
        if ctx.run_id in self._sessions:
            yield self._sessions[ctx.run_id]
            return
        conn = self._open(ctx)
        try:
            yield conn
        finally:
            conn.close()

    # -------------------------------------------------------------- execution
    def execute(
        self, compiled: CompiledQuery, ctx: ExecutionContext, snapshot_id: str
    ) -> QueryEvidence:
        with self._session(ctx, snapshot_id) as conn:
            return self._execute_one(conn, compiled, snapshot_id)

    def execute_many(
        self,
        queries: Sequence[CompiledQuery],
        ctx: ExecutionContext,
        snapshot_id: str,
    ) -> list[QueryEvidence]:
        """Run several queries inside one REPEATABLE READ transaction."""
        if not queries:
            return []
        with self._session(ctx, snapshot_id) as conn:
            return [self._execute_one(conn, query, snapshot_id) for query in queries]

    def _execute_one(
        self,
        conn: psycopg.Connection[Any],
        compiled: CompiledQuery,
        snapshot_id: str,
    ) -> QueryEvidence:
        started = perf_counter()
        try:
            cursor = conn.execute(compiled.sql, compiled.params)
            columns = [column.name for column in (cursor.description or ())]
            raw_rows = cursor.fetchmany(self.max_rows + 1)
        except psycopg.errors.QueryCanceled as exc:
            raise QueryTimeout(f"query exceeded the {self.timeout_ms}ms statement timeout") from exc
        except psycopg.errors.ReadOnlySqlTransaction as exc:
            raise QueryExecutionError("read-only transaction rejected the statement") from exc
        except psycopg.errors.InsufficientPrivilege as exc:
            raise QueryExecutionError("database role denied the statement") from exc
        except psycopg.Error as exc:
            raise QueryExecutionError(
                f"query execution failed ({type(exc).__name__})"
            ) from exc

        if len(raw_rows) > self.max_rows:
            raise RowLimitExceeded(f"query returned more than {self.max_rows} rows")

        result = [
            {column: to_jsonable(value) for column, value in zip(columns, row, strict=True)}
            for row in raw_rows
        ]
        latency_ms = int(round((perf_counter() - started) * 1000))
        return QueryEvidence(
            query_key=compiled.query_key,
            purpose=compiled.purpose,
            sql=compiled.sql,
            params=dict(compiled.params),
            sql_hash=sql_hash(compiled.sql, compiled.params),
            result=result,
            result_hash=result_hash(result),
            snapshot_id=snapshot_id,
            cost_estimate=compiled.cost_units,
            latency_ms=latency_ms,
            row_count=len(result),
        )
