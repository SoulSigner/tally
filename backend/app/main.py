"""FastAPI application entry point."""

from __future__ import annotations

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.routes import analyses, auth, catalog, health
from app.core.request_context import RequestIdMiddleware


def create_app() -> FastAPI:
    app = FastAPI(
        title="Tally",
        version="0.1.0",
        description="收入对账与指标口径治理 Agent",
    )
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(analyses.router, prefix="/api/v1")
    app.include_router(catalog.router, prefix="/api/v1")
    return app


app = create_app()
