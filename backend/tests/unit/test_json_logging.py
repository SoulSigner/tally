"""Unit tests for the structured JSON logging setup.

API and worker logs must be machine-readable, carry the trace fields
(request_id/run_id/tenant_id/stage/latency_ms/error_code) and never leak
secrets, JWTs, PII or raw SQL results.
"""

from __future__ import annotations

import io
import json
import logging

import pytest

from app.core.logging import JsonFormatter, configure_logging, redact_text


def make_record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord(
        name="tally.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=(),
        exc_info=None,
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_formatter_emits_json_with_the_trace_fields() -> None:
    record = make_record(
        "run claimed",
        request_id="req_1",
        run_id="run_1",
        tenant_id="acme-retail",
        stage="execute",
        latency_ms=42,
        error_code=None,
    )

    payload = json.loads(JsonFormatter().format(record))

    assert payload["level"] == "INFO"
    assert payload["logger"] == "tally.test"
    assert payload["message"] == "run claimed"
    assert payload["request_id"] == "req_1"
    assert payload["run_id"] == "run_1"
    assert payload["tenant_id"] == "acme-retail"
    assert payload["stage"] == "execute"
    assert payload["latency_ms"] == 42
    assert "ts" in payload


def test_formatter_redacts_secrets_and_pii_from_the_message() -> None:
    message = (
        "login password=hunter2 Authorization: Bearer abc.def.ghi "
        "key sk-1234567890abcdef mail analyst@acme.test phone 13800138000"
    )

    rendered = JsonFormatter().format(make_record(message))

    for raw in ("hunter2", "abc.def.ghi", "sk-1234567890abcdef", "analyst@acme.test", "13800138000"):
        assert raw not in rendered
    assert "a***t" in rendered
    assert "1***0" in rendered


def test_formatter_drops_unknown_extras_such_as_sql() -> None:
    record = make_record(
        "query executed",
        run_id="run_1",
        sql="SELECT * FROM analytics.orders",
        result_json='[{"gross_amount_cents": 1}]',
    )

    payload = json.loads(JsonFormatter().format(record))

    assert "sql" not in payload
    assert "result_json" not in payload
    assert "SELECT" not in json.dumps(payload)


def test_formatter_reports_the_exception_type_without_a_traceback() -> None:
    try:
        raise RuntimeError("boom password=hunter2")
    except RuntimeError:
        import sys

        record = logging.LogRecord(
            name="tally.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="run failed",
            args=(),
            exc_info=sys.exc_info(),
        )

    payload = json.loads(JsonFormatter().format(record))

    assert payload["error"]["type"] == "RuntimeError"
    assert "hunter2" not in json.dumps(payload)
    assert "Traceback" not in json.dumps(payload)


def test_redact_text_masks_tokens_jwts_and_pii() -> None:
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyXzEifQ.c2lnbmF0dXJl"
    text = f"Authorization: Bearer {jwt} api_key=sk-live-12345678 mail a.b@example.com"

    redacted = redact_text(text)

    assert jwt not in redacted
    assert "sk-live-12345678" not in redacted
    assert "a.b@example.com" not in redacted


def test_configure_logging_installs_the_json_formatter() -> None:
    stream = io.StringIO()

    previous_handlers = logging.getLogger().handlers[:]
    previous_level = logging.getLogger().level
    try:
        configure_logging(level="INFO", stream=stream)
        logging.getLogger("tally.test").info("hello json")
    finally:
        root = logging.getLogger()
        root.handlers = previous_handlers
        root.setLevel(previous_level)

    payload = json.loads(stream.getvalue().strip().splitlines()[-1])
    assert payload["message"] == "hello json"
    assert payload["logger"] == "tally.test"


def test_worker_logs_carry_the_run_id(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from app.config import Settings
    from app.workers.analysis_worker import AnalysisWorker

    class FakeRuns:
        def claim_next(self, worker_id: str) -> SimpleNamespace:
            del worker_id
            return SimpleNamespace(id="run_9", current_stage="RUNNING", attempt=1)

        def heartbeat(self, run_id: str, worker_id: str) -> bool:
            del run_id, worker_id
            return True

    monkeypatch.setattr(
        "app.workers.analysis_worker.execute_run",
        lambda run, deps: {"status": "COMPLETED"},
    )
    settings = Settings(_env_file=None, heartbeat_interval_seconds=0.02)
    worker = AnalysisWorker(runs=FakeRuns(), settings=settings, worker_id="worker_log")  # type: ignore[arg-type]

    with caplog.at_level(logging.INFO, logger="tally.worker"):
        assert worker.run_once() is True

    claimed = [r for r in caplog.records if "claimed run" in r.getMessage()]
    assert claimed, "the worker must log the claimed run"
    assert getattr(claimed[0], "run_id", None) == "run_9"
    finished = [r for r in caplog.records if "run finished" in r.getMessage()]
    assert finished, "the worker must log the terminal status"
    assert getattr(finished[0], "run_id", None) == "run_9"
    assert getattr(finished[0], "latency_ms", None) >= 0
