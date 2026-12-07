"""Strictly development-only GoTrue-compatible OIDC/JWKS provider for local browser login.

NEVER activates outside ``app_env == "development"`` with ``dev_local_auth_enabled=True``.
Production JWT verification (``verify_supabase_jwt`` + ``SupabaseJWKSCache``) and PostgreSQL
RBAC stay 100% unchanged and continue validating every Bearer token cryptographically.
"""

import hashlib
import hmac
import json
import secrets
import time
import uuid
from pathlib import Path
from typing import Annotated, Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.models.accessibility import DevLocalIdentity

KEY_FILE_PATH = Path(__file__).resolve().parents[3] / ".dev_oidc_key.pem"
DEV_KEY_ID = "gramlens-local-dev-rsa-1"
DEV_ISSUER_SUFFIX = "/dev-oidc/auth/v1"


def hash_password_scrypt(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Derive a salted scrypt digest without storing plaintext credentials."""
    salt = salt_hex or secrets.token_hex(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=16384,
        r=8,
        p=1,
        dklen=32,
    ).hex()
    return salt, digest


def verify_password_scrypt(password: str, salt_hex: str, expected_hash: str) -> bool:
    """Verify plaintext password in constant time against salted scrypt digest."""
    _, computed = hash_password_scrypt(password, salt_hex=salt_hex)
    return hmac.compare_digest(computed, expected_hash)


def _load_or_create_rsa_private_key():
    if KEY_FILE_PATH.exists():
        raw = KEY_FILE_PATH.read_bytes()
        return serialization.load_pem_private_key(raw, password=None)

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    KEY_FILE_PATH.write_bytes(pem)
    return private_key


def _issuer_url(settings: Settings, request: Request) -> str:
    if settings.effective_jwt_issuer:
        return settings.effective_jwt_issuer.rstrip("/")
    base = str(request.base_url).rstrip("/")
    return f"{base}{DEV_ISSUER_SUFFIX}"


def _build_user_payload(identity: DevLocalIdentity) -> dict[str, Any]:
    return {
        "id": identity.supabase_sub,
        "aud": "authenticated",
        "role": "authenticated",
        "email": identity.email,
        "email_confirmed_at": identity.created_at.isoformat(),
        "user_metadata": {"full_name": identity.full_name},
    }


def _build_session_payload(
    *,
    identity: DevLocalIdentity,
    issuer: str,
    private_key: Any,
) -> dict[str, Any]:
    now = int(time.time())
    exp = now + 3600
    access_claims = {
        "sub": identity.supabase_sub,
        "email": identity.email,
        "iss": issuer,
        "aud": "authenticated",
        "role": "authenticated",
        "aal": "aal1",
        "amr": [{"method": "password", "timestamp": now}],
        "iat": now,
        "exp": exp,
        "user_metadata": {"full_name": identity.full_name},
    }
    refresh_claims = {
        "sub": identity.supabase_sub,
        "email": identity.email,
        "iss": issuer,
        "aud": "authenticated",
        "typ": "dev_refresh",
        "iat": now,
        "exp": now + 86400 * 7,
    }
    access_token = jwt.encode(
        access_claims,
        private_key,
        algorithm="RS256",
        headers={"kid": DEV_KEY_ID},
    )
    refresh_token = jwt.encode(
        refresh_claims,
        private_key,
        algorithm="RS256",
        headers={"kid": DEV_KEY_ID},
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": 3600,
        "expires_at": exp,
        "refresh_token": refresh_token,
        "user": _build_user_payload(identity),
    }


def _gotrue_error(status_code: int, code: str, description: str) -> JSONResponse:
    """Return top-level GoTrue error payload recognized by @supabase/auth-js."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": code,
            "error_code": code,
            "error_description": description,
            "msg": description,
        },
    )


def _authenticate_dev_bearer(
    *,
    authorization: str | None,
    request: Request,
    session: Session,
    cfg: Settings,
) -> DevLocalIdentity | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    private_key = _load_or_create_rsa_private_key()
    issuer = _issuer_url(cfg, request)
    try:
        claims = jwt.decode(
            token,
            private_key.public_key(),
            algorithms=["RS256"],
            audience="authenticated",
            issuer=issuer,
        )
    except jwt.PyJWTError:
        return None
    identity = session.scalar(
        select(DevLocalIdentity).where(DevLocalIdentity.supabase_sub == claims.get("sub"))
    )
    if identity is None or not identity.is_active:
        return None
    return identity


def create_dev_oidc_router(settings: Settings) -> APIRouter:
    """Instantiate local-dev OIDC router after asserting strict development-only invariants."""
    if settings.app_env != "development" or not settings.dev_local_auth_enabled:
        raise RuntimeError(
            "Dev local OIDC provider may only run when APP_ENV=development "
            "and DEV_LOCAL_AUTH_ENABLED=true."
        )

    router = APIRouter(prefix="/dev-oidc/auth/v1", tags=["Local Dev OIDC (Dev Only)"])

    @router.get("/.well-known/jwks.json")
    async def get_dev_jwks() -> dict[str, Any]:
        private_key = _load_or_create_rsa_private_key()
        jwk_dict = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
        jwk_dict["kid"] = DEV_KEY_ID
        jwk_dict["use"] = "sig"
        jwk_dict["alg"] = "RS256"
        return {"keys": [jwk_dict]}

    @router.post("/token")
    async def issue_dev_token(
        request: Request,
        session: Annotated[Session, Depends(get_db_session)],
        cfg: Annotated[Settings, Depends(get_settings)],
        grant_type: Annotated[str, Query()] = "password",
    ) -> Any:
        if cfg.app_env != "development" or not cfg.dev_local_auth_enabled:
            return _gotrue_error(status.HTTP_404_NOT_FOUND, "not_found", "Not found")

        body = await request.json()
        private_key = _load_or_create_rsa_private_key()
        issuer = _issuer_url(cfg, request)

        if grant_type == "password":
            email = str(body.get("email") or "").strip().lower()
            password = str(body.get("password") or "")
            if not email or not password:
                return _gotrue_error(
                    status.HTTP_400_BAD_REQUEST, "invalid_grant", "Missing credentials"
                )
            identity = session.scalar(
                select(DevLocalIdentity).where(func.lower(DevLocalIdentity.email) == email)
            )
            if (
                identity is None
                or not identity.is_active
                or not verify_password_scrypt(
                    password, identity.password_salt, identity.password_hash
                )
            ):
                return _gotrue_error(
                    status.HTTP_400_BAD_REQUEST, "invalid_grant", "Invalid login credentials"
                )
            return _build_session_payload(
                identity=identity, issuer=issuer, private_key=private_key
            )

        if grant_type == "refresh_token":
            ref_tok = str(body.get("refresh_token") or "")
            try:
                claims = jwt.decode(
                    ref_tok,
                    private_key.public_key(),
                    algorithms=["RS256"],
                    audience="authenticated",
                    issuer=issuer,
                )
            except jwt.PyJWTError:
                return _gotrue_error(
                    status.HTTP_400_BAD_REQUEST, "invalid_grant", "Invalid refresh token"
                )
            if claims.get("typ") != "dev_refresh":
                return _gotrue_error(
                    status.HTTP_400_BAD_REQUEST, "invalid_grant", "Invalid token type"
                )
            identity = session.scalar(
                select(DevLocalIdentity).where(DevLocalIdentity.supabase_sub == claims.get("sub"))
            )
            if identity is None or not identity.is_active:
                return _gotrue_error(
                    status.HTTP_400_BAD_REQUEST, "invalid_grant", "Inactive account"
                )
            return _build_session_payload(
                identity=identity, issuer=issuer, private_key=private_key
            )

        return _gotrue_error(
            status.HTTP_400_BAD_REQUEST, "unsupported_grant_type", "Unsupported grant"
        )

    @router.get("/user")
    async def get_dev_user(
        request: Request,
        session: Annotated[Session, Depends(get_db_session)],
        cfg: Annotated[Settings, Depends(get_settings)],
        authorization: Annotated[str | None, Header()] = None,
    ) -> Any:
        identity = _authenticate_dev_bearer(
            authorization=authorization, request=request, session=session, cfg=cfg
        )
        if identity is None:
            return _gotrue_error(status.HTTP_401_UNAUTHORIZED, "bad_jwt", "Unauthorized")
        return _build_user_payload(identity)

    @router.put("/user")
    async def update_dev_user(
        request: Request,
        session: Annotated[Session, Depends(get_db_session)],
        cfg: Annotated[Settings, Depends(get_settings)],
        authorization: Annotated[str | None, Header()] = None,
    ) -> Any:
        identity = _authenticate_dev_bearer(
            authorization=authorization, request=request, session=session, cfg=cfg
        )
        if identity is None:
            return _gotrue_error(status.HTTP_401_UNAUTHORIZED, "bad_jwt", "Unauthorized")
        body = await request.json()
        new_password = body.get("password")
        if new_password is not None:
            pw_str = str(new_password)
            if len(pw_str) < 8:
                return _gotrue_error(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "weak_password",
                    "Password must be at least 8 characters.",
                )
            salt, digest = hash_password_scrypt(pw_str)
            identity.password_salt = salt
            identity.password_hash = digest
            session.commit()
            session.refresh(identity)
        return _build_user_payload(identity)

    @router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
    async def dev_logout() -> Response:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/signup")
    async def dev_signup_disabled() -> JSONResponse:
        return _gotrue_error(
            status.HTTP_400_BAD_REQUEST,
            "signup_disabled",
            "Self-registration is disabled on local dev OIDC. Use CLI provisioning.",
        )

    @router.post("/recover")
    async def dev_recover_note() -> dict[str, str]:
        return {
            "message": (
                "Reset local dev passwords via CLI: "
                "python -m app.modules.auth.dev_local_user reset-password --email <email>"
            )
        }

    # Ensure key file exists cleanly once router initializes
    _load_or_create_rsa_private_key()
    return router


def ensure_unique_sub() -> str:
    return str(uuid.uuid4())
