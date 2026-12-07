"""Configuration validation tests."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app


def _production_settings(**overrides: object) -> Settings:
    config: dict[str, object] = {
        "app_env": "production",
        "database_url": (
            "postgresql+psycopg://gramlens:example-password@db.example.org:5432/"
            "gramlens?sslmode=verify-full"
        ),
        "cors_origins": "https://app.example.org",
        "supabase_url": "https://gramlens.example.supabase.co",
    }
    config.update(overrides)
    return Settings(**config)


def test_settings_rejects_non_postgres_url() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite:///./invalid.db")


def test_settings_parses_cors_origins() -> None:
    cfg = Settings(cors_origins="http://localhost:5173, https://app.example.org ")
    assert cfg.cors_origin_list == ["http://localhost:5173", "https://app.example.org"]


def test_supabase_jwks_and_issuer_derivation() -> None:
    unconfigured = Settings(supabase_url="", supabase_jwks_url="", supabase_jwt_issuer="")
    assert unconfigured.auth_enabled is True
    assert unconfigured.auth_boundary_configured is False

    configured = Settings(supabase_url="https://demo.supabase.co/")
    assert configured.auth_boundary_configured is True
    assert (
        configured.effective_jwks_url
        == "https://demo.supabase.co/auth/v1/.well-known/jwks.json"
    )
    assert configured.effective_jwt_issuer == "https://demo.supabase.co/auth/v1"
    assert configured.allowed_algorithm_list == ["ES256", "RS256"]


def test_production_settings_reject_development_security_and_local_database_defaults() -> None:
    with pytest.raises(ValidationError, match="Platform Owner MFA"):
        _production_settings(platform_owner_require_mfa=False)

    with pytest.raises(ValidationError, match="Development-local authentication"):
        _production_settings(dev_local_auth_enabled=True)

    with pytest.raises(ValidationError, match="Supabase JWT authentication"):
        _production_settings(auth_enabled=False)

    with pytest.raises(ValidationError, match="non-local PostgreSQL"):
        _production_settings(
            database_url=(
                "postgresql+psycopg://gramlens:example-password@localhost:5433/"
                "gramlens?sslmode=verify-full"
            )
        )

    with pytest.raises(ValidationError, match="explicitly require TLS"):
        _production_settings(
            database_url="postgresql+psycopg://gramlens:example-password@db.example.org/gramlens"
        )


def test_production_settings_reject_insecure_supabase_cors_and_jwt_configuration() -> None:
    with pytest.raises(ValidationError, match="Supabase authentication endpoints"):
        _production_settings(supabase_url="http://gramlens.example.supabase.co")

    with pytest.raises(ValidationError, match="explicit HTTPS origins"):
        _production_settings(cors_origins="*")

    with pytest.raises(ValidationError, match="explicit HTTPS origins"):
        _production_settings(cors_origins="http://app.example.org")

    with pytest.raises(ValidationError, match="ES256 or RS256"):
        _production_settings(supabase_allowed_algorithms="HS256")


def test_production_app_disables_api_docs_and_emits_security_headers() -> None:
    app = create_app(settings_override=_production_settings())
    with TestClient(app) as client:
        response = client.get("/docs", headers={"Origin": "https://app.example.org"})
        assert response.status_code == 404
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert response.headers["strict-transport-security"] == "max-age=31536000"
        assert response.headers.get("access-control-allow-credentials") is None
