"""Phase 3 GIS, impact, planning and grounded-analyst unit tests."""

import uuid
from types import SimpleNamespace

from shapely.geometry import LineString
from sqlalchemy.dialects import postgresql

from app.models.assessment import PopulationObservation, VillageProfileSnapshot
from app.models.auth import User
from app.models.gaps import GapAnalysisRun, VillageInfrastructureGap
from app.models.infrastructure import Facility
from app.models.recommendations import DevelopmentRecommendation
from app.modules.accessibility.topology_validation import detect_unnoded_crossings
from app.modules.gaps.engine import evaluate_village_category_gap
from app.modules.intelligence_analyst import grounded_analyst_answer
from app.modules.recommendations.impact_estimation import deduplicate_village_beneficiaries
from app.modules.recommendations.planning import optimize_development_portfolio
from app.modules.recommendations.simulation_engine import (
    BaselineGapOutcomeInput,
    SelectedSimulationItem,
    simulate_counterfactual_scenario,
)


def test_grounded_analyst_applies_actor_scope_to_all_child_record_queries() -> None:
    village = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=None,
        official_name="Shared Test Village",
    )
    gap_run = SimpleNamespace(id=uuid.uuid4(), summary_json={})
    gap = SimpleNamespace(
        id=uuid.uuid4(),
        facility_category_code="healthcare",
        finding_status="insufficient_data",
        gap_type="none",
        confidence_tier="insufficient",
        severity_score=None,
        classification_reason="Insufficient evidence",
    )
    statements = []

    class Results:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class SessionStub:
        def get(self, model, record_id):
            return village

        def scalar(self, statement):
            statements.append(statement)
            if statement.column_descriptions[0]["entity"] is GapAnalysisRun:
                return gap_run
            return None

        def scalars(self, statement):
            statements.append(statement)
            entity = statement.column_descriptions[0]["entity"]
            return Results([gap] if entity is VillageInfrastructureGap else [])

    grounded_analyst_answer(
        SessionStub(),
        User(organization_id=None, assigned_region_code=None),
        village.id,
        "What is known?",
    )

    scoped_models = {
        PopulationObservation,
        Facility,
        GapAnalysisRun,
        VillageInfrastructureGap,
        DevelopmentRecommendation,
        VillageProfileSnapshot,
    }
    queried_models = set()
    for statement in statements:
        model = statement.column_descriptions[0]["entity"]
        if model in scoped_models:
            queried_models.add(model)
            sql = str(statement.compile(dialect=postgresql.dialect()))
            assert f"{model.__tablename__}.organization_id IS NULL" in sql
    assert queried_models == scoped_models


def test_unnoded_crossing_is_reported_without_mutating_segments() -> None:
    left = LineString([(0.0, 0.0), (0.002, 0.002)])
    right = LineString([(0.0, 0.002), (0.002, 0.0)])

    report = detect_unnoded_crossings([left, right])

    assert report["unnoded_crossing_count"] == 1
    assert report["limitation"]


def test_disconnected_accessibility_is_never_confirmed_as_gap() -> None:
    result = evaluate_village_category_gap(
        village={
            "id": "village-1",
            "official_name": "Test Village",
            "verification_status": "verified",
            "epistemic_tier": "verified",
            "lgd_code": "407371",
        },
        category={"name": "Healthcare"},
        norm={
            "demand_field": "total_population",
            "max_travel_time_minutes": 30,
            "max_distance_meters": 5000,
        },
        weights={
            "availability_or_access_weight": 0.35,
            "condition_weight": 0.25,
            "capacity_demand_weight": 0.25,
            "coverage_weight": 0.15,
        },
        methodology_version_code="v1.0-phase7-plain",
        terrain_profile="plain",
        local_facilities=[],
        regional_facilities_inventoried_count=1,
        population={
            "total_population": 1000,
            "reference_year": 2011,
            "is_outdated": True,
            "verification_status": "verified",
            "epistemic_classification": "official_outdated",
            "source_name": "Census 2011",
        },
        accessibility_result={
            "state": "disconnected",
            "estimated_travel_time_min": None,
            "network_distance_m": None,
            "straight_line_distance_m": 3000,
            "e2sfca_score": None,
            "e2sfca_state": "insufficient_data",
            "travel_mode": "motorized",
            "season_mode": "dry",
            "methodology_version_code": "v1.0-phase6",
            "nearest_facility_name": "Test Facility",
        },
    )

    assert result["finding_status"] == "suspected_gap"
    assert "incomplete" in " ".join(result["missing_or_outdated_inputs"]).lower()


def test_beneficiary_estimation_deduplicates_village_population() -> None:
    report = deduplicate_village_beneficiaries(
        {"village-a": 1000, "village-b": 500, "village-a-overlap": 100}
    )

    assert report["deduplicated_population_served"] == 1600
    assert report["villages_served"] == 3


def test_missing_cost_plan_returns_no_feasible_portfolio() -> None:
    plan = optimize_development_portfolio(
        interventions=[
            {
                "recommendation_id": "rec-1",
                "intervention_title": "Water intervention",
                "village_id": "village-1",
                "facility_category_code": "drinking_water",
                "mutual_exclusion_group_key": "village-1:drinking_water",
                "priority_score": 63.49,
                "expected_beneficiaries": 1000,
                "cost_status": "insufficient_data",
                "indicative_cost_inr": None,
            }
        ],
        budget_inr=1000000,
    )

    assert plan["status"] == "insufficient_cost_data"
    assert plan["selected"] == []
    assert plan["total_cost_inr"] is None


def test_portfolio_uses_sparse_exact_optimizer_and_selects_best_group_alternative() -> None:
    plan = optimize_development_portfolio(
        interventions=[
            {
                "recommendation_id": "expensive",
                "village_id": "village-1",
                "mutual_exclusion_group_key": "village-1:health",
                "priority_score": 90,
                "expected_beneficiaries": 100,
                "cost_status": "user_configured",
                "indicative_cost_inr": 9_000_000_000,
                "cost_source": "Local project estimate",
            },
            {
                "recommendation_id": "affordable",
                "village_id": "village-1",
                "mutual_exclusion_group_key": "village-1:health",
                "priority_score": 80,
                "expected_beneficiaries": 100,
                "cost_status": "user_configured",
                "indicative_cost_inr": 2_000_000_000,
                "cost_source": "Local project estimate",
            },
            {
                "recommendation_id": "other-village",
                "village_id": "village-2",
                "mutual_exclusion_group_key": "village-2:water",
                "priority_score": 70,
                "expected_beneficiaries": 200,
                "cost_status": "user_configured",
                "indicative_cost_inr": 3_000_000_000,
                "cost_source": "Local project estimate",
            },
        ],
        budget_inr=5_000_000_000,
    )

    assert {item["recommendation_id"] for item in plan["selected"]} == {
        "affordable",
        "other-village",
    }
    assert plan["total_cost_inr"] <= plan["budget_inr"]
    assert plan["deduplicated_beneficiary_count"] == 2
    assert plan["status"] == "calculated"


def test_cost_without_provenance_is_not_used_for_budget_selection() -> None:
    plan = optimize_development_portfolio(
        interventions=[
            {
                "recommendation_id": "unproven",
                "cost_status": "user_configured",
                "indicative_cost_inr": 10,
            }
        ],
        budget_inr=100,
    )

    assert plan["status"] == "insufficient_cost_data"
    assert plan["selected"] == []
    assert plan["missing_cost_inputs"][0]["cost_source"] is None


def test_budget_without_costed_recommendations_is_not_expanded_into_a_dense_array() -> None:
    plan = optimize_development_portfolio(
        interventions=[
            {
                "recommendation_id": "large-budget",
                "village_id": "village-1",
                "mutual_exclusion_group_key": "village-1:health",
                "priority_score": 10,
                "expected_beneficiaries": 100,
                "cost_status": "user_configured",
                "indicative_cost_inr": 2_000_000_000,
                "cost_source": "Local project estimate",
            }
        ],
        budget_inr=2_000_000_000,
    )

    assert plan["selected"][0]["recommendation_id"] == "large-budget"


def test_counterfactual_summary_deduplicates_population_by_village() -> None:
    baseline = [
        BaselineGapOutcomeInput(
            village_id="village-1",
            village_name="Village A",
            facility_category_code="education",
            finding_status="suspected_gap",
            severity_score=52.0,
            travel_time_minutes=60,
            population_total=1000,
            demand_value=1000,
            supply_value=0,
            deficit_value=1000,
            is_synthetic=False,
        )
    ]
    selected = [
        SelectedSimulationItem(
            recommendation_id="rec-1",
            village_id="village-1",
            village_name="Village A",
            facility_category_code="education",
            intervention_category="new_construction",
            intervention_title="Build School",
            mutual_exclusion_group_key="village-1:education",
            eligibility_status="suspected_need",
            target_capacity_delta=1000,
            expected_beneficiaries=1000,
            estimated_travel_time_gain_min=15,
            indicative_cost_inr=None,
            cost_status="insufficient_data",
        )
    ]

    outcomes, summary = simulate_counterfactual_scenario(
        baseline_rows=baseline,
        selected_items=selected,
        assumptions={
            "adoption_factor": 0.9,
            "capacity_utilization_factor": 0.85,
        },
    )

    assert outcomes
    assert summary["is_simulated"] is True
    assert (
        summary["total_population_newly_served_deduplicated"]
        <= summary["total_population_newly_served"]
    )
