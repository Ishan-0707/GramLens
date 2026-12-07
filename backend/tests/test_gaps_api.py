"""Integration tests for Phase 7 Gap Detection, Regional Rollups, Provenance & RBAC."""

import os
import time
import uuid
from pathlib import Path

import httpx
import jwt
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.accessibility import AccessibilityAnalysisRun, RoadNetworkDataset
from app.models.assessment import FacilityAssessment, PopulationObservation
from app.models.auth import AuditLog, Organization, User, UserRole
from app.models.gaps import GapAnalysisRun, GapMethodologyVersion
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
def phase7_env():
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
        sub = f"p7-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"p7-{prefix}-{uuid.uuid4().hex[:8]}"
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
            session.execute(delete(GapAnalysisRun).where(GapAnalysisRun.organization_id.in_(org_ids)))
            session.execute(
                delete(AccessibilityAnalysisRun).where(
                    AccessibilityAnalysisRun.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(RoadNetworkDataset).where(RoadNetworkDataset.organization_id.in_(org_ids))
            )
            session.execute(
                delete(FacilityAssessment).where(FacilityAssessment.organization_id.in_(org_ids))
            )
            session.execute(
                delete(PopulationObservation).where(
                    PopulationObservation.organization_id.in_(org_ids)
                )
            )
            session.execute(delete(Facility).where(Facility.organization_id.in_(org_ids)))
            session.execute(
                delete(GeographicEntity).where(GeographicEntity.organization_id.in_(org_ids))
            )
            session.execute(
                delete(GeoIngestionBatch).where(GeoIngestionBatch.organization_id.in_(org_ids))
            )
        if created_meth_codes:
            session.execute(
                delete(GapMethodologyVersion).where(
                    GapMethodologyVersion.version_code.in_(created_meth_codes)
                )
            )
        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(delete(UserRole).where(UserRole.user_id.in_(user_ids)))
            session.execute(delete(User).where(User.id.in_(user_ids)))
        if org_ids:
            session.execute(delete(Organization).where(Organization.id.in_(org_ids)))
        session.commit()
    finally:
        session.close()


def test_phase7_gap_detection_rbac_provenance_regional_rollups_and_scope(phase7_env) -> None:
    tc, pk, register_sub, register_org_slug, created_meth_codes = phase7_env

    assert tc.get("/api/v1/gaps/dashboard").status_code == status.HTTP_401_UNAUTHORIZED

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A P7", slug=register_org_slug("org-a"))
        org_b = Organization(name="Org B P7", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    viewer_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p7-viewer", "viewer", org_id=org_a_id
    )
    planner_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p7-planner", "district_planner", org_id=org_a_id
    )
    other_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p7-other", "district_planner", org_id=org_b_id
    )

    h_view = {"Authorization": f"Bearer {viewer_tok}"}
    h_plan = {"Authorization": f"Bearer {planner_tok}"}
    h_other = {"Authorization": f"Bearer {other_tok}"}

    # Viewer can read dashboard & methodologies, blocked on analyze / methodology create
    dash = tc.get("/api/v1/gaps/dashboard", headers=h_view)
    assert dash.status_code == status.HTTP_200_OK
    assert dash.json()["khordha_status"]["zero_fabricated_data_policy"] == "enforced"

    assert (
        tc.post("/api/v1/gaps/runs", headers=h_view, json={"include_synthetic": True}).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.post(
            "/api/v1/gaps/methodology/versions",
            headers=h_view,
            json={"version_code": "deny-v1", "name": "Denied"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Import synthetic geography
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

    # Create a temporarily non-operational health facility with poor condition in Village East
    fac_resp = tc.post(
        "/api/v1/infrastructure/facilities",
        headers=h_plan,
        json={
            "facility_name": "P7 Health Sub Centre",
            "category_id": health_cat["id"],
            "facility_type_id": health_type["id"],
            "geographic_entity_id": v_east["id"],
            "latitude": 20.042,
            "longitude": 78.042,
            "operational_status": "temporarily_non_operational",
            "physical_condition": "poor",
            "source_type": "synthetic_test_fixture",
            "source_name": "P7 QA",
            "epistemic_classification": "field_surveyed",
            "is_synthetic": True,
            "capacity_metrics": [
                {"metric_key": "beds", "metric_label": "Beds", "numeric_value": 1, "unit": "beds"}
            ],
        },
    )
    assert fac_resp.status_code == status.HTTP_201_CREATED

    # Record verified population for East; leave Unmapped missing
    assert (
        tc.post(
            "/api/v1/assessments/population",
            headers=h_plan,
            json={
                "geographic_entity_id": v_east["id"],
                "reference_year": 2025,
                "measurement_definition": "QA Resident Count",
                "total_population": 8000,
                "source_name": "District Survey 2025",
                "source_type": "district_survey",
                "epistemic_classification": "field_surveyed",
                "is_synthetic": True,
            },
        ).status_code
        == status.HTTP_201_CREATED
    )

    # Import roads & run accessibility analysis first
    with ROAD_FIXTURE.open("rb") as rf:
        up_road = tc.post(
            "/api/v1/accessibility/networks/upload",
            headers=h_plan,
            files={"file": ("synthetic_roads.geojson", rf, "application/geo+json")},
            data={
                "dataset_code": "p7_syn_roads",
                "name": "P7 Roads",
                "source_name": "QA",
                "source_type": "synthetic_test_fixture",
                "is_synthetic": "true",
            },
        )
    assert up_road.status_code == status.HTTP_201_CREATED

    # Run Phase 7 Gap Detection across all categories
    run_resp = tc.post(
        "/api/v1/gaps/runs",
        headers=h_plan,
        json={"include_synthetic": True},
    )
    assert run_resp.status_code == status.HTTP_201_CREATED
    run_json = run_resp.json()
    run_id = run_json["id"]

    # Healthcare in East should detect multi-factor gap; Drinking Water (no inventory anywhere)
    # must report insufficient_data rather than confirmed absence!
    v_gaps = run_json["village_gaps"]
    east_health = next(
        g
        for g in v_gaps
        if g["village_id"] == v_east["id"] and g["facility_category_code"] == "healthcare"
    )
    assert east_health["finding_status"] in {"confirmed_gap", "suspected_gap"}
    assert east_health["gap_type"] in {
        "multi_factor_deficit",
        "non_operational_facility",
        "poor_condition",
    }
    assert "9_classification_reason" in east_health["explainability"]

    east_water = next(
        g
        for g in v_gaps
        if g["village_id"] == v_east["id"] and g["facility_category_code"] == "drinking_water"
    )
    assert east_water["finding_status"] == "insufficient_data"
    assert east_water["severity_score"] is None

    unmapped_water = next(
        g
        for g in v_gaps
        if g["village_id"] == v_unmapped["id"] and g["facility_category_code"] == "drinking_water"
    )
    assert unmapped_water["finding_status"] == "insufficient_data"

    # Regional summaries must explicitly surface incomplete village count
    assert len(run_json["regional_summaries"]) >= 1
    assert any(
        rs["villages_with_incomplete_data_count"] >= 1 for rs in run_json["regional_summaries"]
    )

    # MapLibre GeoJSON features + filtered listing + village history
    feat_resp = tc.get("/api/v1/gaps/features?include_synthetic=true", headers=h_view)
    assert feat_resp.status_code == status.HTTP_200_OK
    assert feat_resp.json()["type"] == "FeatureCollection"
    assert len(feat_resp.json()["features"]) >= 2

    hist_resp = tc.get(
        f"/api/v1/gaps/villages/{v_east['id']}?include_synthetic=true", headers=h_view
    )
    assert hist_resp.status_code == status.HTTP_200_OK
    assert len(hist_resp.json()) >= 1

    # Custom methodology clone by planner
    m_code = f"v1.1-p7-{uuid.uuid4().hex[:6]}"
    created_meth_codes.append(m_code)
    m_resp = tc.post(
        "/api/v1/gaps/methodology/versions",
        headers=h_plan,
        json={
            "version_code": m_code,
            "name": "Khordha Custom Threshold",
            "terrain_profile": "plain",
            "category_norms_override": {"healthcare": {"max_travel_time_minutes": 25.0}},
        },
    )
    assert m_resp.status_code == status.HTTP_201_CREATED

    # Cross-org isolation on run retrieval & regional summaries
    assert (
        tc.get(f"/api/v1/gaps/runs/{run_id}", headers=h_other).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Global Platform Owner (organization_id=None) running Phase 6/7 for an org-scoped region
    # must inherit the target region's organization_id rather than storing NULL (cross-tenant leak).
    owner_init_tok, owner_uid = _provision_role_user(
        tc, pk, register_sub, "p7-owner", "super_admin", org_id=None
    )
    assert owner_init_tok
    session = get_session_factory()()
    try:
        owner_user = session.get(User, owner_uid)
        assert owner_user is not None
        owner_sub = owner_user.supabase_user_id
    finally:
        session.close()
    now_ts = int(time.time())
    owner_aal2_tok = jwt.encode(
        {
            "sub": owner_sub,
            "email": f"{owner_sub}@gramlens.test",
            "iss": "https://phase4-test.supabase.co/auth/v1",
            "aud": "authenticated",
            "iat": now_ts - 10,
            "exp": now_ts + 3600,
            "aal": "aal2",
        },
        pk,
        algorithm="RS256",
        headers={"kid": "phase2-test-key"},
    )
    h_owner = {"Authorization": f"Bearer {owner_aal2_tok}"}

    acc_owner = tc.post(
        "/api/v1/accessibility/runs",
        headers=h_owner,
        json={
            "region_entity_id": v_east["id"],
            "dataset_id": up_road.json()["dataset"]["id"],
            "facility_category_code": "healthcare",
            "include_synthetic": True,
        },
    )
    assert acc_owner.status_code == status.HTTP_201_CREATED, acc_owner.text
    acc_owner_id = acc_owner.json()["id"]
    assert acc_owner.json()["organization_id"] == str(org_a_id)
    assert (
        tc.get(f"/api/v1/accessibility/runs/{acc_owner_id}", headers=h_other).status_code
        == status.HTTP_403_FORBIDDEN
    )

    gap_owner = tc.post(
        "/api/v1/gaps/runs",
        headers=h_owner,
        json={
            "region_entity_id": v_east["id"],
            "accessibility_run_id": acc_owner_id,
            "include_synthetic": True,
        },
    )
    assert gap_owner.status_code == status.HTTP_201_CREATED, gap_owner.text
    gap_owner_id = gap_owner.json()["id"]
    assert gap_owner.json()["organization_id"] == str(org_a_id)
    assert (
        tc.get(f"/api/v1/gaps/runs/{gap_owner_id}", headers=h_other).status_code
        == status.HTTP_403_FORBIDDEN
    )
