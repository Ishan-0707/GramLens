"""Independent Supabase JWT verification for FastAPI."""

from dataclasses import dataclass
from typing import Any

import jwt
from fastapi import status

from app.core.config import Settings
from app.core.exceptions import AppError
from app.modules.auth.jwks import SupabaseJWKSCache


@dataclass(frozen=True)
class VerifiedTokenClaims:
    """Verified identity claims extracted from a validated Supabase JWT."""

    sub: str
    email: str
    full_name: str
    issuer: str
    audience: str | list[str]
    expires_at: int
    authentication_level: str | None = None


def verify_supabase_jwt(
    token: str,
    settings: Settings,
    jwks_cache: SupabaseJWKSCache,
) -> VerifiedTokenClaims:
    """Cryptographically verify a Supabase bearer JWT using JWKS asymmetric public keys.

    Fail-closed design: rejects missing config, disallowed algorithms, unknown key IDs,
    bad signatures, wrong issuer/audience, and expired or malformed tokens.
    """
    if not settings.auth_enabled:
        raise AppError(
            code="AUTH_DISABLED",
            message="Authentication is disabled in configuration.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if not settings.auth_boundary_configured:
        raise AppError(
            code="AUTH_NOT_CONFIGURED",
            message=(
                "Supabase Auth verification is not configured. "
                "Set SUPABASE_URL and SUPABASE_JWKS_URL (or derived URL)."
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if not token or not token.strip():
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="Missing bearer access token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Malformed authentication token header.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    alg = str(header.get("alg", "")).upper()
    allowed_algs = settings.allowed_algorithm_list
    if not alg or alg not in allowed_algs:
        raise AppError(
            code="INVALID_TOKEN_ALGORITHM",
            message="Token signing algorithm is not permitted.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    kid = header.get("kid")
    if not kid or not isinstance(kid, str):
        raise AppError(
            code="INVALID_TOKEN_KEY",
            message="Token header is missing a valid signing key identifier.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    signing_key = jwks_cache.get_signing_key(kid)

    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            key=signing_key,
            algorithms=allowed_algs,
            audience=settings.supabase_jwt_audience,
            issuer=settings.effective_jwt_issuer,
            options={
                "require": ["sub", "exp", "iat", "iss", "aud"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
            },
            leeway=5,
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(
            code="TOKEN_EXPIRED",
            message="Authentication token has expired.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except jwt.InvalidIssuerError as exc:
        raise AppError(
            code="INVALID_TOKEN_ISSUER",
            message="Authentication token issuer is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except jwt.InvalidAudienceError as exc:
        raise AppError(
            code="INVALID_TOKEN_AUDIENCE",
            message="Authentication token audience is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except jwt.InvalidSignatureError as exc:
        raise AppError(
            code="INVALID_TOKEN_SIGNATURE",
            message="Authentication token signature verification failed.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Authentication token is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    sub = str(payload.get("sub", "")).strip()
    if not sub:
        raise AppError(
            code="INVALID_TOKEN_CLAIMS",
            message="Authentication token is missing subject identity.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    email = str(payload.get("email", "")).strip().lower()
    if not email:
        raise AppError(
            code="INVALID_TOKEN_CLAIMS",
            message="Authentication token is missing verified email claim.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user_meta = payload.get("user_metadata")
    full_name = ""
    if isinstance(user_meta, dict):
        full_name = str(user_meta.get("full_name") or user_meta.get("name") or "").strip()

    return VerifiedTokenClaims(
        sub=sub,
        email=email,
        full_name=full_name,
        issuer=str(payload["iss"]),
        audience=payload["aud"],
        expires_at=int(payload["exp"]),
        authentication_level=str(payload["aal"]) if payload.get("aal") else None,
    )
