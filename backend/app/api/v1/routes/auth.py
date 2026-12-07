"""Authentication status and current-user profile endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.dependencies import get_current_user, require_permissions
from app.modules.auth.schemas import (
    AuthenticatedUserResponse,
    AuthStatusResponse,
    ProfileUpdateRequest,
)
from app.modules.auth.service import to_authenticated_user_response, update_own_profile

router = APIRouter(prefix="/auth", tags=["Authentication & Profile"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbSessionDep = Annotated[Session, Depends(get_db_session)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]


@router.get(
    "/status",
    response_model=AuthStatusResponse,
    summary="Authentication provider configuration status",
)
def get_auth_status(settings: SettingsDep) -> AuthStatusResponse:
    """Return non-sensitive Supabase Auth readiness status."""
    configured = settings.auth_boundary_configured
    message = (
        "Supabase Auth JWKS verification is configured."
        if configured
        else "Supabase Auth is awaiting SUPABASE_URL / SUPABASE_JWKS_URL configuration."
    )
    return AuthStatusResponse(
        provider="supabase_auth",
        auth_enabled=settings.auth_enabled,
        jwks_configured=configured,
        allowed_algorithms=settings.allowed_algorithm_list,
        enforcement_layer="fastapi_server_side_rbac",
        message=message,
    )


@router.get(
    "/me",
    response_model=AuthenticatedUserResponse,
    summary="Retrieve authenticated user profile, roles, and permissions",
)
def get_me(current_user: CurrentUserDep) -> AuthenticatedUserResponse:
    """Resolve verified user identity, roles, and effective permissions."""
    return to_authenticated_user_response(current_user)


@router.patch(
    "/me",
    response_model=AuthenticatedUserResponse,
    summary="Update permitted profile fields for the authenticated user",
)
def patch_me(
    request: Request,
    payload: ProfileUpdateRequest,
    session: DbSessionDep,
    current_user: Annotated[User, Depends(require_permissions("profile:update"))],
) -> AuthenticatedUserResponse:
    """Update only non-privileged self-profile attributes."""
    client_ip = request.client.host if request.client else None
    updated = update_own_profile(session, current_user, payload, ip_address=client_ip)
    return to_authenticated_user_response(updated)
