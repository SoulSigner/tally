"""FastAPI application entry point."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.errors import register_error_handlers
from app.api.routes import analyses, audit, auth, catalog, eval, health
from app.core.request_context import RequestIdMiddleware

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
RESERVED_PREFIXES = ("api/", "healthz", "readyz", "docs", "openapi.json", "redoc")

# Windows maps .js to text/plain in the registry, which makes browsers reject
# ES module scripts served by Starlette's StaticFiles. Pin the asset MIME types.
for _suffix, _mime in (
    (".js", "text/javascript"),
    (".mjs", "text/javascript"),
    (".css", "text/css"),
    (".json", "application/json"),
    (".svg", "image/svg+xml"),
    (".png", "image/png"),
    (".webp", "image/webp"),
    (".woff2", "font/woff2"),
):
    mimetypes.add_type(_mime, _suffix)


def _mount_frontend(app: FastAPI) -> None:
    if not FRONTEND_DIST.is_dir():
        return
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith(RESERVED_PREFIXES):
            raise HTTPException(status_code=404, detail="Not found")
        index = FRONTEND_DIST / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Frontend not built")
        return FileResponse(index)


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
    app.include_router(audit.router, prefix="/api/v1")
    app.include_router(eval.router, prefix="/api/v1")
    _mount_frontend(app)
    return app


app = create_app()
