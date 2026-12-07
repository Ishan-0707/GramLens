"""Deterministic security tests for Supabase JWKS & JWT verification."""

import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.core.exceptions import AppError
from app.modules.auth.jwks import SupabaseJWKSCache
from app.modules.auth.jwt_verifier import verify_supabase_jwt


def _generate_rsa_jwk(kid: str) -> tuple[rsa.RSAPrivateKey, dict]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, public_jwk


def _make_settings() -> Settings:
    return Settings(
        app_env="test",
        supabase_url="https://example.supabase.co",
        supabase_jwt_audience="authenticated",
        supabase_allowed_algorithms="ES256,RS256",
        auth_enabled=True,
    )


def _sign_token(
    private_key,
    *,
    kid: str = "key-1",
    alg: str = "RS256",
    sub: str = "supa-user-1",
    email: str = "planner@gramlens.test",
    iss: str = "https://example.supabase.co/auth/v1",
    aud: str = "authenticated",
    exp_offset: int = 3600,
    iat_offset: int = -10,
) -> str:
    now = int(time.time())
    payload = {
        "sub": sub,
        "email": email,
        "iss": iss,
        "aud": aud,
        "iat": now + iat_offset,
        "exp": now + exp_offset,
        "user_metadata": {"full_name": "Rural Planner"},
    }
    return jwt.encode(payload, private_key, algorithm=alg, headers={"kid": kid})


def test_valid_jwt_verifies_via_jwks_and_uses_cache() -> None:
    private_key, public_jwk = _generate_rsa_jwk("key-1")
    fetch_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal fetch_count
        fetch_count += 1
        return httpx.Response(200, json={"keys": [public_jwk]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    cache = SupabaseJWKSCache(
        jwks_url="https://example.supabase.co/auth/v1/.well-known/jwks.json",
        http_client=client,
    )
    settings = _make_settings()
    token = _sign_token(private_key)

    claims1 = verify_supabase_jwt(token, settings, cache)
    claims2 = verify_supabase_jwt(token, settings, cache)

    assert claims1.sub == "supa-user-1"
    assert claims1.email == "planner@gramlens.test"
    assert claims2.full_name == "Rural Planner"
    assert fetch_count == 1  # Cached on second request


def test_unknown_kid_triggers_refresh_and_rejects_if_still_missing() -> None:
    private_key, public_jwk = _generate_rsa_jwk("key-1")
    other_key, _ = _generate_rsa_jwk("key-unknown")
    fetch_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal fetch_count
        fetch_count += 1
        return httpx.Response(200, json={"keys": [public_jwk]})

    cache = SupabaseJWKSCache(
        jwks_url="https://example.supabase.co/auth/v1/.well-known/jwks.json",
        refresh_cooldown_seconds=10,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    settings = _make_settings()

    # Warm cache with valid key
    verify_supabase_jwt(_sign_token(private_key, kid="key-1"), settings, cache)
    assert fetch_count == 1

    # Unknown kid triggers one refresh and then rejects
    bad_token = _sign_token(other_key, kid="key-unknown")
    with pytest.raises(AppError) as exc_info:
        verify_supabase_jwt(bad_token, settings, cache)
    assert exc_info.value.code == "INVALID_TOKEN_KEY"
    assert exc_info.value.status_code == 401
    assert fetch_count == 2


def test_rejects_expired_wrong_issuer_wrong_audience_bad_sig_and_disallowed_alg() -> None:
    private_key, public_jwk = _generate_rsa_jwk("key-1")
    wrong_key, _ = _generate_rsa_jwk("key-1")
    cache = SupabaseJWKSCache(
        jwks_url="https://example.supabase.co/auth/v1/.well-known/jwks.json",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"keys": [public_jwk]})
            )
        ),
    )
    settings = _make_settings()

    with pytest.raises(AppError) as expired_exc:
        verify_supabase_jwt(_sign_token(private_key, exp_offset=-120), settings, cache)
    assert expired_exc.value.code == "TOKEN_EXPIRED"

    with pytest.raises(AppError) as iss_exc:
        verify_supabase_jwt(
            _sign_token(private_key, iss="https://evil.example.com/auth/v1"), settings, cache
        )
    assert iss_exc.value.code == "INVALID_TOKEN_ISSUER"

    with pytest.raises(AppError) as aud_exc:
        verify_supabase_jwt(_sign_token(private_key, aud="other-app"), settings, cache)
    assert aud_exc.value.code == "INVALID_TOKEN_AUDIENCE"

    with pytest.raises(AppError) as sig_exc:
        verify_supabase_jwt(_sign_token(wrong_key, kid="key-1"), settings, cache)
    assert sig_exc.value.code == "INVALID_TOKEN_SIGNATURE"

    hs_token = jwt.encode(
        {
            "sub": "1",
            "email": "a@b.com",
            "iss": settings.effective_jwt_issuer,
            "aud": "authenticated",
        },
        "shared-secret-value-at-least-32-bytes-long",
        algorithm="HS256",
        headers={"kid": "key-1"},
    )
    with pytest.raises(AppError) as alg_exc:
        verify_supabase_jwt(hs_token, settings, cache)
    assert alg_exc.value.code == "INVALID_TOKEN_ALGORITHM"


def test_jwks_unavailable_and_unconfigured_fail_closed() -> None:
    private_key, _ = _generate_rsa_jwk("key-1")
    token = _sign_token(private_key)
    settings = _make_settings()

    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("JWKS unreachable")

    cache = SupabaseJWKSCache(
        jwks_url="https://example.supabase.co/auth/v1/.well-known/jwks.json",
        http_client=httpx.Client(transport=httpx.MockTransport(failing_handler)),
    )
    with pytest.raises(AppError) as jwks_exc:
        verify_supabase_jwt(token, settings, cache)
    assert jwks_exc.value.code == "JWKS_UNAVAILABLE"
    assert jwks_exc.value.status_code == 503

    unconfigured = Settings(supabase_url="", supabase_jwks_url="", auth_enabled=True)
    with pytest.raises(AppError) as cfg_exc:
        verify_supabase_jwt(token, unconfigured, cache)
    assert cfg_exc.value.code == "AUTH_NOT_CONFIGURED"
    assert cfg_exc.value.status_code == 503
