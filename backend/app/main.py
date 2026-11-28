"""FastAPI application entry point."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import Response
from starlette.types import Scope

from app.api.errors import register_error_handlers
from app.api.routes import analyses, audit, auth, catalog, eval, health, ops
from app.core.http_security import BodySizeLimitMiddleware, SecurityHeadersMiddleware
from app.core.request_context import RequestIdMiddleware
from app.core.tenant_context import TenantContextMiddleware

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
RESERVED_PREFIXES = ("api/", "healthz", "readyz", "docs", "openapi.json", "redoc")


class ImmutableStaticFiles(StaticFiles):
    """Vite emits content-hashed filenames, so assets can be cached forever."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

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
        app.mount(
            "/assets",
            ImmutableStaticFiles(directory=assets_dir),
            name="assets",
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path.startswith(RESERVED_PREFIXES):
            raise HTTPException(status_code=404, detail="Not found")
        index = FRONTEND_DIST / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Frontend not built")
        # The shell must be revalidated so a deploy is picked up immediately.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


def create_app() -> FastAPI:
    app = FastAPI(
        title="Tally",
        version="0.1.0",
        description="收入对账与指标口径治理 Agent",
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(TenantContextMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(BodySizeLimitMiddleware)
    # Added last: outermost, so error/413 responses also get the headers.
    app.add_middleware(SecurityHeadersMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(analyses.router, prefix="/api/v1")
    app.include_router(catalog.router, prefix="/api/v1")
    app.include_router(audit.router, prefix="/api/v1")
    app.include_router(eval.router, prefix="/api/v1")
    app.include_router(ops.router, prefix="/api/v1")
    _mount_frontend(app)
    return app


app = create_app()
