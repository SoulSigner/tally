"""Unit tests for application settings.

Configuration is a security boundary: the reader URL must never point at the
admin role, and secrets must not leak through repr/logging.
"""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from app.config import DEFAULT_DEV_JWT_SECRET, Settings


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_defaults_match_local_development_profile() -> None:
    settings = make_settings()
    assert settings.app_env == "development"
    assert settings.jwt_ttl_minutes == 30
    assert settings.query_timeout_ms == 5000
    assert settings.max_queries_per_run == 10
    assert settings.max_rows == 1000


def test_reader_database_url_must_not_use_admin_role() -> None:
    with pytest.raises(ValidationError, match="tally_admin"):
        make_settings(
            reader_database_url="postgresql+psycopg://tally_admin:dev_admin_password@localhost/tally"
        )


def test_reader_database_url_accepts_reader_role() -> None:
    settings = make_settings(
        reader_database_url="postgresql+psycopg://tally_reader:dev_reader_password@localhost/tally"
    )
    assert settings.reader_database_url.startswith("postgresql+psycopg://tally_reader")


def test_secrets_are_masked_in_repr() -> None:
    settings = make_settings(jwt_secret="super-secret-value")
    assert isinstance(settings.jwt_secret, SecretStr)
    assert "super-secret-value" not in repr(settings)
    assert "super-secret-value" not in str(settings.jwt_secret)


def test_non_local_env_rejects_the_default_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        make_settings(app_env="production", jwt_secret=DEFAULT_DEV_JWT_SECRET)


def test_non_local_env_rejects_a_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        make_settings(app_env="production", jwt_secret="short")


def test_non_local_env_accepts_a_long_custom_secret() -> None:
    settings = make_settings(app_env="production", jwt_secret="x" * 32)
    assert settings.app_env == "production"


def test_local_envs_keep_the_development_secret() -> None:
    for app_env in ("development", "local", "test"):
        settings = make_settings(
            app_env=app_env, jwt_secret=DEFAULT_DEV_JWT_SECRET
        )
        assert settings.jwt_secret.get_secret_value() == DEFAULT_DEV_JWT_SECRET


def test_an_empty_jwt_secret_is_rejected_even_locally() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        make_settings(jwt_secret="")


def test_env_variables_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_TTL_MINUTES", "5")
    monkeypatch.setenv("MAX_ROWS", "50")
    settings = make_settings()
    assert settings.jwt_ttl_minutes == 5
    assert settings.max_rows == 50


def test_heartbeat_interval_defaults_to_fifteen_seconds() -> None:
    assert make_settings().heartbeat_interval_seconds == 15.0


def test_heartbeat_interval_must_be_shorter_than_the_stale_timeout() -> None:
    with pytest.raises(ValidationError, match="heartbeat_interval_seconds"):
        make_settings(heartbeat_interval_seconds=60, stale_heartbeat_seconds=60)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("jwt_ttl_minutes", 0),
        ("query_timeout_ms", 0),
        ("max_queries_per_run", 0),
        ("max_rows", 0),
        ("max_rows", 10001),
    ],
)
def test_out_of_range_settings_are_rejected(field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{field: value})
