"""Unit tests for password hashing and JWT handling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.errors import AuthError
from app.core.security import (
    ADMIN_SCOPES,
    ANALYST_SCOPES,
    create_access_token,
    decode_access_token,
    hash_password,
    scopes_for_role,
    verify_password,
)

SECRET = "unit-test-secret-that-is-long-enough-0123456789"


def test_password_hash_roundtrip() -> None:
    digest = hash_password("tally-demo-2026")
    assert digest.startswith("$argon2")
    assert verify_password("tally-demo-2026", digest)
    assert not verify_password("wrong-password", digest)


def test_malformed_hash_is_rejected() -> None:
    assert not verify_password("x", "not-a-hash")


def test_role_scopes_are_bounded() -> None:
    assert scopes_for_role("analyst") == ANALYST_SCOPES
    assert scopes_for_role("admin") == ADMIN_SCOPES
    assert scopes_for_role("viewer") == ()
    assert "platform:audit" in ADMIN_SCOPES
    assert "platform:audit" not in ANALYST_SCOPES


def test_token_roundtrip_carries_tenant_and_role() -> None:
    token, issued = create_access_token(
        user_id="user_1", tenant_id="acme-retail", role="analyst", secret=SECRET
    )
    claims = decode_access_token(token, secret=SECRET)
    assert claims.user_id == "user_1"
    assert claims.tenant_id == "acme-retail"
    assert claims.role == "analyst"
    assert claims.scopes == ANALYST_SCOPES
    assert claims.jti == issued.jti
    assert claims.token_version == 0


def test_token_roundtrip_carries_the_token_version() -> None:
    token, issued = create_access_token(
        user_id="user_1",
        tenant_id="acme-retail",
        role="analyst",
        secret=SECRET,
        token_version=3,
    )

    claims = decode_access_token(token, secret=SECRET)

    assert issued.token_version == 3
    assert claims.token_version == 3


def test_expired_token_is_rejected() -> None:
    now = datetime(2026, 11, 26, tzinfo=UTC)
    token, _ = create_access_token(
        user_id="user_1",
        tenant_id="acme-retail",
        role="analyst",
        secret=SECRET,
        ttl_minutes=5,
        now=now,
    )
    with pytest.raises(AuthError):
        decode_access_token(token, secret=SECRET, now=now + timedelta(minutes=6))


def test_token_signed_with_another_secret_is_rejected() -> None:
    token, _ = create_access_token(
        user_id="user_1", tenant_id="acme-retail", role="analyst", secret=SECRET
    )
    with pytest.raises(AuthError):
        decode_access_token(token, secret="another-secret-that-is-long-enough-0123")


def test_tampered_token_is_rejected() -> None:
    token, _ = create_access_token(
        user_id="user_1", tenant_id="acme-retail", role="analyst", secret=SECRET
    )
    header, payload, signature = token.split(".")
    tampered = f"{header}.{payload}.{signature[:-2]}xx"
    with pytest.raises(AuthError):
        decode_access_token(tampered, secret=SECRET)


def test_garbage_token_is_rejected() -> None:
    with pytest.raises(AuthError):
        decode_access_token("not-a-jwt", secret=SECRET)


def test_missing_claims_are_rejected() -> None:
    unsigned = jwt.encode({"sub": "user_1"}, SECRET, algorithm="HS256")
    with pytest.raises(AuthError):
        decode_access_token(unsigned, secret=SECRET)


def test_token_ids_are_unique() -> None:
    first, _ = create_access_token(
        user_id="u", tenant_id="acme-retail", role="analyst", secret=SECRET
    )
    second, _ = create_access_token(
        user_id="u", tenant_id="acme-retail", role="analyst", secret=SECRET
    )
    assert first != second
