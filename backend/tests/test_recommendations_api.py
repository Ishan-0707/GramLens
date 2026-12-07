"""Integration tests for Phase 8 Development Recommendations & Impact Simulation APIs."""

import os
import uuid
from pathlib import Path

import httpx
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
from app.models.gaps import GapAnalysisRun
from app.models.geo import GeographicEntity, GeoIngestionBatch
from app.models.infrastructure import Facility
from app.models.recommendations import (
    ImpactSimulationScenario,
    RecommendationMethodologyVersion,
    RecommendationRun,
)
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair
from tests.test_infrastructure_api_and_ingestion import _provision_role_user

GEO_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_hierarchy.geojson"
ROAD_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_roads.geojson"


@pytest.fixture
def phase8_env():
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
        sub = f"p8-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"p8-{prefix}-{uuid.uuid4().hex[:8]}"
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
                delete(ImpactSimulationScenario).where(
                    ImpactSimulationScenario.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(RecommendationRun).where(RecommendationRun.organization_id.in_(org_ids))
            )
            session.execute(
                delete(GapAnalysisRun).where(GapAnalysisRun.organization_id.in_(org_ids))
            )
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
        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(delete(UserRole).where(UserRole.user_id.in_(user_ids)))
            session.execute(delete(User).where(User.id.in_(user_ids)))
        if org_ids:
            session.execute(delete(Organization).where(Organization.id.in_(org_ids)))
        if created_meth_codes:
            session.execute(
                delete(RecommendationMethodologyVersion).where(
                    RecommendationMethodologyVersion.version_code.in_(created_meth_codes)
                )
            )
        session.commit()
    finally:
        session.close()


def test_recommendations_simulation_comparison_rbac_and_non_fabrication(phase8_env) -> None:
    tc, pk, register_sub, register_org_slug, created_meth_codes = phase8_env

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A P8", slug=register_org_slug("org-a"))
        org_b = Organization(name="Org B P8", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    planner_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p8-planner", "district_planner", org_id=org_a_id
    )
    viewer_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p8-viewer", "viewer", org_id=org_a_id
    )
    other_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p8-other", "district_planner", org_id=org_b_id
    )
    planner_headers = {"Authorization": f"Bearer {planner_tok}"}
    viewer_headers = {"Authorization": f"Bearer {viewer_tok}"}
    other_headers = {"Authorization": f"Bearer {other_tok}"}

    # 1. Seed synthetic geographic hierarchy, facilities, population & road network
    with GEO_FIXTURE.open("rb") as gf:
        geo_res = tc.post(
            "/api/v1/geo/ingestion/upload",
            files={"file": ("synthetic_hierarchy.geojson", gf, "application/geo+json")},
            data={
                "data_source_code": "synthetic_test_fixture",
                "mode": "commit",
                "is_synthetic": "true",
            },
            headers=planner_headers,
        )
    assert geo_res.status_code == status.HTTP_201_CREATED

    villages_res = tc.get(
        "/api/v1/geo/entities?admin_level=village&include_synthetic=true&page_size=50",
        headers=planner_headers,
    )
    assert villages_res.status_code == status.HTTP_200_OK
    villages = villages_res.json()["items"]
    assert len(villages) >= 2
    v1_id = villages[0]["id"]
    v2_id = villages[1]["id"]

    # Add population observations for v1 & v2
    for idx, vid in enumerate([v1_id, v2_id]):
        pop_res = tc.post(
            "/api/v1/assessments/population",
            json={
                "geographic_entity_id": vid,
                "reference_year": 2026,
                "measurement_definition": "QA Resident Count",
                "total_population": 3600 + idx * 1200,
                "household_count": 780 + idx * 240,
                "school_age_population": 620 + idx * 180,
                "source_name": "District Survey 2026",
                "source_type": "district_survey",
                "epistemic_classification": "estimated",
                "is_synthetic": True,
            },
            headers=planner_headers,
        )
        assert pop_res.status_code == status.HTTP_201_CREATED

    cats = tc.get("/api/v1/infrastructure/taxonomy/categories", headers=planner_headers).json()
    health_cat = next(c for c in cats if c["code"] == "healthcare")
    health_type = health_cat["facility_types"][0]
    edu_cat = next(c for c in cats if c["code"] == "education")
    edu_type = edu_cat["facility_types"][0]

    # Create a temporarily non-operational healthcare facility at v1
    fac_res = tc.post(
        "/api/v1/infrastructure/facilities",
        json={
            "facility_name": "Phase8 NonOp Health Sub-Centre",
            "category_id": health_cat["id"],
            "facility_type_id": health_type["id"],
            "geographic_entity_id": v1_id,
            "operational_status": "temporarily_non_operational",
            "physical_condition": "poor",
            "longitude": 78.042,
            "latitude": 20.042,
            "source_type": "synthetic_test_fixture",
            "source_name": "P8 QA",
            "epistemic_classification": "field_surveyed",
            "capacity_metrics": [
                {"metric_key": "beds", "metric_label": "Beds", "numeric_value": 4, "unit": "beds"}
            ],
            "is_synthetic": True,
        },
        headers=planner_headers,
    )
    assert fac_res.status_code == status.HTTP_201_CREATED

    # Create a poor-condition education facility at v2
    edu_fac_res = tc.post(
        "/api/v1/infrastructure/facilities",
        json={
            "facility_name": "Phase8 Dilapidated Primary School",
            "category_id": edu_cat["id"],
            "facility_type_id": edu_type["id"],
            "geographic_entity_id": v2_id,
            "operational_status": "operational",
            "physical_condition": "poor",
            "longitude": 78.020,
            "latitude": 20.020,
            "source_type": "synthetic_test_fixture",
            "source_name": "P8 QA",
            "epistemic_classification": "field_surveyed",
            "capacity_metrics": [
                {
                    "metric_key": "enrolment_capacity",
                    "metric_label": "Enrolment Capacity",
                    "numeric_value": 120,
                    "unit": "students",
                }
            ],
            "is_synthetic": True,
        },
        headers=planner_headers,
    )
    assert edu_fac_res.status_code == status.HTTP_201_CREATED

    # Road network & accessibility run
    with ROAD_FIXTURE.open("rb") as rf:
        road_res = tc.post(
            "/api/v1/accessibility/networks/upload",
            data={
                "dataset_code": f"p8-net-{uuid.uuid4().hex[:6]}",
                "name": "Phase8 Test Road Network",
                "source_name": "Synthetic Fixture",
                "source_type": "synthetic_test_fixture",
                "epistemic_classification": "estimated",
                "is_synthetic": "true",
            },
            files={"file": ("synthetic_roads.geojson", rf, "application/geo+json")},
            headers=planner_headers,
        )
    assert road_res.status_code == status.HTTP_201_CREATED
    net_id = road_res.json()["dataset"]["id"]

    acc_res = tc.post(
        "/api/v1/accessibility/runs",
        json={
            "network_dataset_id": net_id,
            "facility_category_code": "healthcare",
            "include_synthetic": True,
        },
        headers=planner_headers,
    )
    assert acc_res.status_code == status.HTTP_201_CREATED
    acc_run_id = acc_res.json()["id"]

    # 2. Execute Phase 7 Gap Detection Run across all categories
    gap_res = tc.post(
        "/api/v1/gaps/runs",
        json={
            "accessibility_run_id": acc_run_id,
            "include_synthetic": True,
        },
        headers=planner_headers,
    )
    assert gap_res.status_code == status.HTTP_201_CREATED
    gap_run_id = gap_res.json()["id"]

    # 3. RBAC check: viewer forbidden from generating recommendations or creating simulations
    v_gen = tc.post(
        "/api/v1/recommendations/runs",
        json={"gap_run_id": gap_run_id},
        headers=viewer_headers,
    )
    assert v_gen.status_code == status.HTTP_403_FORBIDDEN

    # 4. Generate Recommendations using baseline methodology (cost_status=insufficient_data)
    rec_run_res = tc.post(
        "/api/v1/recommendations/runs",
        json={"gap_run_id": gap_run_id, "include_alternatives": True},
        headers=planner_headers,
    )
    assert rec_run_res.status_code == status.HTTP_201_CREATED
    rec_payload = rec_run_res.json()
    rec_run_id = rec_payload["run"]["id"]
    recs = rec_payload["recommendations"]
    assert len(recs) >= 2
    assert all(r["cost_status"] == "insufficient_data" for r in recs)
    assert all(r["indicative_cost_inr"] is None for r in recs)

    # Check single item traceability & GeoJSON proposed overlay
    item_detail = tc.get(
        f"/api/v1/recommendations/items/{recs[0]['id']}",
        headers=viewer_headers,
    )
    assert item_detail.status_code == status.HTTP_200_OK
    assert "5_why_selected_vs_alternatives" in item_detail.json()["traceability_json"]

    geojson_res = tc.get(
        f"/api/v1/recommendations/runs/{rec_run_id}/geojson",
        headers=viewer_headers,
    )
    assert geojson_res.status_code == status.HTTP_200_OK
    assert geojson_res.json()["is_proposed_simulated"] is True

    # Cross-org denial
    cross_res = tc.get(f"/api/v1/recommendations/runs/{rec_run_id}", headers=other_headers)
    assert cross_res.status_code == status.HTTP_403_FORBIDDEN

    # 5. Create custom methodology with verified cost norms and re-run
    meth_code = f"p8-cost-{uuid.uuid4().hex[:6]}"
    created_meth_codes.append(meth_code)
    costed_meth_res = tc.post(
        "/api/v1/recommendations/methodology/versions",
        json={
            "version_code": meth_code,
            "name": "Khordha Verified SOR Test Cost Catalog",
            "cost_norms_json": {
                "healthcare:facility_expansion": {
                    "unit_cost_inr": 950000.0,
                    "unit_basis": "lump_sum_facility",
                    "source": "State NHM Expansion Schedule",
                    "reference_date": "2026-01-15",
                    "epistemic_classification": "user_configured",
                },
                "education:facility_rehabilitation": {
                    "unit_cost_inr": 750000.0,
                    "unit_basis": "lump_sum_facility",
                    "source": "Odisha Samagra Shiksha Rehab Estimate",
                    "reference_date": "2026-01-15",
                    "epistemic_classification": "user_configured",
                },
                "healthcare:new_construction": {
                    "unit_cost_inr": 3500000.0,
                    "unit_basis": "lump_sum_facility",
                    "source": "Odisha PWD Sub-Centre Estimate",
                    "reference_date": "2026-01-15",
                    "epistemic_classification": "user_configured",
                },
            },
        },
        headers=planner_headers,
    )
    assert costed_meth_res.status_code == status.HTTP_201_CREATED

    costed_run = tc.post(
        "/api/v1/recommendations/runs",
        json={"gap_run_id": gap_run_id, "methodology_version_code": meth_code},
        headers=planner_headers,
    )
    assert costed_run.status_code == status.HTTP_201_CREATED
    costed_recs = [
        r
        for r in costed_run.json()["recommendations"]
        if r["eligibility_status"] in ("confirmed_need", "suspected_need")
    ]
    assert len(costed_recs) >= 2
    costed_run_id = costed_run.json()["run"]["id"]

    # Pick primary recommendations from distinct mutual-exclusion groups
    unique_by_group = {}
    for r in costed_recs:
        if r["mutual_exclusion_group_key"] not in unique_by_group:
            unique_by_group[r["mutual_exclusion_group_key"]] = r
    chosen_list = list(unique_by_group.values())
    assert len(chosen_list) >= 2

    # Mutual exclusion conflict test if any group had 2 items
    by_group: dict[str, list[dict]] = {}
    for r in costed_recs:
        by_group.setdefault(r["mutual_exclusion_group_key"], []).append(r)
    conflict_group = next((items for items in by_group.values() if len(items) >= 2), None)
    if conflict_group is not None:
        conflict_res = tc.post(
            "/api/v1/scenarios",
            json={
                "recommendation_run_id": costed_run_id,
                "name": "Conflict Test",
                "items": [
                    {"recommendation_id": conflict_group[0]["id"]},
                    {"recommendation_id": conflict_group[1]["id"]},
                ],
            },
            headers=planner_headers,
        )
        assert conflict_res.status_code == status.HTTP_409_CONFLICT

    # 6. Run Scenario A (top 1 item) and Scenario B (all distinct primary items), then compare!
    sim_a = tc.post(
        "/api/v1/scenarios",
        json={
            "recommendation_run_id": costed_run_id,
            "name": "Scenario A: Targeted Priority 1",
            "items": [{"recommendation_id": chosen_list[0]["id"]}],
        },
        headers=planner_headers,
    )
    assert sim_a.status_code == status.HTTP_201_CREATED
    sim_a_id = sim_a.json()["scenario"]["id"]
    assert sim_a.json()["scenario"]["is_simulated"] is True

    sim_b = tc.post(
        "/api/v1/scenarios",
        json={
            "recommendation_run_id": costed_run_id,
            "name": "Scenario B: Multi-Village Package",
            "items": [{"recommendation_id": r["id"]} for r in chosen_list[:2]],
        },
        headers=planner_headers,
    )
    assert sim_b.status_code == status.HTTP_201_CREATED
    sim_b_id = sim_b.json()["scenario"]["id"]

    cmp_res = tc.get(
        f"/api/v1/scenarios/compare?scenario_a={sim_a_id}&scenario_b={sim_b_id}",
        headers=viewer_headers,
    )
    assert cmp_res.status_code == status.HTTP_200_OK
    cmp_body = cmp_res.json()
    assert cmp_body["is_simulated"] is True
    assert cmp_body["comparison_metrics"]["population_newly_served_diff_b_minus_a"] >= 0

    # Verify baseline Phase 7 gaps remain completely untouched!
    gap_after = tc.get(f"/api/v1/gaps/runs/{gap_run_id}", headers=viewer_headers)
    assert gap_after.status_code == status.HTTP_200_OK
    assert gap_after.json()["summary"] == gap_res.json()["summary"]
