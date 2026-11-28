"""Authentication service: preset users, Argon2 verification, JWT issuing.

Login failures are intentionally indistinguishable (same error, always verify a
hash) so the API does not leak which emails exist.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.errors import AuthError, EmailAlreadyRegistered
from app.core.security import (
    TokenClaims,
    create_access_token,
    hash_password,
    scopes_for_role,
    verify_password,
)
from app.db.session import get_admin_session_factory
from app.services.audit import record_audit

_DUMMY_HASH = hash_password("tally-dummy-password-for-timing")
REGISTRATION_TENANT_ID = "acme-retail"
REGISTRATION_ROLE = "analyst"

# Role/active/token_version revalidation is cached briefly so /me and every
# authenticated request do not add a DB round-trip. Logout invalidates the
# local entry immediately; other processes converge within the TTL.
_USER_CACHE_TTL_SECONDS = 60.0

_LOGIN_SQL = text(
    """
    SELECT id::text AS id, tenant_id, email, password_hash, role, active, token_version
    FROM platform.users
    WHERE lower(email) = :email
    """
)

_USER_SQL = text(
    """
    SELECT id::text AS id, tenant_id, email, role, active, token_version
    FROM platform.users
    WHERE id = CAST(:user_id AS uuid)
    """
)


@dataclass(frozen=True, slots=True)
class AuthUser:
    id: str
    tenant_id: str
    email: str
    role: str
    active: bool = True
    token_version: int = 0

    @property
    def scopes(self) -> tuple[str, ...]:
        return scopes_for_role(self.role)


_USER_CACHE: dict[str, tuple[float, AuthUser | None]] = {}


@dataclass(frozen=True, slots=True)
class LoginResult:
    access_token: str
    expires_in: int
    user: AuthUser


class AuthService:
    def __init__(
        self,
        session_factory: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._session_factory = session_factory or get_admin_session_factory()
        self._settings = settings or get_settings()

    def login(self, email: str, password: str, role: str | None = None) -> LoginResult:
        normalized = email.strip().lower()
        with self._session_factory() as session:
            row = session.execute(_LOGIN_SQL, {"email": normalized}).mappings().one_or_none()
            digest = row["password_hash"] if row is not None else _DUMMY_HASH
            password_ok = verify_password(password, digest)
            role_mismatch = (
                row is not None and role is not None and str(row["role"]) != role
            )
            if row is None or not row["active"] or not password_ok or role_mismatch:
                record_audit(
                    session,
                    tenant_id=str(row["tenant_id"]) if row is not None else "unknown",
                    actor_id=str(row["id"]) if row is not None else None,
                    action="auth.login_failed",
                    resource="auth",
                    decision="DENY",
                    detail={
                        "reason": (
                            "unknown_user"
                            if row is None
                            else "inactive"
                            if not row["active"]
                            else "role_mismatch"
                            if role_mismatch
                            else "bad_credentials"
                        )
                    },
                )
                session.commit()
                raise AuthError("邮箱、密码或角色不正确")
            user = AuthUser(
                id=str(row["id"]),
                tenant_id=str(row["tenant_id"]),
                email=str(row["email"]),
                role=str(row["role"]),
                active=bool(row["active"]),
                token_version=int(row["token_version"]),
            )
            record_audit(
                session,
                tenant_id=user.tenant_id,
                actor_id=user.id,
                action="auth.login",
                resource="auth",
                decision="ALLOW",
            )
            session.commit()
        token, _claims = create_access_token(
            user_id=user.id,
            tenant_id=user.tenant_id,
            role=user.role,
            secret=self._settings.jwt_secret.get_secret_value(),
            ttl_minutes=self._settings.jwt_ttl_minutes,
            token_version=user.token_version,
        )
        return LoginResult(
            access_token=token,
            expires_in=self._settings.jwt_ttl_minutes * 60,
            user=user,
        )

    def register(self, email: str, password: str) -> LoginResult:
        normalized = email.strip().lower()
        password_hash = hash_password(password)
        try:
            with self._session_factory() as session:
                row = session.execute(
                    text(
                        "INSERT INTO platform.users"
                        " (tenant_id, email, password_hash, role, active)"
                        " VALUES (:tenant_id, :email, :password_hash, :role, true)"
                        " RETURNING id::text AS id, tenant_id, email, role, active, token_version"
                    ),
                    {
                        "tenant_id": REGISTRATION_TENANT_ID,
                        "email": normalized,
                        "password_hash": password_hash,
                        "role": REGISTRATION_ROLE,
                    },
                ).mappings().one()
                record_audit(
                    session,
                    tenant_id=str(row["tenant_id"]),
                    actor_id=str(row["id"]),
                    action="auth.register",
                    resource="auth",
                    decision="ALLOW",
                    detail={
                        "role": REGISTRATION_ROLE,
                        "tenant_id": REGISTRATION_TENANT_ID,
                    },
                )
                session.commit()
        except IntegrityError as exc:
            raise EmailAlreadyRegistered() from exc

        user = AuthUser(
            id=str(row["id"]),
            tenant_id=str(row["tenant_id"]),
            email=str(row["email"]),
            role=str(row["role"]),
            active=bool(row["active"]),
            token_version=int(row["token_version"]),
        )
        token, _claims = create_access_token(
            user_id=user.id,
            tenant_id=user.tenant_id,
            role=user.role,
            secret=self._settings.jwt_secret.get_secret_value(),
            ttl_minutes=self._settings.jwt_ttl_minutes,
            token_version=user.token_version,
        )
        return LoginResult(
            access_token=token,
            expires_in=self._settings.jwt_ttl_minutes * 60,
            user=user,
        )

    def get_user(self, user_id: str) -> AuthUser | None:
        with self._session_factory() as session:
            row = session.execute(_USER_SQL, {"user_id": user_id}).mappings().one_or_none()
        if row is None:
            return None
        return AuthUser(
            id=str(row["id"]),
            tenant_id=str(row["tenant_id"]),
            email=str(row["email"]),
            role=str(row["role"]),
            active=bool(row["active"]),
            token_version=int(row["token_version"]),
        )

    def get_user_cached(self, user_id: str) -> AuthUser | None:
        now = time.monotonic()
        cached = _USER_CACHE.get(user_id)
        if cached is not None and now - cached[0] < _USER_CACHE_TTL_SECONDS:
            return cached[1]
        user = self.get_user(user_id)
        _USER_CACHE[user_id] = (now, user)
        return user

    @staticmethod
    def invalidate_user(user_id: str) -> None:
        _USER_CACHE.pop(user_id, None)

    @staticmethod
    def clear_user_cache() -> None:
        _USER_CACHE.clear()

    def validate_claims(self, claims: TokenClaims) -> AuthUser:
        """Recheck active/role/tenant/token_version after JWT verification."""
        user = self.get_user_cached(claims.user_id)
        if user is None or not user.active:
            raise AuthError("User is no longer active")
        if (
            user.tenant_id != claims.tenant_id
            or user.role != claims.role
            or user.token_version != claims.token_version
        ):
            raise AuthError("Access token is no longer valid")
        return user

    def record_logout(self, user: AuthUser) -> None:
        with self._session_factory() as session:
            session.execute(
                text(
                    "UPDATE platform.users"
                    " SET token_version = token_version + 1"
                    " WHERE id = CAST(:user_id AS uuid)"
                ),
                {"user_id": user.id},
            )
            record_audit(
                session,
                tenant_id=user.tenant_id,
                actor_id=user.id,
                action="logout",
                resource="auth",
                decision="ALLOW",
            )
            session.commit()
        self.invalidate_user(user.id)

    @staticmethod
    def session_user(session: Session, user_id: str) -> AuthUser | None:
        row = session.execute(_USER_SQL, {"user_id": user_id}).mappings().one_or_none()
        if row is None:
            return None
        return AuthUser(
            id=str(row["id"]),
            tenant_id=str(row["tenant_id"]),
            email=str(row["email"]),
            role=str(row["role"]),
            active=bool(row["active"]),
            token_version=int(row["token_version"]),
        )
