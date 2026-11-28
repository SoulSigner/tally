"""Authentication service: preset users, Argon2 verification, JWT issuing.

Login failures are intentionally indistinguishable (same error, always verify a
hash) so the API does not leak which emails exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.errors import AuthError
from app.core.security import create_access_token, hash_password, scopes_for_role, verify_password
from app.db.session import get_admin_session_factory
from app.services.audit import record_audit

_DUMMY_HASH = hash_password("tally-dummy-password-for-timing")

_LOGIN_SQL = text(
    """
    SELECT id::text AS id, tenant_id, email, password_hash, role, active
    FROM platform.users
    WHERE lower(email) = :email
    """
)

_USER_SQL = text(
    """
    SELECT id::text AS id, tenant_id, email, role
    FROM platform.users
    WHERE id = CAST(:user_id AS uuid) AND active
    """
)


@dataclass(frozen=True, slots=True)
class AuthUser:
    id: str
    tenant_id: str
    email: str
    role: str

    @property
    def scopes(self) -> tuple[str, ...]:
        return scopes_for_role(self.role)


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

    def login(self, email: str, password: str) -> LoginResult:
        normalized = email.strip().lower()
        with self._session_factory() as session:
            row = session.execute(_LOGIN_SQL, {"email": normalized}).mappings().one_or_none()
            digest = row["password_hash"] if row is not None else _DUMMY_HASH
            password_ok = verify_password(password, digest)
            if row is None or not row["active"] or not password_ok:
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
                            else "bad_credentials"
                        )
                    },
                )
                session.commit()
                raise AuthError("邮箱或密码不正确")
            user = AuthUser(
                id=str(row["id"]),
                tenant_id=str(row["tenant_id"]),
                email=str(row["email"]),
                role=str(row["role"]),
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
        )

    def record_logout(self, user: AuthUser) -> None:
        with self._session_factory() as session:
            record_audit(
                session,
                tenant_id=user.tenant_id,
                actor_id=user.id,
                action="logout",
                resource="auth",
                decision="ALLOW",
            )
            session.commit()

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
        )
