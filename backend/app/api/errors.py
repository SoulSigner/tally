"""Uniform API error envelope."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.errors import AuthError, RateLimited, TallyError
from app.core.request_context import get_request_id


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(TallyError)
    async def handle_tally_error(request: Request, exc: TallyError) -> JSONResponse:  # noqa: ARG001
        headers = {"X-Request-ID": get_request_id()}
        if isinstance(exc, AuthError):
            headers["WWW-Authenticate"] = "Bearer"
        if isinstance(exc, RateLimited):
            headers["Retry-After"] = str(exc.retry_after_seconds)
        return JSONResponse(
            status_code=exc.http_status,
            headers=headers,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.public_message,
                    "request_id": get_request_id(),
                    "details": exc.details,
                }
            },
        )
