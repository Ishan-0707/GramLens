"""Unit tests for Phase 8 pure recommendation, cost estimation & simulation engines."""

import uuid

from app.modules.recommendations.cost_estimation import estimate_intervention_cost
from app.modules.recommendations.engine import GapCandidateInput, generate_recommendations_for_gaps
from app.modules.recommendations.methodology_seed import (
    DEFAULT_INTERVENTION_RULES,
    DEFAULT_PRIORITY_WEIGHTS,
)
from app.modules.recommendations.simulation_engine import (
    BaselineGapOutcomeInput,
    SelectedSimulationItem,
    simulate_counterfactual_scenario,
)


def _sample_gap(**overrides) -> GapCandidateInput:
    base = {
        "source_gap_id": uuid.uuid4(),
        "village_id": uuid.uuid4(),
        "village_name": "Kushapalla Test Village",
        "category_id": uuid.uuid4(),
        "facility_category_code": "healthcare",
        "facility_category_name": "Healthcare",
        "primary_facility_id": None,
        "primary_facility_name": None,
        "finding_status": "confirmed_gap",
        "gap_type": "missing_facility",
        "triggered_dimensions": ["availability", "accessibility"],
        "severity_score": 88.0,
        "severity_band": "critical",
        "population_total": 4200,
        "demand_value": 5.0,
        "supply_value": 0.0,
        "deficit_value": 5.0,
        "travel_time_minutes": 44.0,
        "network_distance_m": 12500.0,
        "e2sfca_score": 0.0,
        "facility_condition_score": None,
        "confidence_score": 0.9,
        "confidence_tier": "high",
        "missing_or_outdated_inputs": [],
        "norm_used": {
            "norm_authority_type": "official_standard",
            "norm_source": "IPHS 2022",
            "max_travel_time_minutes": 30.0,
            "target_population_per_facility": 5000.0,
            "capacity_metric_key": "beds",
        },
        "village_lon": 85.62,
        "village_lat": 20.18,
        "capacity_unit": "beds",
        "is_synthetic": True,
    }
    base.update(overrides)
    return GapCandidateInput(**base)


def test_cost_estimation_returns_insufficient_data_when_norms_absent() -> None:
    res = estimate_intervention_cost(
        facility_category_code="healthcare",
        intervention_category="new_construction",
        target_capacity_delta=5.0,
        expected_beneficiaries=4200,
        methodology_cost_norms={},
    )
    assert res["cost_status"] == "insufficient_data"
    assert res["indicative_cost_inr"] is None
    assert res["cost_breakdown"]["components"]["construction"] is None
    assert len(res["cost_breakdown"]["missing_cost_inputs"]) >= 1


def test_cost_estimation_computes_components_only_with_verified_norms() -> None:
    norms = {
        "healthcare:new_construction": {
            "unit_cost_inr": 650000.0,
            "unit_basis": "per_capacity_unit",
            "unit_label": "INR per bed",
            "source": "Odisha PWD SOR Reference Test Rate",
            "reference_date": "2026-01-01",
            "epistemic_classification": "user_configured",
        }
    }
    res = estimate_intervention_cost(
        facility_category_code="healthcare",
        intervention_category="new_construction",
        target_capacity_delta=4.0,
        expected_beneficiaries=3000,
        methodology_cost_norms=norms,
    )
    assert res["cost_status"] == "user_configured"
    assert res["indicative_cost_inr"] == 2600000.0
    comps = res["cost_breakdown"]["components"]
    assert round(sum(comps.values()), 2) == 2600000.0
    assert comps["construction"] == 1820000.0


def test_upgrade_prioritized_over_new_construction_and_insufficient_deferred() -> None:
    v_missing = _sample_gap(gap_type="missing_facility")
    v_non_op = _sample_gap(
        village_name="Kanti NonOp Village",
        primary_facility_id=uuid.uuid4(),
        primary_facility_name="PHC Kanti",
        gap_type="non_operational_facility",
        triggered_dimensions=["operational"],
        facility_lon=85.64,
        facility_lat=20.20,
    )
    v_cap = _sample_gap(
        village_name="Rameswar Cap Village",
        facility_category_code="education",
        facility_category_name="Education",
        primary_facility_id=uuid.uuid4(),
        primary_facility_name="UP School Rameswar",
        gap_type="insufficient_capacity",
        triggered_dimensions=["capacity"],
        deficit_value=60.0,
        capacity_unit="enrolment_capacity",
    )
    v_insuff = _sample_gap(
        village_name="Unknown Survey Village",
        finding_status="insufficient_data",
        gap_type="none",
        severity_score=None,
        severity_band="undetermined",
        population_total=None,
        missing_or_outdated_inputs=["population_observation"],
    )

    recs = generate_recommendations_for_gaps(
        gaps=[v_missing, v_non_op, v_cap, v_insuff],
        priority_weights=DEFAULT_PRIORITY_WEIGHTS,
        intervention_rules=DEFAULT_INTERVENTION_RULES,
        cost_norms={},
        include_alternatives=True,
    )

    non_op_recs = [r for r in recs if r.village_id == v_non_op.village_id]
    assert len(non_op_recs) == 1
    assert non_op_recs[0].intervention_category == "operational_restoration"
    assert non_op_recs[0].cost_status == "insufficient_data"

    cap_recs = [r for r in recs if r.village_id == v_cap.village_id]
    assert len(cap_recs) == 2
    assert {r.intervention_category for r in cap_recs} == {
        "facility_expansion",
        "capacity_enhancement",
    }
    assert len({r.mutual_exclusion_group_key for r in cap_recs}) == 1

    insuff_recs = [r for r in recs if r.village_id == v_insuff.village_id]
    assert len(insuff_recs) == 1
    assert insuff_recs[0].eligibility_status == "insufficient_evidence"
    assert insuff_recs[0].priority_score is None
    assert insuff_recs[0].priority_band == "deferred_evidence"


def test_counterfactual_simulation_computes_deltas_and_sensitivity_without_mutation() -> None:
    vid = uuid.uuid4()
    base = BaselineGapOutcomeInput(
        village_id=vid,
        village_name="Sim Village",
        facility_category_code="healthcare",
        finding_status="confirmed_gap",
        severity_score=85.0,
        travel_time_minutes=42.0,
        population_total=4000,
        demand_value=5.0,
        supply_value=0.0,
        deficit_value=5.0,
        is_synthetic=True,
    )
    selected = SelectedSimulationItem(
        recommendation_id=uuid.uuid4(),
        village_id=vid,
        village_name="Sim Village",
        facility_category_code="healthcare",
        intervention_category="new_construction",
        intervention_title="Construct New Sub-Centre",
        mutual_exclusion_group_key=f"{vid}:healthcare",
        eligibility_status="confirmed_need",
        target_capacity_delta=5.0,
        expected_beneficiaries=4000,
        estimated_travel_time_gain_min=30.0,
        indicative_cost_inr=None,
        cost_status="insufficient_data",
    )

    outcomes, summary = simulate_counterfactual_scenario(
        baseline_rows=[base],
        selected_items=[selected],
        assumptions={
            "demand_growth_pct": 5.0,
            "adoption_factor": 0.90,
            "capacity_utilization_factor": 0.90,
            "travel_speed_factor": 1.0,
            "sensitivity_variance_pct": 15.0,
        },
    )
    assert summary["is_simulated"] is True
    assert summary["items_missing_cost_count"] == 1
    assert summary["total_indicative_cost_inr"] is None
    assert len(outcomes) == 1
    out = outcomes[0]
    assert out["is_simulated"] is True
    assert out["travel_time_delta_min"] == -30.0
    assert out["severity_delta"] < 0
    assert out["population_newly_served"] > 0
    assert out["sensitivity_low_pct"] < out["coverage_delta_pct"] < out["sensitivity_high_pct"]
