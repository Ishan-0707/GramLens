"""Phase 2 authentication boundary and status summary."""

from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class AuthBoundaryStatus:
    """Non-sensitive status describing Supabase Auth readiness."""

    provider: str
    phase_status: str
    auth_enabled: bool
    jwks_configured: bool
    enforcement_layer: str


def get_auth_boundary_status(settings: Settings) -> AuthBoundaryStatus:
    """Return read-only authentication boundary readiness metadata."""
    return AuthBoundaryStatus(
        provider="supabase_auth",
        phase_status="active" if settings.auth_boundary_configured else "awaiting_supabase_config",
        auth_enabled=settings.auth_enabled,
        jwks_configured=settings.auth_boundary_configured,
        enforcement_layer="fastapi_server_side_rbac",
    )
