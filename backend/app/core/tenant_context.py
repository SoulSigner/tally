"""Request-scoped tenant context for PostgreSQL RLS.

The JWT is decoded once, before the route, and the tenant is put into a
ContextVar. The SQLAlchemy `after_begin` hook copies it into the transaction as
`app.tenant_id`; policies compare `tenant_id` to that setting.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.config import get_settings
from app.core.security import decode_access_token
from app.db.session import reset_tenant_id, set_tenant_id


class TenantContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        tenant_id: str | None = None
        authorization = request.headers.get("authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token.strip():
            try:
                claims = decode_access_token(
                    token.strip(),
                    secret=get_settings().jwt_secret.get_secret_value(),
                )
            except Exception:
                # The auth dependency will return the precise 401. No tenant
                # context is set, so an RLS-backed query sees zero rows.
                tenant_id = None
            else:
                tenant_id = claims.tenant_id
        if request.url.path == "/api/v1/auth/login":
            # Login has no tenant yet; the audit row for a failed/rate-limited
            # attempt is written under the reserved "unknown" tenant.
            tenant_id = "unknown"

        token_handle = set_tenant_id(tenant_id)
        try:
            return await call_next(request)
        finally:
            reset_tenant_id(token_handle)
