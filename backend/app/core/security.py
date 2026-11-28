"""Password hashing and JWT issuing/verification.

The JWT is the only source of `tenant_id` and `role` for the API. Claims are
signed with HS256 and a short TTL; tokens are kept in memory by the frontend.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from pwdlib import PasswordHash

from app.core.errors import AuthError

ALGORITHM = "HS256"
ISSUER = "tally"
AUDIENCE = "tally-api"
ANALYST_SCOPES: tuple[str, ...] = ("analysis:read", "analysis:write")
ADMIN_SCOPES: tuple[str, ...] = (
    "analysis:read",
    "analysis:write",
    "platform:audit",
    "platform:eval",
    "platform:ops",
)

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hash.verify(password, password_hash)
    except Exception:  # noqa: BLE001 - malformed hash must not leak details
        return False


def scopes_for_role(role: str) -> tuple[str, ...]:
    if role == "admin":
        return ADMIN_SCOPES
    if role == "analyst":
        return ANALYST_SCOPES
    return ()


@dataclass(frozen=True, slots=True)
class TokenClaims:
    user_id: str
    tenant_id: str
    role: str
    scopes: tuple[str, ...]
    expires_at: datetime
    jti: str
    token_version: int = 0


def create_access_token(
    *,
    user_id: str,
    tenant_id: str,
    role: str,
    secret: str,
    ttl_minutes: int = 30,
    now: datetime | None = None,
    jti: str | None = None,
    token_version: int = 0,
) -> tuple[str, TokenClaims]:
    issued_at = (now or datetime.now(UTC)).astimezone(UTC)
    expires_at = issued_at + timedelta(minutes=ttl_minutes)
    scopes = scopes_for_role(role)
    token_id = jti or uuid4().hex
    payload: dict[str, Any] = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "role": role,
        "scope": list(scopes),
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": token_id,
        "ver": token_version,
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    token = jwt.encode(payload, secret, algorithm=ALGORITHM)
    return token, TokenClaims(
        user_id=user_id,
        tenant_id=tenant_id,
        role=role,
        scopes=scopes,
        expires_at=expires_at,
        jti=token_id,
        token_version=token_version,
    )


def decode_access_token(
    token: str, *, secret: str, now: datetime | None = None
) -> TokenClaims:
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["sub", "tenant_id", "role", "exp", "iat", "jti"]},
            leeway=0,
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Access token has expired") from exc
    except jwt.PyJWTError as exc:
        raise AuthError("Access token is invalid") from exc

    if now is not None:
        expires_at = datetime.fromtimestamp(payload["exp"], tz=UTC)
        if expires_at <= now.astimezone(UTC):
            raise AuthError("Access token has expired")

    return TokenClaims(
        user_id=str(payload["sub"]),
        tenant_id=str(payload["tenant_id"]),
        role=str(payload["role"]),
        scopes=tuple(payload.get("scope") or ()),
        expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
        jti=str(payload["jti"]),
        token_version=int(payload.get("ver", 0)),
    )
