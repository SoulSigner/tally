"""Structured JSON logging shared by the API and the worker.

Every line is one JSON object with the trace fields
(`request_id/run_id/tenant_id/actor_id/stage/latency_ms/error_code`) and nothing
else from arbitrary `extra` keys: SQL text and raw result sets must never reach
the log. Free-text messages are redacted (Bearer tokens, API keys, JWTs, PII)
before they are serialised, and exceptions are reduced to type + redacted
message without a traceback.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import IO, Any

from app.core.request_context import get_request_id
from app.domain.pii import mask_pii

TRACE_FIELDS: tuple[str, ...] = (
    "event",
    "method",
    "path",
    "status_code",
    "request_id",
    "run_id",
    "tenant_id",
    "actor_id",
    "stage",
    "latency_ms",
    "error_code",
    "worker_id",
    "attempt",
)

BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
API_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(password|passwd|token|secret|api[_-]?key|authorization)\b\s*[:=]\s*[^\s,;]+"
)
MAX_MESSAGE_CHARS = 1000


def redact_text(text: str) -> str:
    """Mask credentials and PII so a log line can never leak them."""
    redacted = BEARER_RE.sub(r"\1***", text)
    redacted = API_KEY_RE.sub("sk-***", redacted)
    redacted = JWT_RE.sub("jwt.***", redacted)
    redacted = SECRET_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}=***", redacted)
    return mask_pii(redacted)


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:  # noqa: A003
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage())[:MAX_MESSAGE_CHARS],
        }
        request_id = getattr(record, "request_id", None) or get_request_id()
        payload["request_id"] = request_id
        for field in TRACE_FIELDS:
            if field == "request_id":
                continue
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = _redact_value(value)
        if record.exc_info:
            exc_type, exc_value = record.exc_info[0], record.exc_info[1]
            payload["error"] = {
                "type": exc_type.__name__ if exc_type is not None else "Exception",
                "message": redact_text(str(exc_value))[:MAX_MESSAGE_CHARS],
            }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_logging(level: str = "INFO", stream: IO[str] | None = None) -> None:
    """Install the JSON formatter on the root and uvicorn loggers."""
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(JsonFormatter())
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(numeric_level)

    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(numeric_level)
