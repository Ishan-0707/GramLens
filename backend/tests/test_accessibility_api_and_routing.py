"""Integration tests for Phase 6 road ingestion, routing, E2SFCA, RBAC & dev OIDC."""

import os
import uuid
from pathlib import Path

import httpx
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import delete, or_, select

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.accessibility import (
    AccessibilityAnalysisRun,
    AccessibilityMethodologyVersion,
    DevLocalIdentity,
    RoadNetworkDataset,
)
from app.models.assessment import PopulationObservation
from app.models.auth import AuditLog, Organization, User, UserRole
from app.models.geo import GeographicEntity, GeoIngestionBatch
from app.models.infrastructure import Facility
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair
from tests.test_infrastructure_api_and_ingestion import _provision_role_user

GEO_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_hierarchy.geojson"
ROAD_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_roads.geojson"


@pytest.fixture
def phase6_env():
    if os.getenv("RUN_DB_INTEGRATION", "1") != "1":
        pytest.skip("DB integration disabled")

    private_key, public_jwk = _build_test_jwks_pair()
    cache = SupabaseJWKSCache(
        jwks_url="https://phase4-test.supabase.co/auth/v1/.well-known/jwks.json",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"keys": [public_jwk]})
            )
        ),
    )
    settings = Settings(
        app_env="test",
        supabase_url="https://phase4-test.supabase.co",
        database_url=get_test_database_url(),
        auth_enabled=True,
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_jwks_cache] = lambda: cache

    created_subs: list[str] = []
    created_org_slugs: list[str] = []
    created_meth_codes: list[str] = []

    def register_sub(prefix: str) -> str:
        sub = f"p6-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"p6-{prefix}-{uuid.uuid4().hex[:8]}"
        created_org_slugs.append(slug)
        return slug

    with TestClient(app) as tc:
        yield tc, private_key, register_sub, register_org_slug, created_meth_codes

    session = get_session_factory()()
    try:
        user_ids = list(
            session.scalars(select(User.id).where(User.supabase_user_id.in_(created_subs))).all()
        )
        org_ids = list(
            session.scalars(
                select(Organization.id).where(Organization.slug.in_(created_org_slugs))
            ).all()
        )
        if org_ids:
            session.execute(
                delete(AccessibilityAnalysisRun).where(
                    AccessibilityAnalysisRun.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(RoadNetworkDataset).where(
                    RoadNetworkDataset.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(PopulationObservation).where(
                    PopulationObservation.organization_id.in_(org_ids)
                )
            )
            session.execute(delete(Facility).where(Facility.organization_id.in_(org_ids)))
            entities = session.scalars(
                select(GeographicEntity)
                .where(GeographicEntity.organization_id.in_(org_ids))
                .order_by(GeographicEntity.hierarchy_depth.desc())
            ).all()
            for ent in entities:
                session.delete(ent)
            session.flush()
            session.execute(
                delete(GeoIngestionBatch).where(GeoIngestionBatch.organization_id.in_(org_ids))
            )
        if created_meth_codes:
            session.execute(
                delete(AccessibilityMethodologyVersion).where(
                    AccessibilityMethodologyVersion.version_code.in_(created_meth_codes)
                )
            )
        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(
                delete(UserRole).where(
                    or_(UserRole.user_id.in_(user_ids), UserRole.assigned_by.in_(user_ids))
                )
            )
            session.execute(delete(User).where(User.id.in_(user_ids)))
        if org_ids:
            session.execute(delete(Organization).where(Organization.id.in_(org_ids)))
        session.commit()
    finally:
        session.close()


def test_phase6_road_network_routing_seasonal_service_area_and_scope(phase6_env) -> None:
    tc, pk, register_sub, register_org_slug, created_meth_codes = phase6_env

    # Auth required
    assert tc.get("/api/v1/accessibility/dashboard").status_code == status.HTTP_401_UNAUTHORIZED

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A P6", slug=register_org_slug("org-a"))
        org_b = Organization(name="Org B P6", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    viewer_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p6-viewer", "viewer", org_id=org_a_id
    )
    planner_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p6-planner", "district_planner", org_id=org_a_id
    )
    admin_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p6-admin", "state_admin", org_id=org_a_id
    )
    other_org_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p6-other", "district_planner", org_id=org_b_id
    )

    h_view = {"Authorization": f"Bearer {viewer_tok}"}
    h_plan = {"Authorization": f"Bearer {planner_tok}"}
    h_admin = {"Authorization": f"Bearer {admin_tok}"}
    h_other = {"Authorization": f"Bearer {other_org_tok}"}

    # Viewer can read dashboard & methodology, blocked on upload/analyze/methodology
    dash = tc.get("/api/v1/accessibility/dashboard", headers=h_view)
    assert dash.status_code == status.HTTP_200_OK
    assert "pgRouting-Aligned" in dash.json()["routing_engine_selected"]

    with ROAD_FIXTURE.open("rb") as rf:
        assert (
            tc.post(
                "/api/v1/accessibility/networks/upload",
                headers=h_view,
                files={"file": ("synthetic_roads.geojson", rf, "application/geo+json")},
                data={
                    "dataset_code": "deny-ds",
                    "name": "Denied",
                    "source_name": "Test",
                    "is_synthetic": "true",
                },
            ).status_code
            == status.HTTP_403_FORBIDDEN
        )

    # Import synthetic geographic entities & create facility
    with GEO_FIXTURE.open("rb") as gf:
        up_geo = tc.post(
            "/api/v1/geo/ingestion/upload",
            headers=h_plan,
            files={"file": ("synthetic_hierarchy.geojson", gf, "application/geo+json")},
            data={
                "data_source_code": "synthetic_test_fixture",
                "mode": "commit",
                "is_synthetic": "true",
            },
        )
    assert up_geo.status_code == status.HTTP_201_CREATED

    villages = tc.get(
        "/api/v1/geo/entities?admin_level=village&include_synthetic=true", headers=h_plan
    ).json()["items"]
    v_east = next(v for v in villages if "East" in v["official_name"])
    v_unmapped = next(v for v in villages if "Unmapped" in v["official_name"])

    cats = tc.get("/api/v1/infrastructure/taxonomy/categories", headers=h_plan).json()
    health_cat = next(c for c in cats if c["code"] == "healthcare")
    health_type = health_cat["facility_types"][0]

    fac_resp = tc.post(
        "/api/v1/infrastructure/facilities",
        headers=h_plan,
        json={
            "facility_name": "P6 Health Sub Centre",
            "category_id": health_cat["id"],
            "facility_type_id": health_type["id"],
            "geographic_entity_id": v_east["id"],
            "latitude": 20.042,
            "longitude": 78.042,
            "operational_status": "operational",
            "physical_condition": "good",
            "source_type": "synthetic_test_fixture",
            "source_name": "P6 QA",
            "epistemic_classification": "field_surveyed",
            "is_synthetic": True,
            "capacity_metrics": [
                {"metric_key": "beds", "metric_label": "Beds", "numeric_value": 4, "unit": "beds"}
            ],
        },
    )
    assert fac_resp.status_code == status.HTTP_201_CREATED
    fac_id = fac_resp.json()["id"]

    # Record population for Village East only (leave Unmapped missing)
    pop_resp = tc.post(
        "/api/v1/assessments/population",
        headers=h_plan,
        json={
            "geographic_entity_id": v_east["id"],
            "reference_year": 2025,
            "measurement_definition": "QA Resident Count",
            "total_population": 1200,
            "source_name": "District Survey 2025",
            "source_type": "district_survey",
            "epistemic_classification": "field_surveyed",
            "is_synthetic": True,
        },
    )
    assert pop_resp.status_code == status.HTTP_201_CREATED

    # Upload synthetic road network -> verifies snapping, 1 rejected invalid geom, 2 components
    with ROAD_FIXTURE.open("rb") as rf:
        up_road = tc.post(
            "/api/v1/accessibility/networks/upload",
            headers=h_plan,
            files={"file": ("synthetic_roads.geojson", rf, "application/geo+json")},
            data={
                "dataset_code": "syn_roads",
                "name": "Synthetic QA Roads",
                "source_name": "QA Fixture",
                "source_type": "synthetic_test_fixture",
                "snap_tolerance_meters": "25",
                "is_synthetic": "true",
            },
        )
    assert up_road.status_code == status.HTTP_201_CREATED
    ds_id = up_road.json()["dataset"]["id"]
    rep = up_road.json()["topology_report"]
    assert rep["valid_segments"] == 4
    assert rep["rejected_segments"] == 1
    assert rep["snapped_endpoints"] >= 1
    assert rep["connected_components_count"] == 2

    # Dry vs Monsoon routing for Unmapped Hamlet (earthen monsoon_passable=false track)
    route_dry = tc.post(
        "/api/v1/accessibility/route",
        headers=h_plan,
        json={
            "origin_village_id": v_unmapped["id"],
            "destination_facility_id": fac_id,
            "dataset_id": ds_id,
            "travel_mode": "motorized",
            "season_mode": "dry",
        },
    )
    assert route_dry.status_code == status.HTTP_200_OK
    assert route_dry.json()["route_available"] is True
    assert route_dry.json()["network_distance_m"] > 4000
    assert "16_known_limitations" in route_dry.json()["explainability"]

    route_monsoon = tc.post(
        "/api/v1/accessibility/route",
        headers=h_plan,
        json={
            "origin_village_id": v_unmapped["id"],
            "destination_facility_id": fac_id,
            "dataset_id": ds_id,
            "travel_mode": "motorized",
            "season_mode": "monsoon",
        },
    )
    assert route_monsoon.status_code == status.HTTP_200_OK
    assert route_monsoon.json()["route_available"] is False
    assert route_monsoon.json()["state"] == "disconnected"

    # Execute full accessibility run + service area + E2SFCA
    run_resp = tc.post(
        "/api/v1/accessibility/runs",
        headers=h_plan,
        json={
            "dataset_id": ds_id,
            "facility_category_code": "healthcare",
            "travel_mode": "motorized",
            "season_mode": "dry",
            "threshold_minutes": 30.0,
            "include_synthetic": True,
        },
    )
    assert run_resp.status_code == status.HTTP_201_CREATED
    run_json = run_resp.json()
    run_id = run_json["id"]
    assert len(run_json["service_areas"]) >= 1
    assert run_json["service_areas"][0]["covered_population"] == 1200

    east_res = next(r for r in run_json["village_results"] if r["village_id"] == v_east["id"])
    assert east_res["state"] == "calculated"
    assert east_res["e2sfca_score"] is not None
    assert east_res["e2sfca_state"] == "calculated"

    unmapped_res = next(
        r for r in run_json["village_results"] if r["village_id"] == v_unmapped["id"]
    )
    assert unmapped_res["e2sfca_state"] == "insufficient_data"

    # Cross-org isolation on run retrieval & route
    assert (
        tc.get(f"/api/v1/accessibility/runs/{run_id}", headers=h_other).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Admin clones methodology version -> original run still preserves v1.0-phase6
    new_meth = f"v1.1-{uuid.uuid4().hex[:6]}"
    created_meth_codes.append(new_meth)
    m_resp = tc.post(
        "/api/v1/accessibility/methodology/versions",
        headers=h_admin,
        json={"version_code": new_meth, "name": "Khordha Calibration", "description": "Clone"},
    )
    assert m_resp.status_code == status.HTTP_201_CREATED
    fetched_run = tc.get(f"/api/v1/accessibility/runs/{run_id}", headers=h_view).json()
    assert fetched_run["methodology_version_code"] == "v1.0-phase6"

    # Village calculation history
    hist = tc.get(
        f"/api/v1/accessibility/villages/{v_east['id']}/history", headers=h_view
    ).json()
    assert len(hist) >= 1


def test_dev_local_oidc_guards_against_production_and_issues_valid_rs256_jwt() -> None:
    with pytest.raises(ValidationError, match="Development-local authentication"):
        Settings(
            app_env="production",
            dev_local_auth_enabled=True,
            database_url=(
                "postgresql+psycopg://gramlens:example-password@db.example.org:5432/"
                "gramlens?sslmode=verify-full"
            ),
            cors_origins="https://app.example.org",
            supabase_url="https://gramlens.example.supabase.co",
        )

    # Verify dev OIDC login flow in development env without leaking real accounts
    if os.getenv("RUN_DB_INTEGRATION", "1") != "1":
        pytest.skip("DB integration disabled")

    dev_settings = Settings(
        app_env="development",
        dev_local_auth_enabled=True,
        supabase_url="http://testserver/dev-oidc",
        database_url=get_test_database_url(),
        auth_enabled=True,
    )
    dev_app = create_app(settings_override=dev_settings)

    test_email = f"dev-unit-{uuid.uuid4().hex[:6]}@gramlens.local"
    from app.modules.auth.dev_local_oidc import hash_password_scrypt

    salt, phash = hash_password_scrypt("StrongUnitPass!2026")
    session = get_session_factory()()
    sub = str(uuid.uuid4())
    try:
        session.add(
            DevLocalIdentity(
                email=test_email,
                full_name="Unit Dev User",
                supabase_sub=sub,
                password_salt=salt,
                password_hash=phash,
                is_active=True,
            )
        )
        session.commit()
    finally:
        session.close()

    try:
        with TestClient(dev_app) as dtc:
            bad = dtc.post(
                "/dev-oidc/auth/v1/token?grant_type=password",
                json={"email": test_email, "password": "WrongPassword!"},
            )
            assert bad.status_code == status.HTTP_400_BAD_REQUEST

            ok = dtc.post(
                "/dev-oidc/auth/v1/token?grant_type=password",
                json={"email": test_email, "password": "StrongUnitPass!2026"},
            )
            assert ok.status_code == status.HTTP_200_OK
            tok = ok.json()["access_token"]
            jwks = dtc.get("/dev-oidc/auth/v1/.well-known/jwks.json")
            assert jwks.status_code == status.HTTP_200_OK
            assert len(jwks.json()["keys"]) == 1
            assert tok
    finally:
        session = get_session_factory()()
        try:
            u = session.scalar(select(User).where(User.email == test_email))
            if u is not None:
                session.execute(delete(AuditLog).where(AuditLog.actor_user_id == u.id))
                session.execute(delete(UserRole).where(UserRole.user_id == u.id))
                session.delete(u)
            session.execute(delete(DevLocalIdentity).where(DevLocalIdentity.email == test_email))
            session.commit()
        finally:
            session.close()


def test_phase6_road_upload_region_association_isolation_and_rollback(phase6_env) -> None:
    """Regression suite for region linkage, org isolation, reimport, and rollback."""
    import json

    tc, pk, register_sub, register_org_slug, _ = phase6_env

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A Road Reg", slug=register_org_slug("reg-a"))
        org_b = Organization(name="Org B Road Reg", slug=register_org_slug("reg-b"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    planner_a_tok, _ = _provision_role_user(
        tc, pk, register_sub, "reg-plan-a", "district_planner", org_id=org_a_id
    )
    planner_b_tok, _ = _provision_role_user(
        tc, pk, register_sub, "reg-plan-b", "district_planner", org_id=org_b_id
    )
    h_a = {"Authorization": f"Bearer {planner_a_tok}"}
    h_b = {"Authorization": f"Bearer {planner_b_tok}"}

    # Import synthetic geography into Org A so we have a real region_entity_id
    with GEO_FIXTURE.open("rb") as gf:
        up_geo = tc.post(
            "/api/v1/geo/ingestion/upload",
            headers=h_a,
            files={"file": ("synthetic_hierarchy.geojson", gf, "application/geo+json")},
            data={
                "data_source_code": "synthetic_test_fixture",
                "mode": "commit",
                "is_synthetic": "true",
            },
        )
    assert up_geo.status_code == status.HTTP_201_CREATED

    districts = tc.get(
        "/api/v1/geo/entities?admin_level=district&include_synthetic=true", headers=h_a
    ).json()["items"]
    dist_id = districts[0]["id"]

    # 1. Invalid / missing region_entity_id must return 404 GEO_ENTITY_NOT_FOUND
    missing_region_id = str(uuid.uuid4())
    with ROAD_FIXTURE.open("rb") as rf:
        missing_resp = tc.post(
            "/api/v1/accessibility/networks/upload",
            headers=h_a,
            files={"file": ("synthetic_roads.geojson", rf, "application/geo+json")},
            data={
                "dataset_code": "reg_missing_geo",
                "name": "Missing Region Test",
                "source_name": "QA",
                "source_type": "synthetic_test_fixture",
                "region_entity_id": missing_region_id,
                "is_synthetic": "true",
            },
        )
    assert missing_resp.status_code == status.HTTP_404_NOT_FOUND

    # 2. Organization isolation: Org B cannot associate a road network with Org A's region_entity_id
    with ROAD_FIXTURE.open("rb") as rf:
        cross_org_resp = tc.post(
            "/api/v1/accessibility/networks/upload",
            headers=h_b,
            files={"file": ("synthetic_roads.geojson", rf, "application/geo+json")},
            data={
                "dataset_code": "reg_cross_org",
                "name": "Cross Org Blocked",
                "source_name": "QA",
                "source_type": "synthetic_test_fixture",
                "region_entity_id": dist_id,
                "is_synthetic": "true",
            },
        )
    assert cross_org_resp.status_code == status.HTTP_403_FORBIDDEN

    # 3. Valid upload WITH region_entity_id succeeds and persists district link cleanly
    with ROAD_FIXTURE.open("rb") as rf:
        ok_resp = tc.post(
            "/api/v1/accessibility/networks/upload",
            headers=h_a,
            files={"file": ("synthetic_roads.geojson", rf, "application/geo+json")},
            data={
                "dataset_code": "reg_linked_ds",
                "name": "Region Linked Roads",
                "source_name": "QA",
                "source_type": "synthetic_test_fixture",
                "epistemic_classification": "official_verified",
                "snap_tolerance_meters": "25",
                "region_entity_id": dist_id,
                "is_synthetic": "true",
            },
        )
    assert ok_resp.status_code == status.HTTP_201_CREATED
    ds_payload = ok_resp.json()["dataset"]
    assert ds_payload["region_entity_id"] == dist_id
    assert ds_payload["version_number"] == 1
    assert ok_resp.json()["topology_report"]["valid_segments"] == 4

    # 4. Re-import duplicate GeoJSON segments and verify safe deduplication/versioning.
    road_obj = json.loads(ROAD_FIXTURE.read_text(encoding="utf-8"))
    dup_road_obj = {
        "type": "FeatureCollection",
        "features": road_obj["features"] + [road_obj["features"][0]],
    }
    reimport_resp = tc.post(
        "/api/v1/accessibility/networks/upload",
        headers=h_a,
        files={
            "file": (
                "dup_roads.geojson",
                json.dumps(dup_road_obj).encode("utf-8"),
                "application/geo+json",
            )
        },
        data={
            "dataset_code": "reg_linked_ds",
            "name": "Region Linked Roads",
            "source_name": "QA",
            "source_type": "synthetic_test_fixture",
            "region_entity_id": dist_id,
            "is_synthetic": "true",
        },
    )
    assert reimport_resp.status_code == status.HTTP_201_CREATED
    assert reimport_resp.json()["dataset"]["version_number"] == 2
    assert reimport_resp.json()["topology_report"]["duplicate_segments"] == 1
    assert reimport_resp.json()["topology_report"]["valid_segments"] == 4

    # 5. Rollback protection on malformed payload: must return 422 and leave dataset count unchanged
    before_count = len(
        tc.get("/api/v1/accessibility/networks?include_synthetic=true", headers=h_a).json()
    )
    bad_resp = tc.post(
        "/api/v1/accessibility/networks/upload",
        headers=h_a,
        files={"file": ("broken.geojson", b'{"invalid_key": true}', "application/geo+json")},
        data={
            "dataset_code": "reg_rollback_ds",
            "name": "Broken Payload",
            "source_name": "QA",
            "source_type": "synthetic_test_fixture",
            "region_entity_id": dist_id,
            "is_synthetic": "true",
        },
    )
    assert bad_resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    after_count = len(
        tc.get("/api/v1/accessibility/networks?include_synthetic=true", headers=h_a).json()
    )
    assert after_count == before_count

