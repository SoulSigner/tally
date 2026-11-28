"""FastAPI dependencies: bearer authentication, role checks, services."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.errors import AuthError, ForbiddenError
from app.core.security import decode_access_token, scopes_for_role
from app.db.session import get_session_factory
from app.services.auth import AuthService
from app.services.runs import RunService


@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: str
    tenant_id: str
    role: str
    scopes: tuple[str, ...]


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_auth_service(settings: Annotated[Settings, Depends(get_settings)]) -> AuthService:
    return AuthService(settings=settings)


def get_run_service(settings: Annotated[Settings, Depends(get_settings)]) -> RunService:
    # Explicit app-role factory: RunService defaults to the worker role for
    # CLI/worker callers.
    return RunService(session_factory=get_session_factory(), settings=settings)


def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    auth: Annotated[AuthService, Depends(get_auth_service)],
    authorization: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    if not authorization:
        raise AuthError("Missing bearer token")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError("Authorization header must be 'Bearer <token>'")
    claims = decode_access_token(token.strip(), secret=settings.jwt_secret.get_secret_value())
    expected_scopes = scopes_for_role(claims.role)
    if claims.scopes != expected_scopes:
        # Role claims must not be able to smuggle extra scopes.
        raise AuthError("Access token scopes are inconsistent with its role")
    user = auth.validate_claims(claims)
    return CurrentUser(
        id=user.id,
        tenant_id=user.tenant_id,
        role=user.role,
        scopes=scopes_for_role(user.role),
    )


def require_role(*roles: str) -> Callable[[CurrentUser], CurrentUser]:
    allowed = set(roles)

    def dependency(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if user.role not in allowed:
            raise ForbiddenError(f"role {user.role!r} is not allowed")
        return user

    return dependency


def require_scope(scope: str) -> Callable[[CurrentUser], CurrentUser]:
    def dependency(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if scope not in user.scopes:
            raise ForbiddenError(f"scope {scope!r} is required")
        return user

    return dependency
