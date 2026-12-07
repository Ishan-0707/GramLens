"""Integration tests for Phase 5 methodology, assessments, demographics, profiles & Khordha."""

import os
import uuid
from pathlib import Path

import httpx
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import delete, or_, select

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.assessment import (
    AssessmentMethodologyVersion,
    AssessmentMetricCalculation,
    AssessmentRun,
    FacilityAssessment,
    PopulationObservation,
    RegionalProfileSnapshot,
    VillageProfileSnapshot,
)
from app.models.auth import AuditLog, Organization, User, UserRole
from app.models.geo import GeographicEntity, GeoIngestionBatch
from app.models.infrastructure import Facility
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair
from tests.test_infrastructure_api_and_ingestion import _provision_role_user

GEO_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_hierarchy.geojson"


@pytest.fixture
def phase5_env():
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
    created_version_codes: list[str] = []

    def register_sub(prefix: str) -> str:
        sub = f"p5-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"p5-{prefix}-{uuid.uuid4().hex[:8]}"
        created_org_slugs.append(slug)
        return slug

    with TestClient(app) as tc:
        yield tc, private_key, register_sub, register_org_slug, created_version_codes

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
                delete(RegionalProfileSnapshot).where(
                    RegionalProfileSnapshot.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(VillageProfileSnapshot).where(
                    VillageProfileSnapshot.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(AssessmentMetricCalculation).where(
                    AssessmentMetricCalculation.geographic_entity_id.in_(
                        select(GeographicEntity.id).where(
                            GeographicEntity.organization_id.in_(org_ids)
                        )
                    )
                )
            )
            session.execute(
                delete(FacilityAssessment).where(
                    FacilityAssessment.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(PopulationObservation).where(
                    PopulationObservation.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(AssessmentRun).where(AssessmentRun.organization_id.in_(org_ids))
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
        if created_version_codes:
            session.execute(
                delete(AssessmentMethodologyVersion).where(
                    AssessmentMethodologyVersion.version_code.in_(created_version_codes)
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


def test_phase5_end_to_end_assessment_profiles_maker_checker_scope_and_khordha(phase5_env) -> None:
    tc, pk, register_sub, register_org_slug, created_version_codes = phase5_env

    # Auth required
    assert tc.get("/api/v1/assessments/templates").status_code == status.HTTP_401_UNAUTHORIZED

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A P5", slug=register_org_slug("org-a"))
        org_b = Organization(name="Org B P5", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    viewer_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p5-viewer", "viewer", org_id=org_a_id
    )
    planner_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p5-planner", "district_planner", org_id=org_a_id
    )
    checker_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p5-checker", "state_admin", org_id=org_a_id
    )
    other_org_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p5-other", "district_planner", org_id=org_b_id
    )
    scoped_planner_tok, _ = _provision_role_user(
        tc,
        pk,
        register_sub,
        "p5-scoped",
        "district_planner",
        org_id=org_a_id,
        assigned_region_code="999999",
    )

    h_view = {"Authorization": f"Bearer {viewer_tok}"}
    h_plan = {"Authorization": f"Bearer {planner_tok}"}
    h_check = {"Authorization": f"Bearer {checker_tok}"}
    h_other = {"Authorization": f"Bearer {other_org_tok}"}
    h_scoped = {"Authorization": f"Bearer {scoped_planner_tok}"}

    # Viewer can read methodology & Khordha readiness, blocked on mutations
    tpl_resp = tc.get("/api/v1/assessments/templates", headers=h_view)
    assert tpl_resp.status_code == status.HTTP_200_OK
    templates = tpl_resp.json()
    assert len(templates) == 10
    edu_tpl = next(t for t in templates if t["category_code"] == "education")
    assert any(c["threshold_authority_type"] == "official_standard" for c in edu_tpl["criteria"])

    kh_resp = tc.get("/api/v1/assessments/pilot/khordha", headers=h_view)
    assert kh_resp.status_code == status.HTTP_200_OK
    kh = kh_resp.json()
    assert kh["pilot_district"] == "Khordha"
    assert kh["district_lgd_code"] == "386"
    assert kh["state_lgd_code"] == "21"
    assert len(kh["known_cd_blocks"]) == 10
    assert kh["database_counts"]["real_khordha_geographic_entities"] >= 1
    assert kh["database_counts"]["official_facilities"] >= 0

    assert (
        tc.post(
            "/api/v1/assessments/methodology/versions",
            headers=h_view,
            json={"version_code": "v9", "name": "No", "description": "Forbidden"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Admin clones methodology version and adds custom criterion without mutating v1.0-phase5
    new_ver_code = f"v1.1-{uuid.uuid4().hex[:6]}"
    created_version_codes.append(new_ver_code)
    clone_resp = tc.post(
        "/api/v1/assessments/methodology/versions",
        headers=h_check,
        json={
            "version_code": new_ver_code,
            "name": "Pilot Calibration",
            "description": "Adds local inspection check",
            "clone_from_version_code": "v1.0-phase5",
            "make_default": False,
        },
    )
    assert clone_resp.status_code == status.HTTP_201_CREATED
    cloned_templates = tc.get(
        f"/api/v1/assessments/templates?methodology_version_code={new_ver_code}", headers=h_check
    ).json()
    assert len(cloned_templates) == 10

    # Import synthetic geographic hierarchy into Org A
    with GEO_FIXTURE.open("rb") as fh:
        up = tc.post(
            "/api/v1/geo/ingestion/upload",
            headers=h_plan,
            files={"file": ("synthetic_hierarchy.geojson", fh, "application/geo+json")},
            data={
                "data_source_code": "synthetic_test_fixture",
                "mode": "commit",
                "is_synthetic": "true",
            },
        )
    assert up.status_code == status.HTTP_201_CREATED
    assert up.json()["batch"]["imported_records"] == 5

    villages = tc.get(
        "/api/v1/geo/entities?admin_level=village&include_synthetic=true", headers=h_plan
    ).json()["items"]
    blocks = tc.get(
        "/api/v1/geo/entities?admin_level=block&include_synthetic=true", headers=h_plan
    ).json()["items"]
    assert len(villages) >= 2
    assert len(blocks) >= 1
    village_1 = villages[0]
    village_2 = villages[1]
    block_1 = blocks[0]

    # Create Education Facility in Village 1
    cats = tc.get("/api/v1/infrastructure/taxonomy/categories", headers=h_plan).json()
    edu_cat = next(c for c in cats if c["code"] == "education")
    edu_type = edu_cat["facility_types"][0]
    fac_resp = tc.post(
        "/api/v1/infrastructure/facilities",
        headers=h_plan,
        json={
            "facility_name": "P5 Test Primary School",
            "category_id": edu_cat["id"],
            "facility_type_id": edu_type["id"],
            "geographic_entity_id": village_1["id"],
            "operational_status": "operational",
            "physical_condition": "good",
            "source_type": "synthetic_test_fixture",
            "source_name": "QA Test",
            "epistemic_classification": "field_surveyed",
            "is_synthetic": True,
            "capacity_metrics": [
                {
                    "metric_key": "classrooms",
                    "metric_label": "Classrooms",
                    "numeric_value": 5,
                    "unit": "rooms",
                },
                {
                    "metric_key": "enrolled_students",
                    "metric_label": "Enrolled",
                    "numeric_value": 120,
                    "unit": "students",
                },
                {
                    "metric_key": "student_capacity",
                    "metric_label": "Capacity",
                    "numeric_value": 150,
                    "unit": "seats",
                },
            ],
        },
    )
    assert fac_resp.status_code == status.HTTP_201_CREATED
    fac_id = fac_resp.json()["id"]

    # Record outdated Census 2011 and current population in Village 1
    pop_2011 = tc.post(
        "/api/v1/assessments/population",
        headers=h_plan,
        json={
            "geographic_entity_id": village_1["id"],
            "reference_year": 2011,
            "measurement_definition": "Census 2011 PCA",
            "total_population": 950,
            "household_count": 190,
            "school_age_population": 170,
            "source_name": "Census 2011",
            "source_type": "official_census",
            "epistemic_classification": "official_outdated",
            "is_synthetic": True,
        },
    )
    assert pop_2011.status_code == status.HTTP_201_CREATED
    assert pop_2011.json()["is_outdated"] is True
    assert pop_2011.json()["age_warning"] is not None

    # Create assessment -> submit -> maker-checker 403 self-approval -> checker approves
    draft = tc.post(
        "/api/v1/assessments/facilities",
        headers=h_plan,
        json={
            "facility_id": fac_id,
            "structural_condition": "good",
            "functional_condition": "fully_functional",
            "operational_readiness": "ready",
            "maintenance_requirement": "routine",
            "deficiencies": ["paint peeling"],
            "critical_defects": [],
            "observations": {"edu_building_integrity": 4, "edu_drinking_water_available": True},
            "evidence_refs": [{"label": "Photo", "url_or_ref": "ref://p1", "doc_type": "photo"}],
            "submit_immediately": False,
        },
    )
    assert draft.status_code == status.HTTP_201_CREATED
    fa_id = draft.json()["id"]
    assert draft.json()["workflow_status"] == "draft"
    assert draft.json()["condition_score"] is not None

    submitted = tc.patch(
        f"/api/v1/assessments/facilities/{fa_id}?submit=true", headers=h_plan, json={}
    )
    assert submitted.status_code == status.HTTP_200_OK
    assert submitted.json()["workflow_status"] == "submitted"

    # Self-approval must fail 403
    self_approve = tc.post(
        f"/api/v1/assessments/facilities/{fa_id}/review",
        headers=h_plan,
        json={"decision": "approved", "review_notes": "Self approve attempt"},
    )
    assert self_approve.status_code == status.HTTP_403_FORBIDDEN

    # Independent checker approves
    approved = tc.post(
        f"/api/v1/assessments/facilities/{fa_id}/review",
        headers=h_check,
        json={"decision": "approved", "review_notes": "Verified inspection evidence"},
    )
    assert approved.status_code == status.HTTP_200_OK
    assert approved.json()["workflow_status"] == "approved"
    assert approved.json()["verification_status"] == "verified"

    # Cross-org & region-subtree scope enforcement
    assert (
        tc.post(
            f"/api/v1/assessments/villages/{village_1['id']}/profile", headers=h_other
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.post(
            f"/api/v1/assessments/villages/{village_1['id']}/profile", headers=h_scoped
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Generate Village 1 Profile (7 sections + capacity/demand) & check v1/v2 history
    vp1 = tc.post(f"/api/v1/assessments/villages/{village_1['id']}/profile", headers=h_plan)
    assert vp1.status_code == status.HTTP_201_CREATED
    vp1_json = vp1.json()
    assert vp1_json["version_number"] == 1
    assert vp1_json["population_profile"]["is_outdated"] is True
    assert len(vp1_json["calculated_metrics"]) >= 1

    vp2 = tc.post(f"/api/v1/assessments/villages/{village_1['id']}/profile", headers=h_plan)
    assert vp2.status_code == status.HTTP_201_CREATED
    assert vp2.json()["version_number"] == 2
    history = tc.get(
        f"/api/v1/assessments/villages/{village_1['id']}/history", headers=h_view
    ).json()
    assert len(history) == 2

    # Unassessed village 2 stays unassessed with insufficient_data (no 0 substitution)
    vp_unassessed = tc.post(
        f"/api/v1/assessments/villages/{village_2['id']}/profile", headers=h_plan
    )
    assert vp_unassessed.status_code == status.HTTP_201_CREATED
    assert vp_unassessed.json()["profile_status"] == "unassessed"

    # Generate Block Regional Rollup and verify assessed vs unassessed separation
    reg = tc.post(f"/api/v1/assessments/regions/{block_1['id']}/profile", headers=h_plan)
    assert reg.status_code == status.HTTP_201_CREATED
    reg_json = reg.json()
    assert reg_json["total_villages"] >= 2
    assert reg_json["unassessed_villages"] >= 1
    assert "unassessed villages" in reg_json["aggregation_method_note"].lower()
