"""Integration & security tests for user provisioning, RBAC, and administrative endpoints."""

import json
import os
import time
import uuid

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.assessment import PopulationObservation
from app.models.auth import AuditLog, Organization, Role, User, UserRole
from app.models.geo import DataSource, GeographicEntity
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url


def _build_test_jwks_pair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = "phase2-test-key"
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, public_jwk


def _make_jwt(
    private_key,
    *,
    sub: str,
    email: str,
    full_name: str = "Test User",
    aal: str | None = None,
) -> str:
    now = int(time.time())
    claims = {
        "sub": sub,
        "email": email,
        "iss": "https://phase2-test.supabase.co/auth/v1",
        "aud": "authenticated",
        "iat": now - 10,
        "exp": now + 3600,
        "user_metadata": {"full_name": full_name},
    }
    if aal is not None:
        claims["aal"] = aal
    return jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "phase2-test-key"},
    )


@pytest.fixture
def phase2_env():
    if os.getenv("RUN_DB_INTEGRATION", "1") != "1":
        pytest.skip("DB integration disabled")

    private_key, public_jwk = _build_test_jwks_pair()
    cache = SupabaseJWKSCache(
        jwks_url="https://phase2-test.supabase.co/auth/v1/.well-known/jwks.json",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"keys": [public_jwk]})
            )
        ),
    )
    settings = Settings(
        app_env="test",
        supabase_url="https://phase2-test.supabase.co",
        database_url=get_test_database_url(),
        auth_enabled=True,
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_jwks_cache] = lambda: cache

    created_subs: list[str] = []
    created_org_slugs: list[str] = []

    def register_sub(prefix: str) -> str:
        sub = f"test-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"{prefix}-{uuid.uuid4().hex[:8]}"
        created_org_slugs.append(slug)
        return slug

    with TestClient(app) as tc:
        yield tc, private_key, register_sub, register_org_slug

    # Clean up test-created DB records after test completes
    session = get_session_factory()()
    try:
        user_ids = session.scalars(
            select(User.id).where(User.supabase_user_id.in_(created_subs))
        ).all()
        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(delete(User).where(User.id.in_(user_ids)))
        if created_org_slugs:
            session.execute(delete(Organization).where(Organization.slug.in_(created_org_slugs)))
        session.commit()
    finally:
        session.close()


def _promote_role_in_db(supabase_sub: str, role_name: str) -> None:
    session = get_session_factory()()
    try:
        user = session.scalar(select(User).where(User.supabase_user_id == supabase_sub))
        role = session.scalar(select(Role).where(Role.name == role_name))
        assert user is not None and role is not None
        session.execute(delete(UserRole).where(UserRole.user_id == user.id))
        session.add(UserRole(user_id=user.id, role_id=role.id))
        session.commit()
    finally:
        session.close()


def test_auth_status_and_unauthenticated_rejection(phase2_env) -> None:
    tc, _, _, _ = phase2_env

    status_resp = tc.get("/api/v1/auth/status")
    assert status_resp.status_code == status.HTTP_200_OK
    assert status_resp.json()["jwks_configured"] is True

    assert tc.get("/api/v1/auth/me").status_code == status.HTTP_401_UNAUTHORIZED
    assert tc.get("/api/v1/admin/users").status_code == status.HTTP_401_UNAUTHORIZED
    assert (
        tc.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == status.HTTP_401_UNAUTHORIZED
    )


def test_public_demo_is_read_only_and_can_use_reporting(phase2_env) -> None:
    tc, key, register_sub, _ = phase2_env
    sub = register_sub("public-demo")
    email = f"demo-{sub[:12]}@gramlens.test"
    token = _make_jwt(key, sub=sub, email=email, full_name="Public Demo")
    headers = {"Authorization": f"Bearer {token}"}

    me = tc.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == status.HTTP_200_OK
    _promote_role_in_db(sub, "public_demo")

    promoted = tc.get("/api/v1/auth/me", headers=headers)
    assert promoted.status_code == status.HTTP_200_OK
    assert "public_demo" in [role["name"] for role in promoted.json()["roles"]]

    assert tc.get("/api/v1/monitoring/summary", headers=headers).status_code == status.HTTP_200_OK
    assert tc.get("/api/v1/reports/district", headers=headers).status_code == status.HTTP_200_OK
    analyst = tc.post(
        "/api/v1/intelligence/analyst/village",
        headers=headers,
        json={"village_id": str(uuid.uuid4()), "question": "What is known?"},
    )
    assert analyst.status_code == status.HTTP_200_OK

    denied_profile = tc.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"full_name": "Mutated Demo"},
    )
    assert denied_profile.status_code == status.HTTP_403_FORBIDDEN
    assert denied_profile.json()["error"]["code"] == "DEMO_READ_ONLY"

    denied_mutation = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers=headers,
        files={"file": ("demo.geojson", b"{}", "application/geo+json")},
        data={"data_source_code": "demo", "mode": "validate_only"},
    )
    assert denied_mutation.status_code == status.HTTP_403_FORBIDDEN
    assert denied_mutation.json()["error"]["code"] == "DEMO_READ_ONLY"
    denied_role_change = tc.patch(
        f"/api/v1/admin/users/{uuid.uuid4()}/roles",
        headers=headers,
        json={"role_names": ["super_admin"]},
    )
    assert denied_role_change.status_code == status.HTTP_403_FORBIDDEN
    assert denied_role_change.json()["error"]["code"] == "DEMO_READ_ONLY"
    denied_analysis = tc.post(
        "/api/v1/intelligence/planning/optimize",
        headers=headers,
        json={"recommendation_run_id": str(uuid.uuid4()), "budget_inr": 1},
    )
    assert denied_analysis.status_code == status.HTTP_403_FORBIDDEN
    assert denied_analysis.json()["error"]["code"] == "DEMO_READ_ONLY"
    denied_plan_create = tc.post(
        "/api/v1/intelligence/planning/plans",
        headers=headers,
        json={
            "recommendation_run_id": str(uuid.uuid4()),
            "name": "Unauthorized demo plan",
            "budget_inr": 1,
        },
    )
    assert denied_plan_create.status_code == status.HTTP_403_FORBIDDEN
    assert denied_plan_create.json()["error"]["code"] == "DEMO_READ_ONLY"
    denied_plan_submit = tc.post(
        f"/api/v1/intelligence/planning/plans/{uuid.uuid4()}/submit",
        headers=headers,
    )
    assert denied_plan_submit.status_code == status.HTTP_403_FORBIDDEN
    assert denied_plan_submit.json()["error"]["code"] == "DEMO_READ_ONLY"


def test_grounded_analyst_does_not_expose_other_organizations_child_records(phase2_env) -> None:
    tc, key, register_sub, register_org_slug = phase2_env
    sub = register_sub("analyst-scope")
    email = f"analyst-scope-{sub[:10]}@gramlens.test"
    headers = {"Authorization": f"Bearer {_make_jwt(key, sub=sub, email=email)}"}
    assert tc.get("/api/v1/auth/me", headers=headers).status_code == status.HTTP_200_OK
    _promote_role_in_db(sub, "public_demo")

    session = get_session_factory()()
    other_org = None
    village = None
    try:
        source = session.scalar(select(DataSource).limit(1))
        assert source is not None
        other_org = Organization(
            name="Analyst Scope Test Organization",
            slug=register_org_slug("analyst-scope"),
        )
        session.add(other_org)
        session.flush()
        village = GeographicEntity(
            admin_level="village",
            official_name="Shared Analyst Scope Test Village",
            normalized_name="shared analyst scope test village",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
        )
        session.add(village)
        session.flush()
        session.add(
            PopulationObservation(
                organization_id=other_org.id,
                geographic_entity_id=village.id,
                reference_year=2025,
                measurement_definition="Organization-scoped test population",
                total_population=987654,
                source_name="Organization-scoped private test record",
                epistemic_classification="user_submitted",
                is_synthetic=False,
            )
        )
        session.commit()

        response = tc.post(
            "/api/v1/intelligence/analyst/village",
            headers=headers,
            json={"village_id": str(village.id), "question": "What is known?"},
        )

        assert response.status_code == status.HTTP_200_OK
        assert not any(
            fact["type"] == "observed_population" for fact in response.json()["facts"]
        )
        assert "987654" not in response.text
        assert "Organization-scoped private test record" not in response.text
    finally:
        if village is not None:
            session.execute(
                delete(PopulationObservation).where(
                    PopulationObservation.geographic_entity_id == village.id
                )
            )
            session.execute(delete(GeographicEntity).where(GeographicEntity.id == village.id))
        if other_org is not None:
            session.execute(delete(Organization).where(Organization.id == other_org.id))
        session.commit()
        session.close()


def test_district_report_scopes_geography_and_uses_latest_population(phase2_env) -> None:
    tc, key, register_sub, _ = phase2_env
    sub = register_sub("district-report")
    email = f"district-report-{sub[:10]}@gramlens.test"
    headers = {"Authorization": f"Bearer {_make_jwt(key, sub=sub, email=email)}"}
    assert tc.get("/api/v1/auth/me", headers=headers).status_code == status.HTTP_200_OK
    _promote_role_in_db(sub, "public_demo")

    session = get_session_factory()()
    district = None
    village = None
    try:
        source = session.scalar(select(DataSource).limit(1))
        assert source is not None
        district = GeographicEntity(
            admin_level="district",
            official_name="Report Test District",
            normalized_name="report test district",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
        )
        session.add(district)
        session.flush()
        village = GeographicEntity(
            admin_level="village",
            official_name="Report Test Village",
            normalized_name="report test village",
            parent_id=district.id,
            district_id=district.id,
            hierarchy_path=str(district.id),
            data_source_id=source.id,
            epistemic_tier="user_submitted",
        )
        session.add(village)
        session.flush()
        session.add_all(
            [
                PopulationObservation(
                    geographic_entity_id=village.id,
                    reference_year=2020,
                    measurement_definition="Census population",
                    total_population=100,
                    household_count=10,
                    source_name="Report test",
                    epistemic_classification="official_outdated",
                    is_synthetic=False,
                ),
                PopulationObservation(
                    geographic_entity_id=village.id,
                    reference_year=2021,
                    measurement_definition="Census population",
                    total_population=120,
                    household_count=12,
                    source_name="Report test",
                    epistemic_classification="official_outdated",
                    is_synthetic=False,
                ),
            ]
        )
        session.commit()

        report_response = tc.get(
            f"/api/v1/reports/district?scope_id={district.id}",
            headers=headers,
        )
        assert report_response.status_code == status.HTTP_200_OK
        report = report_response.json()
        assert report["scope"]["name"] == "Report Test District"
        assert report["summary"]["population_observations"] == 1
        assert report["summary"]["imported_population"] == 120
        assert report["summary"]["households"] == 12
        assert report["summary"]["population_reference_years"] == {
            "minimum": 2021,
            "maximum": 2021,
        }
        assert (
            tc.get(
                f"/api/v1/reports/district?scope_id={village.id}",
                headers=headers,
            ).status_code
            == status.HTTP_404_NOT_FOUND
        )
    finally:
        if village is not None:
            session.execute(
                delete(PopulationObservation).where(
                    PopulationObservation.geographic_entity_id == village.id
                )
            )
            session.execute(delete(GeographicEntity).where(GeographicEntity.id == village.id))
        if district is not None:
            session.execute(delete(GeographicEntity).where(GeographicEntity.id == district.id))
        session.commit()
        session.close()


def test_idempotent_provisioning_profile_update_and_escalation_guards(phase2_env) -> None:
    tc, key, register_sub, _ = phase2_env
    sub = register_sub("viewer")
    email = f"viewer-{sub[:12]}@gramlens.test"
    token = _make_jwt(key, sub=sub, email=email, full_name="Asha Planner")
    headers = {"Authorization": f"Bearer {token}"}

    # First & repeated calls provision idempotently with default 'viewer' role
    me1 = tc.get("/api/v1/auth/me", headers=headers)
    me2 = tc.get("/api/v1/auth/me", headers=headers)
    assert me1.status_code == status.HTTP_200_OK
    assert me1.json()["id"] == me2.json()["id"]
    assert [r["name"] for r in me1.json()["roles"]] == ["viewer"]
    assert me1.json()["account_status"] == "active"

    # Permitted self-profile update works
    patch_ok = tc.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"full_name": "Asha Block Coordinator", "designation": "Surveyor"},
    )
    assert patch_ok.status_code == status.HTTP_200_OK
    assert patch_ok.json()["full_name"] == "Asha Block Coordinator"

    # Privilege escalation via profile update payload is rejected
    patch_esc = tc.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"full_name": "Hack", "roles": ["super_admin"]},
    )
    assert patch_esc.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    # Viewer cannot access admin endpoints or another user's profile
    assert tc.get("/api/v1/admin/users", headers=headers).status_code == status.HTTP_403_FORBIDDEN
    assert (
        tc.get(f"/api/v1/admin/users/{me1.json()['id']}", headers=headers).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.get("/api/v1/admin/audit-logs", headers=headers).status_code == status.HTTP_403_FORBIDDEN
    )


def test_admin_user_role_status_org_and_audit_workflows(phase2_env) -> None:
    tc, key, register_sub, register_org_slug = phase2_env

    admin_sub = register_sub("admin")
    admin_token = _make_jwt(
        key, sub=admin_sub, email=f"admin-{admin_sub[:10]}@gramlens.test", full_name="State Admin"
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    district_sub = register_sub("district")
    district_token = _make_jwt(
        key,
        sub=district_sub,
        email=f"dist-{district_sub[:10]}@gramlens.test",
        full_name="District Officer",
    )
    district_headers = {"Authorization": f"Bearer {district_token}"}

    target_sub = register_sub("target")
    target_email = f"target-{target_sub[:10]}@gramlens.test"
    target_token = _make_jwt(key, sub=target_sub, email=target_email, full_name="Field Staff")
    target_headers = {"Authorization": f"Bearer {target_token}"}

    unassigned_sub = register_sub("unassigned")
    unassigned_email = f"unassigned-{unassigned_sub[:10]}@gramlens.test"
    unassigned_token = _make_jwt(
        key, sub=unassigned_sub, email=unassigned_email, full_name="Unassigned User"
    )
    unassigned_headers = {"Authorization": f"Bearer {unassigned_token}"}

    # Provision accounts before assigning administrative scope.
    admin_me = tc.get("/api/v1/auth/me", headers=admin_headers).json()
    district_me = tc.get("/api/v1/auth/me", headers=district_headers).json()
    target_me = tc.get("/api/v1/auth/me", headers=target_headers).json()
    unassigned_me = tc.get("/api/v1/auth/me", headers=unassigned_headers).json()

    _promote_role_in_db(admin_sub, "state_admin")
    _promote_role_in_db(district_sub, "district_planner")
    session = get_session_factory()()
    try:
        state_admin = session.scalar(select(User).where(User.supabase_user_id == admin_sub))
        target = session.scalar(select(User).where(User.supabase_user_id == target_sub))
        assert state_admin is not None
        assert target is not None
        state_admin.assigned_region_code = "BLK-01"
        target.assigned_region_code = "BLK-01"
        session.commit()
    finally:
        session.close()

    # Self-role modification and self-suspension must be forbidden (403)
    assert (
        tc.patch(
            f"/api/v1/admin/users/{admin_me['id']}/roles",
            headers=admin_headers,
            json={"role_names": ["super_admin"]},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.patch(
            f"/api/v1/admin/users/{admin_me['id']}/status",
            headers=admin_headers,
            json={"account_status": "suspended"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # State administrators remain regional and cannot grant Platform Owner access.
    esc_resp = tc.patch(
        f"/api/v1/admin/users/{target_me['id']}/roles",
        headers=admin_headers,
        json={"role_names": ["super_admin"]},
    )
    assert esc_resp.status_code == status.HTTP_403_FORBIDDEN
    assert esc_resp.json()["error"]["code"] == "ROLE_ESCALATION_DENIED"
    region_users = tc.get("/api/v1/admin/users", headers=admin_headers)
    assert region_users.status_code == status.HTTP_200_OK
    region_user_ids = {item["id"] for item in region_users.json()["items"]}
    assert target_me["id"] in region_user_ids
    assert unassigned_me["id"] not in region_user_ids

    # State admin can only create organizations and manage users in its assigned region.
    slug = register_org_slug("block-office")
    org_resp = tc.post(
        "/api/v1/admin/organizations",
        headers=admin_headers,
        json={
            "name": "Sample Block Office",
            "slug": slug,
            "org_type": "block_office",
            "region_code": "BLK-01",
        },
    )
    assert org_resp.status_code == status.HTTP_201_CREATED
    org_id = org_resp.json()["id"]

    upd_user = tc.patch(
        f"/api/v1/admin/users/{unassigned_me['id']}",
        headers=admin_headers,
        json={"organization_id": org_id, "assigned_region_code": "BLK-01"},
    )
    assert upd_user.status_code == status.HTTP_200_OK
    assert upd_user.json()["organization"]["id"] == org_id

    role_resp = tc.patch(
        f"/api/v1/admin/users/{unassigned_me['id']}/roles",
        headers=admin_headers,
        json={"role_names": ["block_planner"]},
    )
    assert role_resp.status_code == status.HTTP_200_OK
    assert [r["name"] for r in role_resp.json()["roles"]] == ["block_planner"]

    # Search and filter user listing
    list_resp = tc.get(
        f"/api/v1/admin/users?search={unassigned_email}&role=block_planner",
        headers=admin_headers,
    )
    assert list_resp.status_code == status.HTTP_200_OK
    assert list_resp.json()["total"] == 1
    scoped_users = tc.get("/api/v1/admin/users", headers=admin_headers)
    assert scoped_users.status_code == status.HTTP_200_OK
    assert district_me["id"] not in {item["id"] for item in scoped_users.json()["items"]}

    # Suspend target user and verify immediate 403 block
    susp_resp = tc.patch(
        f"/api/v1/admin/users/{unassigned_me['id']}/status",
        headers=admin_headers,
        json={"account_status": "suspended", "reason": "Verification audit"},
    )
    assert susp_resp.status_code == status.HTTP_200_OK
    assert susp_resp.json()["account_status"] == "suspended"

    blocked_resp = tc.get("/api/v1/auth/me", headers=unassigned_headers)
    assert blocked_resp.status_code == status.HTTP_403_FORBIDDEN
    assert blocked_resp.json()["error"]["code"] == "ACCOUNT_INACTIVE"

    # Audit logs recorded the mutations without leaking tokens
    audit_resp = tc.get("/api/v1/admin/audit-logs", headers=admin_headers)
    assert audit_resp.status_code == status.HTTP_200_OK
    actions = {item["action"] for item in audit_resp.json()["items"]}
    assert "user.roles_assigned" in actions
    assert "user.status_changed" in actions
    assert "organization.created" in actions
    assert district_me["id"] is not None


def test_midway_checkpoint_security_verification(phase2_env) -> None:
    """Midway security regression suite: bootstrap, cross-org isolation, audit immutability."""
    from app.modules.auth.bootstrap import bootstrap_super_admin

    tc, key, register_sub, register_org_slug = phase2_env

    # 1. Create two isolated district organizations and scoped admins/users
    session = get_session_factory()()
    try:
        org_a = Organization(name="Org Alpha", slug=register_org_slug("alpha"))
        org_b = Organization(name="Org Beta", slug=register_org_slug("beta"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    admin_a_sub = register_sub("admin-a")
    admin_a_email = f"admin-a-{admin_a_sub[:8]}@gramlens.test"
    admin_a_token = _make_jwt(key, sub=admin_a_sub, email=admin_a_email, full_name="Admin A")
    admin_a_headers = {"Authorization": f"Bearer {admin_a_token}"}
    admin_a_id = uuid.UUID(tc.get("/api/v1/auth/me", headers=admin_a_headers).json()["id"])

    user_a_sub = register_sub("user-a")
    user_a_email = f"user-a-{user_a_sub[:8]}@gramlens.test"
    user_a_id = uuid.UUID(
        tc.get(
            "/api/v1/auth/me",
            headers={
                "Authorization": f"Bearer {_make_jwt(key, sub=user_a_sub, email=user_a_email)}"
            },
        ).json()["id"]
    )

    user_b_sub = register_sub("user-b")
    user_b_email = f"user-b-{user_b_sub[:8]}@gramlens.test"
    user_b_id = uuid.UUID(
        tc.get(
            "/api/v1/auth/me",
            headers={
                "Authorization": f"Bearer {_make_jwt(key, sub=user_b_sub, email=user_b_email)}"
            },
        ).json()["id"]
    )

    _promote_role_in_db(admin_a_sub, "state_admin")
    session = get_session_factory()()
    try:
        for uid, oid in ((admin_a_id, org_a_id), (user_a_id, org_a_id), (user_b_id, org_b_id)):
            u = session.get(User, uid)
            assert u is not None
            u.organization_id = oid
        session.commit()
    finally:
        session.close()
    # Org A district_planner sees only Org A in /admin/users and /admin/organizations
    users_a = tc.get("/api/v1/admin/users", headers=admin_a_headers)
    assert users_a.status_code == status.HTTP_200_OK
    returned_ids = {item["id"] for item in users_a.json()["items"]}
    assert str(user_a_id) in returned_ids
    assert str(user_b_id) not in returned_ids

    orgs_a = tc.get("/api/v1/admin/organizations", headers=admin_a_headers)
    assert orgs_a.status_code == status.HTTP_200_OK
    assert [o["id"] for o in orgs_a.json()["items"]] == [str(org_a_id)]

    # Cross-org inspection & mutation attempts MUST return 403 ORGANIZATION_SCOPE_DENIED
    for method, url, payload in (
        ("GET", f"/api/v1/admin/users/{user_b_id}", None),
        ("PATCH", f"/api/v1/admin/users/{user_b_id}", {"designation": "CrossTenant"}),
        ("PATCH", f"/api/v1/admin/users/{user_b_id}/roles", {"role_names": ["block_planner"]}),
        ("PATCH", f"/api/v1/admin/users/{user_b_id}/status", {"account_status": "suspended"}),
        ("PATCH", f"/api/v1/admin/users/{user_a_id}", {"organization_id": str(org_b_id)}),
    ):
        resp = tc.request(method, url, headers=admin_a_headers, json=payload)
        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert resp.json()["error"]["code"] == "ORGANIZATION_SCOPE_DENIED"

    # Audit log immutability over HTTP & secret sanitization check
    assert (
        tc.delete("/api/v1/admin/audit-logs", headers=admin_a_headers).status_code
        == status.HTTP_405_METHOD_NOT_ALLOWED
    )
    session = get_session_factory()()
    try:
        recent_logs = session.scalars(select(AuditLog).limit(50)).all()
        for entry in recent_logs:
            serialized = json.dumps(entry.details)
            assert "Bearer " not in serialized
            assert "eyJ" not in serialized
    finally:
        session.close()

    # Super-admin CLI bootstrap single-use protection (safe if no super_admin exists yet)
    session = get_session_factory()()
    try:
        super_role = session.scalar(select(Role).where(Role.name == "super_admin"))
        assert super_role is not None
        pre_existing = session.scalars(
            select(UserRole).where(UserRole.role_id == super_role.id)
        ).all()
        if not pre_existing:
            promoted = bootstrap_super_admin(session, email=user_a_email)
            assert promoted.id == user_a_id
            with pytest.raises(RuntimeError, match="already exists"):
                bootstrap_super_admin(session, email=user_b_email)
    finally:
        session.close()


def test_platform_owner_has_full_admin_access_and_requires_mfa(phase2_env) -> None:
    tc, key, register_sub, register_org_slug = phase2_env
    owner_sub = register_sub("owner")
    owner_email = f"owner-{owner_sub[:12]}@gramlens.test"
    owner_token = _make_jwt(
        key, sub=owner_sub, email=owner_email, full_name="Platform Owner", aal="aal2"
    )
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    owner_profile = tc.get("/api/v1/auth/me", headers=owner_headers)
    assert owner_profile.status_code == status.HTTP_200_OK
    _promote_role_in_db(owner_sub, "super_admin")

    assert tc.get("/api/v1/admin/users", headers=owner_headers).status_code == status.HTTP_200_OK
    org_slug = register_org_slug("owner-org")
    created = tc.post(
        "/api/v1/admin/organizations",
        headers=owner_headers,
        json={"name": "Owner Managed Organization", "slug": org_slug},
    )
    assert created.status_code == status.HTTP_201_CREATED
    org_id = created.json()["id"]
    updated = tc.patch(
        f"/api/v1/admin/organizations/{org_id}",
        headers=owner_headers,
        json={"name": "Owner Updated Organization"},
    )
    assert updated.status_code == status.HTTP_200_OK
    assert updated.json()["name"] == "Owner Updated Organization"

    no_mfa_sub = register_sub("owner-no-mfa")
    no_mfa_email = f"owner-no-mfa-{no_mfa_sub[:10]}@gramlens.test"
    no_mfa_headers = {
        "Authorization": f"Bearer {_make_jwt(key, sub=no_mfa_sub, email=no_mfa_email)}"
    }
    no_mfa_profile = tc.get("/api/v1/auth/me", headers=no_mfa_headers)
    assert no_mfa_profile.status_code == status.HTTP_200_OK
    _promote_role_in_db(no_mfa_sub, "super_admin")
    no_mfa_response = tc.get("/api/v1/admin/users", headers=no_mfa_headers)
    assert no_mfa_response.status_code == status.HTTP_403_FORBIDDEN
    assert no_mfa_response.json()["error"]["code"] == "PLATFORM_OWNER_MFA_REQUIRED"


def test_bootstrap_refuses_public_demo_identity(phase2_env) -> None:
    from app.modules.auth.bootstrap import bootstrap_super_admin

    tc, key, register_sub, _ = phase2_env
    demo_sub = register_sub("owner-demo-conflict")
    demo_email = f"demo-owner-{demo_sub[:10]}@gramlens.test"
    demo_headers = {"Authorization": f"Bearer {_make_jwt(key, sub=demo_sub, email=demo_email)}"}
    assert tc.get("/api/v1/auth/me", headers=demo_headers).status_code == status.HTTP_200_OK
    _promote_role_in_db(demo_sub, "public_demo")

    session = get_session_factory()()
    try:
        with pytest.raises(RuntimeError, match="public demo identity"):
            bootstrap_super_admin(session, email=demo_email, allow_additional=True)
    finally:
        session.close()
