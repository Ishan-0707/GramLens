"""Thread-safe Supabase JWKS retrieval, caching, and key-ID refresh logic."""

import logging
import threading
import time
from typing import Any

import httpx
import jwt
from fastapi import status

from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


class SupabaseJWKSCache:
    """Fetches and caches JWKS public keys for asymmetric Supabase JWT verification."""

    def __init__(
        self,
        jwks_url: str,
        ttl_seconds: int = 300,
        refresh_cooldown_seconds: int = 10,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._jwks_url = jwks_url
        self._ttl_seconds = ttl_seconds
        self._refresh_cooldown_seconds = refresh_cooldown_seconds
        self._http_client = http_client
        self._lock = threading.Lock()
        self._keys_by_kid: dict[str, Any] = {}
        self._fetched_at: float = 0.0
        self._last_forced_refresh: float = 0.0

    @property
    def jwks_url(self) -> str:
        return self._jwks_url

    def _is_expired(self, now: float) -> bool:
        return not self._keys_by_kid or (now - self._fetched_at) >= self._ttl_seconds

    def _fetch_jwks_payload(self) -> dict[str, Any]:
        if not self._jwks_url:
            raise AppError(
                code="AUTH_NOT_CONFIGURED",
                message=(
                    "Supabase JWKS verification endpoint is not configured. "
                    "Set SUPABASE_URL or SUPABASE_JWKS_URL."
                ),
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        try:
            if self._http_client is not None:
                response = self._http_client.get(self._jwks_url, timeout=5.0)
            else:
                with httpx.Client(timeout=5.0) as client:
                    response = client.get(self._jwks_url)
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPError as exc:
            logger.warning("Failed to retrieve Supabase JWKS: %s", type(exc).__name__)
            raise AppError(
                code="JWKS_UNAVAILABLE",
                message="Unable to reach authentication signing key endpoint.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except ValueError as exc:
            logger.warning("Invalid JSON payload returned by JWKS endpoint.")
            raise AppError(
                code="JWKS_INVALID",
                message="Authentication signing key response was malformed.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
            raise AppError(
                code="JWKS_INVALID",
                message="Authentication signing key set is missing 'keys'.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return payload

    def _parse_keys(self, payload: dict[str, Any]) -> dict[str, Any]:
        parsed: dict[str, Any] = {}
        for jwk_dict in payload.get("keys", []):
            if not isinstance(jwk_dict, dict):
                continue
            kid = jwk_dict.get("kid")
            if not kid or not isinstance(kid, str):
                continue
            try:
                py_jwk = jwt.PyJWK.from_dict(jwk_dict)
                parsed[kid] = py_jwk.key
            except (jwt.PyJWKError, ValueError, TypeError) as exc:
                logger.warning(
                    "Skipping unsupported JWK entry [kid=%s]: %s", kid, type(exc).__name__
                )
        return parsed

    def get_signing_key(self, kid: str) -> Any:
        """Resolve a signing key by `kid`, refreshing cache safely on expiry or unknown `kid`."""
        now = time.monotonic()
        with self._lock:
            if not self._is_expired(now) and kid in self._keys_by_kid:
                return self._keys_by_kid[kid]

            can_force_refresh = (now - self._last_forced_refresh) >= self._refresh_cooldown_seconds
            if self._is_expired(now) or (kid not in self._keys_by_kid and can_force_refresh):
                payload = self._fetch_jwks_payload()
                parsed = self._parse_keys(payload)
                self._keys_by_kid = parsed
                self._fetched_at = time.monotonic()
                if kid not in parsed:
                    self._last_forced_refresh = self._fetched_at

            if kid in self._keys_by_kid:
                return self._keys_by_kid[kid]

        raise AppError(
            code="INVALID_TOKEN_KEY",
            message="Token signing key ID is unknown or no longer valid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    def clear(self) -> None:
        """Clear cached keys (primarily for test isolation)."""
        with self._lock:
            self._keys_by_kid.clear()
            self._fetched_at = 0.0
            self._last_forced_refresh = 0.0
