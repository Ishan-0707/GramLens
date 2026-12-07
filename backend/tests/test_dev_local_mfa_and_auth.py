"""Tests for local password-only dev Platform Owner login, demo boundaries, and production MFA."""

import os
import uuid
from pathlib import Path

import httpx
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import delete, select

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.accessibility import DevLocalIdentity
from app.models.auth import AuditLog, Organization, User, UserRole
from app.modules.auth.bootstrap import bootstrap_super_admin
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.dev_local_oidc import create_dev_oidc_router
from app.modules.auth.dev_local_user import provision_dev_account
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair, _make_jwt


def test_local_dev_password_only_owner_and_demo_read_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db_url = get_test_database_url()
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("API_RATE_LIMIT_REQUESTS", os.getenv("API_RATE_LIMIT_REQUESTS", "100000"))
    monkeypatch.setattr(
        "app.modules.auth.dev_local_user.LOCAL_OWNER_CRED_FILE",
        tmp_path / "owner.txt",
    )
    monkeypatch.setattr(
        "app.modules.auth.dev_local_user.LOCAL_DEMO_CRED_FILE",
        tmp_path / "demo.txt",
    )

    tag = uuid.uuid4().hex[:8]
    owner_email = f"test-owner-{tag}@gramlens.test"
    demo_email = f"test-demo-{tag}@gramlens.test"
    org_slug = f"test-auth-org-{tag}"
    owner_pw = "TestOwnerStrongPass!123"
    demo_pw = "TestDemoStrongPass!123"

    session = get_session_factory()()
    try:
        with pytest.raises(RuntimeError, match="Direct super_admin assignment is disallowed"):
            provision_dev_account(
                session,
                email=owner_email,
                full_name="Disallowed Owner",
                org_slug=None,
                org_name="None",
                role_name="super_admin",
                password=owner_pw,
            )

        provision_dev_account(
            session,
            email=demo_email,
            full_name="Test Demo User",
            org_slug=org_slug,
            org_name="Test Auth Org",
            role_name="public_demo",
            password=demo_pw,
        )
        provision_dev_account(
            session,
            email=owner_email,
            full_name="Test Owner User",
            org_slug=None,
            org_name="Platform",
            role_name="viewer",
            password=owner_pw,
        )
        bootstrap_super_admin(session, email=owner_email, allow_additional=True)
    finally:
        session.close()

    settings = Settings(
        app_env="development",
        database_url=db_url,
        auth_enabled=True,
        dev_local_auth_enabled=True,
        platform_owner_require_mfa=True,
        api_rate_limit_requests=100000,
        supabase_url="http://testserver/dev-oidc",
        supabase_jwks_url="http://testserver/dev-oidc/auth/v1/.well-known/jwks.json",
        supabase_jwt_issuer="http://testserver/dev-oidc/auth/v1",
        supabase_jwt_audience="authenticated",
        supabase_allowed_algorithms="RS256",
    )
    app = create_app(settings)
    local_client = TestClient(app)
    jwks_cache = SupabaseJWKSCache(
        jwks_url=settings.effective_jwks_url,
        http_client=local_client,
    )
    app.dependency_overrides[get_jwks_cache] = lambda: jwks_cache

    try:
        # 1. Local OIDC does not mount TOTP MFA enrollment/factor routes
        assert (
            local_client.post(
                "/dev-oidc/auth/v1/factors", json={"factor_type": "totp"}
            ).status_code
            == status.HTTP_404_NOT_FOUND
        )

        # 2. Invalid credentials rejected with top-level GoTrue error
        bad_login = local_client.post(
            "/dev-oidc/auth/v1/token?grant_type=password",
            json={"email": demo_email, "password": "wrong-password"},
        )
        assert bad_login.status_code == status.HTTP_400_BAD_REQUEST
        assert bad_login.json()["error_description"] == "Invalid login credentials"

        # 3. Demo login succeeds and remains strictly read-only
        demo_login = local_client.post(
            "/dev-oidc/auth/v1/token?grant_type=password",
            json={"email": demo_email, "password": demo_pw},
        )
        assert demo_login.status_code == status.HTTP_200_OK
        demo_headers = {"Authorization": f"Bearer {demo_login.json()['access_token']}"}
        me_demo = local_client.get("/api/v1/auth/me", headers=demo_headers)
        assert me_demo.status_code == status.HTTP_200_OK
        assert [r["name"] for r in me_demo.json()["roles"]] == ["public_demo"]
        assert (
            local_client.get("/api/v1/monitoring/summary", headers=demo_headers).status_code == 200
        )
        assert local_client.get("/api/v1/reports/district", headers=demo_headers).status_code == 200

        mut_demo = local_client.patch(
            "/api/v1/auth/me", headers=demo_headers, json={"full_name": "Attempt Write"}
        )
        assert mut_demo.status_code == status.HTTP_403_FORBIDDEN
        assert mut_demo.json()["error"]["code"] == "DEMO_READ_ONLY"

        # 4. Local dev Platform Owner logs in directly with password only (no TOTP challenge)
        owner_login = local_client.post(
            "/dev-oidc/auth/v1/token?grant_type=password",
            json={"email": owner_email, "password": owner_pw},
        )
        assert owner_login.status_code == status.HTTP_200_OK
        owner_token = owner_login.json()["access_token"]
        owner_refresh = owner_login.json()["refresh_token"]
        owner_headers = {"Authorization": f"Bearer {owner_token}"}

        owner_me = local_client.get("/api/v1/auth/me", headers=owner_headers)
        assert owner_me.status_code == status.HTTP_200_OK
        assert [r["name"] for r in owner_me.json()["roles"]] == ["super_admin"]
        assert local_client.get("/api/v1/admin/users", headers=owner_headers).status_code == 200

        # Refresh token preserves local Platform Owner workspace access
        refreshed = local_client.post(
            "/dev-oidc/auth/v1/token?grant_type=refresh_token",
            json={"refresh_token": owner_refresh},
        )
        assert refreshed.status_code == status.HTTP_200_OK
        refreshed_headers = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}
        assert local_client.get("/api/v1/admin/users", headers=refreshed_headers).status_code == 200
    finally:
        cleanup_session = get_session_factory()()
        try:
            u_ids = list(
                cleanup_session.scalars(
                    select(User.id).where(User.email.in_([owner_email, demo_email]))
                ).all()
            )
            if u_ids:
                cleanup_session.execute(
                    delete(AuditLog).where(AuditLog.actor_user_id.in_(u_ids))
                )
                cleanup_session.execute(delete(UserRole).where(UserRole.user_id.in_(u_ids)))
                cleanup_session.execute(delete(User).where(User.id.in_(u_ids)))
            cleanup_session.execute(
                delete(DevLocalIdentity).where(
                    DevLocalIdentity.email.in_([owner_email, demo_email])
                )
            )
            cleanup_session.execute(delete(Organization).where(Organization.slug == org_slug))
            cleanup_session.commit()
        finally:
            cleanup_session.close()


def test_dev_local_password_only_fails_closed_outside_local_dev(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db_url = get_test_database_url()
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("API_RATE_LIMIT_REQUESTS", os.getenv("API_RATE_LIMIT_REQUESTS", "100000"))
    monkeypatch.setattr(
        "app.modules.auth.dev_local_user.LOCAL_OWNER_CRED_FILE",
        tmp_path / "owner.txt",
    )

    # 1. Settings rejects dev_local_auth_enabled=True outside development (staging/test/prod)
    for blocked_env in ("staging", "test", "production"):
        with pytest.raises(ValidationError, match="Development-local authentication"):
            Settings(
                app_env=blocked_env,
                dev_local_auth_enabled=True,
                database_url=db_url,
                supabase_url="https://example.supabase.co",
            )

    # 2. Direct router instantiation fails closed outside development/enabled flag
    with pytest.raises(RuntimeError, match="Dev local OIDC provider may only run"):
        create_dev_oidc_router(
            Settings(
                app_env="staging",
                dev_local_auth_enabled=False,
                database_url=(
                    "postgresql+psycopg://gramlens:example@db.example.org:5432/"
                    "gramlens?sslmode=verify-full"
                ),
                cors_origins="https://staging.example.org",
                supabase_url="https://example.supabase.co",
            )
        )

    # 3. External/hosted Supabase issuer STILL requires MFA (aal2) in dev mode
    tag = uuid.uuid4().hex[:8]
    ext_owner_email = f"ext-owner-{tag}@gramlens.test"
    sub = f"ext-sub-{tag}"
    session = get_session_factory()()
    try:
        user = User(
            supabase_user_id=sub,
            email=ext_owner_email,
            full_name="Hosted Owner",
            account_status="active",
        )
        session.add(user)
        session.commit()
        bootstrap_super_admin(session, email=ext_owner_email, allow_additional=True)
    finally:
        session.close()

    ext_url = "https://phase2-test.supabase.co"
    ext_issuer = f"{ext_url}/auth/v1"
    private_key, public_jwk = _build_test_jwks_pair()
    jwks_cache = SupabaseJWKSCache(
        jwks_url=f"{ext_issuer}/.well-known/jwks.json",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"keys": [public_jwk]})
            )
        ),
    )
    ext_settings = Settings(
        app_env="development",
        database_url=db_url,
        auth_enabled=True,
        dev_local_auth_enabled=True,
        platform_owner_require_mfa=True,
        api_rate_limit_requests=100000,
        supabase_url=ext_url,
        supabase_jwks_url=f"{ext_issuer}/.well-known/jwks.json",
        supabase_jwt_issuer=ext_issuer,
        supabase_jwt_audience="authenticated",
        supabase_allowed_algorithms="RS256",
    )
    app = create_app(ext_settings)
    app.dependency_overrides[get_jwks_cache] = lambda: jwks_cache
    client = TestClient(app)

    try:
        aal1_jwt = _make_jwt(private_key, sub=sub, email=ext_owner_email, aal="aal1")
        blocked = client.get(
            "/api/v1/admin/users", headers={"Authorization": f"Bearer {aal1_jwt}"}
        )
        assert blocked.status_code == status.HTTP_403_FORBIDDEN
        assert blocked.json()["error"]["code"] == "PLATFORM_OWNER_MFA_REQUIRED"

        aal2_jwt = _make_jwt(private_key, sub=sub, email=ext_owner_email, aal="aal2")
        allowed = client.get(
            "/api/v1/admin/users", headers={"Authorization": f"Bearer {aal2_jwt}"}
        )
        assert allowed.status_code == status.HTTP_200_OK
    finally:
        cleanup = get_session_factory()()
        try:
            u = cleanup.scalar(select(User).where(User.email == ext_owner_email))
            if u is not None:
                cleanup.execute(delete(AuditLog).where(AuditLog.actor_user_id == u.id))
                cleanup.execute(delete(UserRole).where(UserRole.user_id == u.id))
                cleanup.delete(u)
                cleanup.commit()
        finally:
            cleanup.close()
