"""Reusable FastAPI authentication and RBAC authorization dependencies."""

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.jwks import SupabaseJWKSCache
from app.modules.auth.jwt_verifier import VerifiedTokenClaims, verify_supabase_jwt
from app.modules.auth.service import (
    extract_user_roles_and_permissions,
    provision_or_get_user,
    record_audit_log,
)

_bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=4)
def _cached_jwks_client(
    jwks_url: str,
    ttl_seconds: int,
    cooldown_seconds: int,
) -> SupabaseJWKSCache:
    return SupabaseJWKSCache(
        jwks_url=jwks_url,
        ttl_seconds=ttl_seconds,
        refresh_cooldown_seconds=cooldown_seconds,
    )


def get_jwks_cache(settings: Annotated[Settings, Depends(get_settings)]) -> SupabaseJWKSCache:
    """Resolve cached JWKS fetcher for current settings."""
    return _cached_jwks_client(
        settings.effective_jwks_url,
        settings.jwks_cache_ttl_seconds,
        settings.jwks_refresh_cooldown_seconds,
    )


def get_bearer_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> str:
    """Require a valid Bearer Authorization header."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="Authentication credentials were not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return credentials.credentials


def get_optional_bearer_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> str | None:
    """Extract Bearer token when present without failing on anonymous requests."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        return None
    return credentials.credentials


def get_verified_claims(
    token: Annotated[str, Depends(get_bearer_token)],
    settings: Annotated[Settings, Depends(get_settings)],
    jwks_cache: Annotated[SupabaseJWKSCache, Depends(get_jwks_cache)],
) -> VerifiedTokenClaims:
    """Verify Supabase JWT and return trusted identity claims."""
    return verify_supabase_jwt(token, settings, jwks_cache)


def _is_local_dev_oidc_session(settings: Settings, claims: VerifiedTokenClaims) -> bool:
    """Allow password-only Platform Owner access exclusively on local dev OIDC."""
    if settings.app_env != "development" or not settings.dev_local_auth_enabled:
        return False
    expected_issuer = (settings.effective_jwt_issuer or "").rstrip("/")
    expected_jwks = (settings.effective_jwks_url or "").rstrip("/")
    return (
        expected_issuer.endswith("/dev-oidc/auth/v1")
        and expected_jwks.endswith("/dev-oidc/auth/v1/.well-known/jwks.json")
        and claims.issuer.rstrip("/") == expected_issuer
    )


def get_current_user(
    request: Request,
    claims: Annotated[VerifiedTokenClaims, Depends(get_verified_claims)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Resolve and enforce an active GramLens application user."""
    client_ip = request.client.host if request.client else None
    user = provision_or_get_user(session, claims, ip_address=client_ip)
    roles, _, _ = extract_user_roles_and_permissions(user)
    role_names = {role.name for role in roles}
    if "super_admin" in role_names and settings.platform_owner_require_mfa:
        if claims.authentication_level != "aal2" and not _is_local_dev_oidc_session(
            settings, claims
        ):
            record_audit_log(
                session,
                actor_user_id=user.id,
                action="auth.platform_owner_mfa_required",
                resource_type="user",
                resource_id=str(user.id),
                details={"required_authentication_level": "aal2"},
                ip_address=client_ip,
            )
            session.commit()
            raise AppError(
                code="PLATFORM_OWNER_MFA_REQUIRED",
                message="Platform Owner access requires a Supabase MFA-authenticated session.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
    if user.account_status != "active":
        record_audit_log(
            session,
            actor_user_id=user.id,
            action="auth.blocked_inactive_account",
            resource_type="user",
            resource_id=str(user.id),
            details={"account_status": user.account_status},
            ip_address=client_ip,
        )
        session.commit()
        raise AppError(
            code="ACCOUNT_INACTIVE",
            message=f"User account is '{user.account_status}' and cannot access the platform.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return user


def get_optional_current_user(
    request: Request,
    token: Annotated[str | None, Depends(get_optional_bearer_token)],
    settings: Annotated[Settings, Depends(get_settings)],
    jwks_cache: Annotated[SupabaseJWKSCache, Depends(get_jwks_cache)],
    session: Annotated[Session, Depends(get_db_session)],
) -> User | None:
    """Resolve active user if a bearer token is supplied; fail closed if token is invalid."""
    if token is None:
        return None
    claims = verify_supabase_jwt(token, settings, jwks_cache)
    return get_current_user(request=request, claims=claims, session=session, settings=settings)


def require_authenticated_user(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Explicit alias requiring an active authenticated user."""
    return user


def require_roles(*required_roles: str) -> Callable[..., User]:
    """Dependency enforcing that the user holds at least one of the listed roles."""

    def _dependency(
        request: Request,
        user: Annotated[User, Depends(get_current_user)],
        session: Annotated[Session, Depends(get_db_session)],
    ) -> User:
        roles, _, _ = extract_user_roles_and_permissions(user)
        user_role_names = {role.name for role in roles}
        if not user_role_names.intersection(required_roles):
            record_audit_log(
                session,
                actor_user_id=user.id,
                action="auth.role_denied",
                resource_type="endpoint",
                resource_id=request.url.path,
                details={"required_roles": list(required_roles)},
                ip_address=request.client.host if request.client else None,
            )
            session.commit()
            raise AppError(
                code="INSUFFICIENT_ROLE",
                message="You do not have the required role for this operation.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return user

    return _dependency


def require_permissions(
    *required_permissions: str,
    allow_public_demo_post: bool = False,
) -> Callable[..., User]:
    """Dependency enforcing that the user holds ALL specified permissions."""

    def _dependency(
        request: Request,
        user: Annotated[User, Depends(get_current_user)],
        session: Annotated[Session, Depends(get_db_session)],
    ) -> User:
        roles, _, _ = extract_user_roles_and_permissions(user)
        role_names = {role.name for role in roles}
        if "public_demo" in role_names:
            if len(role_names) != 1:
                record_audit_log(
                    session,
                    actor_user_id=user.id,
                    action="auth.demo_role_conflict_denied",
                    resource_type="endpoint",
                    resource_id=request.url.path,
                    details={"assigned_roles": sorted(role_names)},
                    ip_address=request.client.host if request.client else None,
                )
                session.commit()
                raise AppError(
                    code="DEMO_ROLE_CONFLICT",
                    message="Public demo access must use a dedicated read-only identity.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            if request.method not in {"GET", "HEAD", "OPTIONS"} and not (
                allow_public_demo_post and request.method == "POST"
            ):
                record_audit_log(
                    session,
                    actor_user_id=user.id,
                    action="auth.demo_mutation_denied",
                    resource_type="endpoint",
                    resource_id=request.url.path,
                    details={
                        "method": request.method,
                        "required_permissions": list(required_permissions),
                    },
                    ip_address=request.client.host if request.client else None,
                )
                session.commit()
                raise AppError(
                    code="DEMO_READ_ONLY",
                    message="This public demonstration account cannot modify GramLens data.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
        _, permissions, _ = extract_user_roles_and_permissions(user)
        perm_set = set(permissions)
        if "super_admin" in role_names:
            return user
        missing = [perm for perm in required_permissions if perm not in perm_set]
        if missing:
            record_audit_log(
                session,
                actor_user_id=user.id,
                action="auth.permission_denied",
                resource_type="endpoint",
                resource_id=request.url.path,
                details={"missing_permissions": missing},
                ip_address=request.client.host if request.client else None,
            )
            session.commit()
            raise AppError(
                code="INSUFFICIENT_PERMISSIONS",
                message="You do not have sufficient permissions for this operation.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return user

    return _dependency
