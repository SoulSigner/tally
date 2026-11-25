"""Request id propagation and one structured log line per HTTP request."""

from __future__ import annotations

import logging
import re
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

_REQUEST_ID: ContextVar[str] = ContextVar("request_id", default="req_local")
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")

logger = logging.getLogger("tally.api")


def get_request_id() -> str:
    return _REQUEST_ID.get()


def set_request_id(value: str) -> None:
    _REQUEST_ID.set(value)


def new_request_id() -> str:
    return f"req_{uuid4().hex[:24]}"


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _SAFE_REQUEST_ID.match(incoming) else new_request_id()
        token = _REQUEST_ID.set(request_id)
        status_code = 500
        started = perf_counter()
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            logger.log(
                logging.WARNING if status_code >= 500 else logging.INFO,
                "api.request",
                extra={
                    "event": "api.request",
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "latency_ms": int((perf_counter() - started) * 1000),
                },
            )
            _REQUEST_ID.reset(token)
