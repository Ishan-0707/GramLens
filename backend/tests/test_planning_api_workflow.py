"""DB-backed end-to-end API workflow tests for Phase 9 budget optimization and planning."""

import os
import uuid

import httpx
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy import delete, or_, select

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.auth import AuditLog, Organization, User, UserRole
from app.models.gaps import GapAnalysisRun, GapMethodologyVersion, VillageInfrastructureGap
from app.models.geo import DataSource, GeographicEntity
from app.models.infrastructure import InfrastructureCategory
from app.models.recommendations import (
    DevelopmentBudgetPlan,
    DevelopmentPlanProject,
    DevelopmentRecommendation,
    RecommendationMethodologyVersion,
    RecommendationRun,
)
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair
from tests.test_infrastructure_api_and_ingestion import _provision_role_user


@pytest.fixture
def phase9_env():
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
        api_rate_limit_requests=100_000,
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_jwks_cache] = lambda: cache

    created_subs: list[str] = []
    created_org_slugs: list[str] = []

    def register_sub(prefix: str) -> str:
        sub = f"p9-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"p9-{prefix}-{uuid.uuid4().hex[:8]}"
        created_org_slugs.append(slug)
        return slug

    with TestClient(app) as tc:
        yield tc, private_key, register_sub, register_org_slug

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
                delete(DevelopmentPlanProject).where(
                    DevelopmentPlanProject.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(DevelopmentBudgetPlan).where(
                    DevelopmentBudgetPlan.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(DevelopmentRecommendation).where(
                    DevelopmentRecommendation.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(RecommendationRun).where(RecommendationRun.organization_id.in_(org_ids))
            )
            session.execute(
                delete(VillageInfrastructureGap).where(
                    VillageInfrastructureGap.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(GapAnalysisRun).where(GapAnalysisRun.organization_id.in_(org_ids))
            )
            entities = session.scalars(
                select(GeographicEntity)
                .where(GeographicEntity.organization_id.in_(org_ids))
                .order_by(GeographicEntity.hierarchy_depth.desc())
            ).all()
            for ent in entities:
                session.delete(ent)
            session.flush()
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


def test_phase9_planning_lifecycle_scoping_and_cost_honesty(phase9_env) -> None:
    tc, pk, register_sub, register_org_slug = phase9_env

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A P9", slug=register_org_slug("org-a"))
        org_b = Organization(name="Org B P9", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.flush()
        org_a_id, org_b_id = org_a.id, org_b.id

        source = session.scalar(select(DataSource).limit(1))
        gap_meth = session.scalar(select(GapMethodologyVersion).limit(1))
        rec_meth = session.scalar(select(RecommendationMethodologyVersion).limit(1))
        categories = list(session.scalars(select(InfrastructureCategory).limit(3)).all())
        assert source is not None and gap_meth is not None and rec_meth is not None
        assert len(categories) >= 2

        village_a = GeographicEntity(
            organization_id=org_a_id,
            admin_level="village",
            official_name="P9 Alpha Village",
            normalized_name="p9 alpha village",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
            is_synthetic=True,
        )
        village_b = GeographicEntity(
            organization_id=org_a_id,
            admin_level="village",
            official_name="P9 Beta Village",
            normalized_name="p9 beta village",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
            is_synthetic=True,
        )
        session.add_all([village_a, village_b])
        session.flush()

        gap_run = GapAnalysisRun(
            organization_id=org_a_id,
            region_entity_id=village_a.id,
            methodology_version_id=gap_meth.id,
            is_synthetic=True,
        )
        session.add(gap_run)
        session.flush()

        gap_1 = VillageInfrastructureGap(
            run_id=gap_run.id,
            organization_id=org_a_id,
            village_id=village_a.id,
            category_id=categories[0].id,
            facility_category_code=categories[0].code,
            finding_status="confirmed_gap",
            gap_type="missing_facility",
            severity_score=85.0,
            severity_band="critical",
            classification_reason="Confirmed gap for Phase 9 test",
            is_synthetic=True,
        )
        gap_2 = VillageInfrastructureGap(
            run_id=gap_run.id,
            organization_id=org_a_id,
            village_id=village_b.id,
            category_id=categories[1].id,
            facility_category_code=categories[1].code,
            finding_status="confirmed_gap",
            gap_type="poor_condition",
            severity_score=75.0,
            severity_band="high",
            classification_reason="Confirmed gap for Phase 9 test",
            is_synthetic=True,
        )
        gap_3 = VillageInfrastructureGap(
            run_id=gap_run.id,
            organization_id=org_a_id,
            village_id=village_b.id,
            category_id=categories[0].id,
            facility_category_code=categories[0].code,
            finding_status="suspected_gap",
            gap_type="missing_facility",
            severity_score=60.0,
            severity_band="moderate",
            classification_reason="Unknown cost intervention",
            is_synthetic=True,
        )
        session.add_all([gap_1, gap_2, gap_3])
        session.flush()

        rec_run = RecommendationRun(
            organization_id=org_a_id,
            region_entity_id=village_a.id,
            gap_run_id=gap_run.id,
            methodology_version_id=rec_meth.id,
            is_synthetic=True,
        )
        session.add(rec_run)
        session.flush()

        rec_costed_1 = DevelopmentRecommendation(
            run_id=rec_run.id,
            source_gap_id=gap_1.id,
            organization_id=org_a_id,
            village_id=village_a.id,
            category_id=categories[0].id,
            facility_category_code=categories[0].code,
            eligibility_status="confirmed_need",
            intervention_category="new_construction",
            intervention_title="Costed Water Supply Upgrade",
            mutual_exclusion_group_key=f"{village_a.id}:{categories[0].code}",
            priority_score=88.0,
            priority_band="critical_priority",
            expected_beneficiaries=450,
            indicative_cost_inr=500000.0,
            cost_status="user_configured",
            cost_breakdown_json={"source": "District SOR 2025"},
            rationale_summary="Confirmed deficit with configured unit cost.",
            is_synthetic=True,
        )
        rec_costed_2 = DevelopmentRecommendation(
            run_id=rec_run.id,
            source_gap_id=gap_2.id,
            organization_id=org_a_id,
            village_id=village_b.id,
            category_id=categories[1].id,
            facility_category_code=categories[1].code,
            eligibility_status="confirmed_need",
            intervention_category="facility_rehabilitation",
            intervention_title="Costed School Rehabilitation",
            mutual_exclusion_group_key=f"{village_b.id}:{categories[1].code}",
            priority_score=76.0,
            priority_band="high_priority",
            expected_beneficiaries=320,
            indicative_cost_inr=400000.0,
            cost_status="estimated",
            cost_breakdown_json={"source": "PWD Estimate"},
            rationale_summary="Confirmed deficit with PWD estimate.",
            is_synthetic=True,
        )
        rec_unknown = DevelopmentRecommendation(
            run_id=rec_run.id,
            source_gap_id=gap_3.id,
            organization_id=org_a_id,
            village_id=village_b.id,
            category_id=categories[0].id,
            facility_category_code=categories[0].code,
            eligibility_status="suspected_need",
            intervention_category="new_construction",
            intervention_title="Unverified Cost Intervention",
            mutual_exclusion_group_key=f"{village_b.id}:{categories[0].code}",
            priority_score=62.0,
            priority_band="medium_priority",
            expected_beneficiaries=200,
            indicative_cost_inr=None,
            cost_status="insufficient_data",
            cost_breakdown_json={},
            rationale_summary="No unit cost norm configured.",
            is_synthetic=True,
        )
        rec_no_provenance = DevelopmentRecommendation(
            run_id=rec_run.id,
            source_gap_id=gap_2.id,
            organization_id=org_a_id,
            village_id=village_b.id,
            category_id=categories[1].id,
            facility_category_code=categories[1].code,
            eligibility_status="confirmed_need",
            intervention_category="facility_expansion",
            intervention_title="Unprovenanced Cost Alternative",
            mutual_exclusion_group_key=f"{village_b.id}:{categories[1].code}:alt",
            priority_score=95.0,
            priority_band="critical_priority",
            expected_beneficiaries=500,
            indicative_cost_inr=100000.0,
            cost_status="user_configured",
            cost_breakdown_json={},
            rationale_summary="Missing cost source must exclude it from selection.",
            is_synthetic=True,
        )
        session.add_all([rec_costed_1, rec_costed_2, rec_unknown, rec_no_provenance])
        session.commit()
        rec_run_id = str(rec_run.id)
        rec_1_id = str(rec_costed_1.id)
        rec_2_id = str(rec_costed_2.id)
        rec_unknown_id = str(rec_unknown.id)
        rec_no_prov_id = str(rec_no_provenance.id)
        cat0 = categories[0].code
    finally:
        session.close()

    viewer_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p9-viewer", "viewer", org_id=org_a_id
    )
    planner_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p9-planner", "district_planner", org_id=org_a_id
    )
    checker_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p9-checker", "state_admin", org_id=org_a_id
    )
    other_org_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p9-other", "district_planner", org_id=org_b_id
    )

    h_view = {"Authorization": f"Bearer {viewer_tok}"}
    h_plan = {"Authorization": f"Bearer {planner_tok}"}
    h_check = {"Authorization": f"Bearer {checker_tok}"}
    h_other = {"Authorization": f"Bearer {other_org_tok}"}

    # Viewer cannot optimize or create plans
    assert (
        tc.post(
            "/api/v1/intelligence/planning/optimize",
            headers=h_view,
            json={"recommendation_run_id": rec_run_id, "budget_inr": 1000000},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Null budget with constraints must return budget_required (not 500)
    null_budget_resp = tc.post(
        "/api/v1/intelligence/planning/optimize",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "budget_inr": None,
            "constraints": {"sector_min_inr": {cat0: 100000}},
        },
    )
    assert null_budget_resp.status_code == status.HTTP_200_OK
    assert null_budget_resp.json()["status"] == "budget_required"

    # Sector minimum exceeding total budget returns infeasible_constraints cleanly (not 500)
    infeasible_resp = tc.post(
        "/api/v1/intelligence/planning/optimize",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "budget_inr": 100000,
            "constraints": {"sector_min_inr": {cat0: 500000}},
        },
    )
    assert infeasible_resp.status_code == status.HTTP_200_OK
    assert infeasible_resp.json()["status"] == "infeasible_constraints"

    # Constrained optimization excludes unknown cost and unprovenanced cost
    opt_resp = tc.post(
        "/api/v1/intelligence/planning/optimize",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "budget_inr": 900000,
            "constraints": {"sector_min_inr": {cat0: 500000}},
        },
    )
    assert opt_resp.status_code == status.HTTP_200_OK
    opt_json = opt_resp.json()
    selected_ids = {item["recommendation_id"] for item in opt_json["selected"]}
    assert selected_ids == {rec_1_id, rec_2_id}
    missing_ids = {item["recommendation_id"] for item in opt_json["missing_cost_inputs"]}
    assert missing_ids == {rec_unknown_id, rec_no_prov_id}

    # Create first persisted plan (draft) with schedule & dependencies
    create_a = tc.post(
        "/api/v1/intelligence/planning/plans",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "name": "Phase 9 Plan A",
            "budget_inr": 900000,
            "constraints": {"sector_min_inr": {cat0: 500000}},
            "annual_budgets": [
                {"year": 2027, "budget_inr": 500000},
                {"year": 2028, "budget_inr": 400000},
            ],
            "duration_inputs": {
                rec_1_id: {"months": 12, "source": "PHE work schedule"},
                rec_2_id: {"months": 6, "source": "PWD schedule"},
            },
            "dependencies": [
                {
                    "recommendation_id": rec_2_id,
                    "depends_on_recommendation_id": rec_1_id,
                }
            ],
        },
    )
    assert create_a.status_code == status.HTTP_201_CREATED
    plan_a = create_a.json()
    assert plan_a["status"] == "draft"
    assert len(plan_a["schedule"]["result"]["scheduled"]) == 2

    # Update draft plan A via PATCH
    patch_a = tc.patch(
        f"/api/v1/intelligence/planning/plans/{plan_a['id']}",
        headers=h_plan,
        json={"name": "Phase 9 Plan A Revised", "budget_inr": 550000},
    )
    assert patch_a.status_code == status.HTTP_200_OK
    revised_a = patch_a.json()
    assert revised_a["name"] == "Phase 9 Plan A Revised"
    assert revised_a["budget_inr"] == 550000.0
    assert {item["recommendation_id"] for item in revised_a["result"]["selected"]} == {rec_1_id}

    # Create Plan B (higher budget selecting both) & compare A vs B
    create_b = tc.post(
        "/api/v1/intelligence/planning/plans",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "name": "Phase 9 Plan B",
            "budget_inr": 950000,
        },
    )
    assert create_b.status_code == status.HTTP_201_CREATED
    plan_b = create_b.json()

    compare_resp = tc.post(
        "/api/v1/intelligence/planning/plans/compare",
        headers=h_plan,
        json={"plan_a_id": plan_a["id"], "plan_b_id": plan_b["id"]},
    )
    assert compare_resp.status_code == status.HTTP_200_OK
    comp = compare_resp.json()
    assert comp["shared_recommendations"] == [rec_1_id]
    assert comp["only_in_b"] == [rec_2_id]
    assert comp["budget_delta_inr"] == 400000.0
    assert comp["cost_delta_inr"] == 400000.0

    # Cross-org planner cannot list, read, update, or compare Org A plans
    assert tc.get("/api/v1/intelligence/planning/plans", headers=h_other).json() == []
    assert (
        tc.get(f"/api/v1/intelligence/planning/plans/{plan_a['id']}", headers=h_other).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        tc.patch(
            f"/api/v1/intelligence/planning/plans/{plan_a['id']}",
            headers=h_other,
            json={"name": "Cross-org hijack"},
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )

    # Submit draft -> block post-submit update -> enforce maker-checker approval
    submit_resp = tc.post(
        f"/api/v1/intelligence/planning/plans/{plan_a['id']}/submit", headers=h_plan
    )
    assert submit_resp.status_code == status.HTTP_200_OK
    assert submit_resp.json()["status"] == "pending_review"

    assert (
        tc.patch(
            f"/api/v1/intelligence/planning/plans/{plan_a['id']}",
            headers=h_plan,
            json={"name": "Mutate after submit"},
        ).status_code
        == status.HTTP_409_CONFLICT
    )

    assert (
        tc.post(
            f"/api/v1/intelligence/planning/plans/{plan_a['id']}/review",
            headers=h_plan,
            json={"decision": "approved"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    approve_resp = tc.post(
        f"/api/v1/intelligence/planning/plans/{plan_a['id']}/review",
        headers=h_check,
        json={"decision": "approved", "note": "Verified against district envelope"},
    )
    assert approve_resp.status_code == status.HTTP_200_OK
    assert approve_resp.json()["status"] == "approved"
    assert approve_resp.json()["review_note"] == "Verified against district envelope"


def test_phase9_development_roadmap_workflow_and_permissions(phase9_env) -> None:
    tc, pk, register_sub, register_org_slug = phase9_env

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A Roadmap", slug=register_org_slug("rm-a"))
        org_b = Organization(name="Org B Roadmap", slug=register_org_slug("rm-b"))
        session.add_all([org_a, org_b])
        session.flush()
        org_a_id, org_b_id = org_a.id, org_b.id

        source = session.scalar(select(DataSource).limit(1))
        gap_meth = session.scalar(select(GapMethodologyVersion).limit(1))
        rec_meth = session.scalar(select(RecommendationMethodologyVersion).limit(1))
        categories = list(session.scalars(select(InfrastructureCategory).limit(2)).all())
        assert source is not None and gap_meth is not None and rec_meth is not None
        assert len(categories) >= 2

        village_a = GeographicEntity(
            organization_id=org_a_id,
            admin_level="village",
            official_name="Roadmap Village Alpha",
            normalized_name="roadmap village alpha",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
            is_synthetic=True,
        )
        session.add(village_a)
        session.flush()

        gap_run = GapAnalysisRun(
            organization_id=org_a_id,
            region_entity_id=village_a.id,
            methodology_version_id=gap_meth.id,
            is_synthetic=True,
        )
        session.add(gap_run)
        session.flush()

        gap_1 = VillageInfrastructureGap(
            run_id=gap_run.id,
            organization_id=org_a_id,
            village_id=village_a.id,
            category_id=categories[0].id,
            facility_category_code=categories[0].code,
            finding_status="confirmed_gap",
            gap_type="missing_facility",
            severity_score=90.0,
            severity_band="critical",
            classification_reason="Confirmed drinking water gap",
            is_synthetic=True,
        )
        gap_2 = VillageInfrastructureGap(
            run_id=gap_run.id,
            organization_id=org_a_id,
            village_id=village_a.id,
            category_id=categories[1].id,
            facility_category_code=categories[1].code,
            finding_status="confirmed_gap",
            gap_type="poor_condition",
            severity_score=74.0,
            severity_band="high",
            classification_reason="Confirmed school capacity gap",
            is_synthetic=True,
        )
        session.add_all([gap_1, gap_2])
        session.flush()

        rec_run = RecommendationRun(
            organization_id=org_a_id,
            region_entity_id=village_a.id,
            gap_run_id=gap_run.id,
            methodology_version_id=rec_meth.id,
            is_synthetic=True,
        )
        session.add(rec_run)
        session.flush()

        rec_1 = DevelopmentRecommendation(
            run_id=rec_run.id,
            source_gap_id=gap_1.id,
            organization_id=org_a_id,
            village_id=village_a.id,
            category_id=categories[0].id,
            facility_category_code=categories[0].code,
            eligibility_status="confirmed_need",
            intervention_category="new_construction",
            intervention_title="Piped Water Supply Stage I",
            mutual_exclusion_group_key=f"{village_a.id}:{categories[0].code}",
            priority_score=91.0,
            priority_band="critical_priority",
            expected_beneficiaries=480,
            indicative_cost_inr=300000.0,
            cost_status="user_configured",
            cost_breakdown_json={"source": "PHE SOR 2026"},
            rationale_summary="Primary water network installation.",
            is_synthetic=True,
        )
        rec_2 = DevelopmentRecommendation(
            run_id=rec_run.id,
            source_gap_id=gap_2.id,
            organization_id=org_a_id,
            village_id=village_a.id,
            category_id=categories[1].id,
            facility_category_code=categories[1].code,
            eligibility_status="confirmed_need",
            intervention_category="facility_rehabilitation",
            intervention_title="School Sanitation Block",
            mutual_exclusion_group_key=f"{village_a.id}:{categories[1].code}",
            priority_score=76.0,
            priority_band="high_priority",
            expected_beneficiaries=310,
            indicative_cost_inr=250000.0,
            cost_status="estimated",
            cost_breakdown_json={"source": "PWD Estimate"},
            rationale_summary="School sanitation upgrade dependent on water supply.",
            is_synthetic=True,
        )
        session.add_all([rec_1, rec_2])
        session.commit()
        rec_run_id = str(rec_run.id)
        rec_1_id = str(rec_1.id)
        rec_2_id = str(rec_2.id)
    finally:
        session.close()

    viewer_tok, _ = _provision_role_user(
        tc, pk, register_sub, "rm-viewer", "viewer", org_id=org_a_id
    )
    demo_tok, _ = _provision_role_user(
        tc, pk, register_sub, "rm-demo", "public_demo", org_id=org_a_id
    )
    planner_tok, _ = _provision_role_user(
        tc, pk, register_sub, "rm-planner", "district_planner", org_id=org_a_id
    )
    other_tok, _ = _provision_role_user(
        tc, pk, register_sub, "rm-other", "district_planner", org_id=org_b_id
    )

    h_view = {"Authorization": f"Bearer {viewer_tok}"}
    h_demo = {"Authorization": f"Bearer {demo_tok}"}
    h_plan = {"Authorization": f"Bearer {planner_tok}"}
    h_other = {"Authorization": f"Bearer {other_tok}"}

    # 1. Cycle conflict detection in live roadmap preview endpoint
    cycle_preview = tc.post(
        "/api/v1/intelligence/planning/schedule/preview",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "recommendation_ids": [rec_1_id, rec_2_id],
            "annual_budgets": [
                {"year": 2027, "budget_inr": 350000},
                {"year": 2028, "budget_inr": 300000},
            ],
            "duration_inputs": {
                rec_1_id: {"months": 12, "source": "PHE work norm"},
                rec_2_id: {"months": 8, "source": "PWD schedule"},
            },
            "dependencies": [
                {"recommendation_id": rec_1_id, "depends_on_recommendation_id": rec_2_id},
                {"recommendation_id": rec_2_id, "depends_on_recommendation_id": rec_1_id},
            ],
        },
    )
    assert cycle_preview.status_code == status.HTTP_200_OK
    cycle_sched = cycle_preview.json()["schedule"]
    assert cycle_sched["status"] == "infeasible_schedule"
    assert cycle_sched["conflicts"][0]["conflict_type"] == "dependency_cycle"

    # 2. Valid multi-year roadmap preview with dependency & annual budgets
    valid_preview = tc.post(
        "/api/v1/intelligence/planning/schedule/preview",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "recommendation_ids": [rec_1_id, rec_2_id],
            "annual_budgets": [
                {"year": 2027, "budget_inr": 350000},
                {"year": 2028, "budget_inr": 300000},
            ],
            "duration_inputs": {
                rec_1_id: {"months": 12, "source": "PHE work norm"},
                rec_2_id: {"months": 8, "source": "PWD schedule"},
            },
            "dependencies": [
                {"recommendation_id": rec_2_id, "depends_on_recommendation_id": rec_1_id},
            ],
        },
    )
    assert valid_preview.status_code == status.HTTP_200_OK
    vp = valid_preview.json()["schedule"]
    assert vp["status"] == "scheduled"
    assert [row["recommendation_id"] for row in vp["scheduled"]] == [rec_1_id, rec_2_id]
    assert vp["scheduled"][0]["start_period"] == "FY2027-M01"
    assert vp["scheduled"][1]["start_period"] == "FY2028-M01"
    assert vp["total_scheduled_cost_inr"] == 550000.0

    # 3. Create persisted multi-year roadmap scenario A with explicit project selection
    create_a = tc.post(
        "/api/v1/intelligence/planning/plans",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "name": "Multi-Year Roadmap A",
            "budget_inr": 650000,
            "selected_recommendation_ids": [rec_1_id, rec_2_id],
            "annual_budgets": [
                {"year": 2027, "budget_inr": 350000},
                {"year": 2028, "budget_inr": 300000},
            ],
            "duration_inputs": {
                rec_1_id: {"months": 12, "source": "PHE work norm"},
                rec_2_id: {"months": 8, "source": "PWD schedule"},
            },
            "dependencies": [
                {"recommendation_id": rec_2_id, "depends_on_recommendation_id": rec_1_id},
            ],
        },
    )
    assert create_a.status_code == status.HTTP_201_CREATED
    rm_a = create_a.json()
    assert rm_a["roadmap_summary"]["total_projects"] == 2
    assert rm_a["roadmap_summary"]["scheduled_count"] == 2
    assert len(rm_a["projects"]) == 2

    # 4. Update implementation progress requires explicit provenance source
    bad_prog = tc.patch(
        f"/api/v1/intelligence/planning/plans/{rm_a['id']}/projects/{rec_1_id}/progress",
        headers=h_plan,
        json={
            "implementation_status": "in_progress",
            "progress_pct": 45,
            "progress_source": "   ",
        },
    )
    assert bad_prog.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    good_prog = tc.patch(
        f"/api/v1/intelligence/planning/plans/{rm_a['id']}/projects/{rec_1_id}/progress",
        headers=h_plan,
        json={
            "implementation_status": "in_progress",
            "progress_pct": 45,
            "progress_source": "PWD quarterly site inspection",
            "progress_notes": "Pipeline trenching completed.",
        },
    )
    assert good_prog.status_code == status.HTTP_200_OK
    prog_row = next(
        row for row in good_prog.json()["projects"] if row["recommendation_id"] == rec_1_id
    )
    assert prog_row["implementation_status"] == "in_progress"
    assert prog_row["progress_pct"] == 45
    assert prog_row["progress_source"] == "PWD quarterly site inspection"

    # Monitoring overview reflects verified project tracking (viewer has monitoring:read)
    mon_resp = tc.get("/api/v1/monitoring/summary?include_synthetic=true", headers=h_view)
    assert mon_resp.status_code == status.HTTP_200_OK
    assert mon_resp.json()["implementation_status"]["status"] == "tracked_from_roadmap"

    # 5. Revise draft roadmap A and confirm existing progress is preserved
    revise_a = tc.patch(
        f"/api/v1/intelligence/planning/plans/{rm_a['id']}",
        headers=h_plan,
        json={"name": "Multi-Year Roadmap A Revised"},
    )
    assert revise_a.status_code == status.HTTP_200_OK
    rec1_row = next(
        row for row in revise_a.json()["projects"] if row["recommendation_id"] == rec_1_id
    )
    assert rec1_row["implementation_status"] == "in_progress"
    assert rec1_row["progress_pct"] == 45

    # 6. Create Roadmap B (single project only) and compare schedule horizons
    create_b = tc.post(
        "/api/v1/intelligence/planning/plans",
        headers=h_plan,
        json={
            "recommendation_run_id": rec_run_id,
            "name": "Single-Year Roadmap B",
            "budget_inr": 350000,
            "selected_recommendation_ids": [rec_1_id],
            "annual_budgets": [{"year": 2027, "budget_inr": 350000}],
            "duration_inputs": {rec_1_id: {"months": 12, "source": "PHE work norm"}},
        },
    )
    assert create_b.status_code == status.HTTP_201_CREATED
    rm_b = create_b.json()

    comp_resp = tc.post(
        "/api/v1/intelligence/planning/plans/compare",
        headers=h_view,
        json={"plan_a_id": rm_a["id"], "plan_b_id": rm_b["id"]},
    )
    assert comp_resp.status_code == status.HTTP_200_OK
    comp = comp_resp.json()
    assert comp["plan_a_scheduled_count"] == 2
    assert comp["plan_b_scheduled_count"] == 1
    assert comp["plan_a_schedule_years"] == [2027, 2028]
    assert comp["plan_b_schedule_years"] == [2027]

    # 7. Role & org boundary enforcement (viewer, public_demo read-only, cross-org 404)
    view_get = tc.get(f"/api/v1/intelligence/planning/plans/{rm_a['id']}", headers=h_view)
    assert view_get.status_code == 200
    assert (
        tc.post(
            "/api/v1/intelligence/planning/schedule/preview",
            headers=h_view,
            json={
                "recommendation_run_id": rec_run_id,
                "annual_budgets": [{"year": 2027, "budget_inr": 350000}],
            },
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.patch(
            f"/api/v1/intelligence/planning/plans/{rm_a['id']}/projects/{rec_1_id}/progress",
            headers=h_view,
            json={
                "implementation_status": "completed",
                "progress_pct": 100,
                "progress_source": "Unauthorized attempt",
            },
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Public demo can read org-scoped plans, but mutations are blocked with DEMO_READ_ONLY
    demo_list = tc.get("/api/v1/intelligence/planning/plans", headers=h_demo)
    assert demo_list.status_code == status.HTTP_200_OK
    assert any(p["id"] == rm_a["id"] for p in demo_list.json())

    demo_mut = tc.patch(
        f"/api/v1/intelligence/planning/plans/{rm_a['id']}/projects/{rec_1_id}/progress",
        headers=h_demo,
        json={
            "implementation_status": "completed",
            "progress_pct": 100,
            "progress_source": "Demo tamper attempt",
        },
    )
    assert demo_mut.status_code == status.HTTP_403_FORBIDDEN
    assert demo_mut.json()["error"]["code"] == "DEMO_READ_ONLY"

    demo_preview = tc.post(
        "/api/v1/intelligence/planning/schedule/preview",
        headers=h_demo,
        json={
            "recommendation_run_id": rec_run_id,
            "annual_budgets": [{"year": 2027, "budget_inr": 350000}],
        },
    )
    assert demo_preview.status_code == status.HTTP_403_FORBIDDEN
    assert demo_preview.json()["error"]["code"] == "DEMO_READ_ONLY"

    # Cross-org isolation on progress update
    assert (
        tc.patch(
            f"/api/v1/intelligence/planning/plans/{rm_a['id']}/projects/{rec_1_id}/progress",
            headers=h_other,
            json={
                "implementation_status": "completed",
                "progress_pct": 100,
                "progress_source": "Cross-org hijack",
            },
        ).status_code
        == status.HTTP_404_NOT_FOUND
    )
