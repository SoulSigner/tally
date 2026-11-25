"""Authentication endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, get_auth_service, get_current_user
from app.api.schemas import (
    LoginRequest,
    LoginResponse,
    LogoutResponse,
    TenantPayload,
    UserPayload,
)
from app.core.errors import AuthError
from app.services.auth import AuthService

router = APIRouter(tags=["auth"])


def _user_payload(user_id: str, email: str, role: str, tenant_id: str, scopes: tuple[str, ...]) -> UserPayload:
    return UserPayload(
        id=user_id,
        email=email,
        role=role,
        tenant_id=tenant_id,
        scopes=list(scopes),
    )


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, service: Annotated[AuthService, Depends(get_auth_service)]) -> LoginResponse:
    result = service.login(payload.email, payload.password)
    return LoginResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=_user_payload(
            result.user.id,
            result.user.email,
            result.user.role,
            result.user.tenant_id,
            result.user.scopes,
        ),
        tenant=TenantPayload(id=result.user.tenant_id),
    )


@router.post("/auth/logout", response_model=LogoutResponse)
def logout(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> LogoutResponse:
    stored = service.get_user(user.id)
    if stored is None:
        raise AuthError("User no longer exists")
    service.record_logout(stored)
    return LogoutResponse()


@router.get("/me", response_model=UserPayload)
def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> UserPayload:
    return _user_payload(user.id, "", user.role, user.tenant_id, user.scopes)
