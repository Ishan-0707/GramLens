"""Centralized environment-driven configuration for GramLens."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    """Application settings loaded from environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    app_name: str = Field(default="GramLens API")
    app_env: Literal["development", "staging", "production", "test"] = Field(default="development")
    app_version: str = Field(default="0.10.0")
    api_v1_prefix: str = Field(default="/api/v1")
    log_level: str = Field(default="INFO")
    api_rate_limit_requests: int = Field(default=120, ge=1, le=100_000)
    api_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    trusted_proxy_ips: str = Field(default="")

    database_url: str = Field()
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=50)
    db_echo: bool = Field(default=False)

    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Phase 2 Supabase Auth configuration
    supabase_url: str = Field(default="")
    supabase_jwks_url: str = Field(default="")
    supabase_jwt_issuer: str = Field(default="")
    supabase_jwt_audience: str = Field(default="authenticated")
    supabase_allowed_algorithms: str = Field(default="ES256,RS256")
    jwks_cache_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    jwks_refresh_cooldown_seconds: int = Field(default=10, ge=1, le=120)
    auth_enabled: bool = Field(default=True)
    dev_local_auth_enabled: bool = Field(default=False)
    platform_owner_require_mfa: bool = Field(default=True)

    # Phase 3 Geographic Configuration
    geo_max_upload_mb: int = Field(default=50, ge=1, le=250)
    geo_simplify_tolerance_deg: float = Field(default=0.001, gt=0.0, le=0.1)
    geo_max_features_per_query: int = Field(default=500, ge=10, le=2000)

    # Phase 6 Accessibility Configuration
    accessibility_default_snap_tolerance_m: float = Field(default=25.0, ge=1.0, le=500.0)
    accessibility_max_snap_distance_m: float = Field(default=2000.0, ge=100.0, le=50000.0)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Ensure a PostgreSQL driver URL is configured."""
        if not value.startswith(
            ("postgresql://", "postgresql+psycopg://")
        ):
            raise ValueError("DATABASE_URL must use the synchronous PostgreSQL psycopg driver.")
        return value

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        """Reject development-only or insecure settings outside development."""
        if self.app_env != "development" and self.dev_local_auth_enabled:
            raise ValueError(
                "Development-local authentication must be disabled outside development."
            )
        if self.app_env not in {"staging", "production"}:
            return self

        if not self.auth_enabled or not self.auth_boundary_configured:
            raise ValueError("Production requires configured Supabase JWT authentication.")
        if not self.platform_owner_require_mfa:
            raise ValueError("Platform Owner MFA enforcement must be enabled in production.")
        if self.db_echo or self.log_level.strip().upper() == "DEBUG":
            raise ValueError("SQL echo and DEBUG logging are not permitted in production.")

        if not self.allowed_algorithm_list or any(
            algorithm not in {"ES256", "RS256"} for algorithm in self.allowed_algorithm_list
        ):
            raise ValueError("Production JWT algorithms must use the ES256 or RS256 allowlist.")

        for endpoint in (self.supabase_url, self.effective_jwks_url, self.effective_jwt_issuer):
            parsed = urlsplit(endpoint)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.hostname.casefold() in {"localhost", "127.0.0.1", "::1"}
                or parsed.hostname.casefold().endswith((".localhost", ".local"))
            ):
                raise ValueError("Production Supabase authentication endpoints must use HTTPS.")

        origins = self.cors_origin_list
        if not origins:
            raise ValueError("Production requires at least one explicit HTTPS CORS origin.")
        for origin in origins:
            parsed = urlsplit(origin)
            hostname = (parsed.hostname or "").casefold()
            if (
                parsed.scheme != "https"
                or not hostname
                or hostname in {"localhost", "127.0.0.1", "::1"}
                or hostname.endswith((".localhost", ".local"))
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
                or origin == "*"
            ):
                raise ValueError("Production CORS origins must be explicit HTTPS origins.")

        database_url = make_url(self.database_url)
        hostname = (database_url.host or "").casefold()
        if (
            not hostname
            or hostname in {"localhost", "127.0.0.1", "::1"}
            or hostname.endswith((".localhost", ".local"))
        ):
            raise ValueError("Production DATABASE_URL must target a non-local PostgreSQL server.")
        if database_url.query.get("sslmode", "").casefold() not in {
            "require",
            "verify-ca",
            "verify-full",
        }:
            raise ValueError("Production DATABASE_URL must explicitly require TLS.")

        return self

    @property
    def cors_origin_list(self) -> list[str]:
        """Return normalized CORS origin list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def trusted_proxy_ip_set(self) -> set[str]:
        """Return explicit reverse-proxy IPs allowed to supply X-Forwarded-For."""
        return {ip.strip() for ip in self.trusted_proxy_ips.split(",") if ip.strip()}

    @property
    def effective_jwks_url(self) -> str:
        """Return explicit JWKS URL or derive it from SUPABASE_URL."""
        if self.supabase_jwks_url.strip():
            return self.supabase_jwks_url.strip()
        if self.supabase_url.strip():
            return f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        return ""

    @property
    def effective_jwt_issuer(self) -> str:
        """Return explicit JWT issuer or derive it from SUPABASE_URL."""
        if self.supabase_jwt_issuer.strip():
            return self.supabase_jwt_issuer.strip()
        if self.supabase_url.strip():
            return f"{self.supabase_url.rstrip('/')}/auth/v1"
        return ""

    @property
    def allowed_algorithm_list(self) -> list[str]:
        """Return normalized asymmetric JWT algorithm allowlist."""
        return [
            alg.strip().upper()
            for alg in self.supabase_allowed_algorithms.split(",")
            if alg.strip() and alg.strip().upper() != "NONE"
        ]

    @property
    def auth_boundary_configured(self) -> bool:
        """Report whether Supabase Auth verification endpoints are configured."""
        return bool(self.effective_jwks_url and self.effective_jwt_issuer)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
