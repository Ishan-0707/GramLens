"""Pure unit tests for Phase 7 Gap Detection Engine & epistemic safeguards."""

import uuid

from app.modules.gaps.engine import evaluate_village_category_gap
from app.modules.gaps.methodology_seed import (
    DEFAULT_PLAIN_CATEGORY_NORMS,
    DEFAULT_SEVERITY_WEIGHTS,
)


def _base_village() -> dict:
    return {
        "id": str(uuid.uuid4()),
        "official_name": "Test Village",
        "lgd_code": "900001",
        "epistemic_tier": "verified",
        "verification_status": "verified",
    }


def _health_cat() -> dict:
    return {"id": str(uuid.uuid4()), "code": "healthcare", "name": "Healthcare"}


def test_missing_inventory_and_routing_returns_insufficient_data_never_absent() -> None:
    res = evaluate_village_category_gap(
        village=_base_village(),
        category=_health_cat(),
        norm=DEFAULT_PLAIN_CATEGORY_NORMS["healthcare"],
        weights=DEFAULT_SEVERITY_WEIGHTS,
        methodology_version_code="v1.0-phase7-plain",
        terrain_profile="plain",
        local_facilities=[],
        regional_facilities_inventoried_count=0,
        population=None,
        accessibility_result=None,
    )
    assert res["finding_status"] == "insufficient_data"
    assert res["gap_type"] == "none"
    assert res["severity_score"] is None
    assert res["severity_band"] == "undetermined"
    assert "NOT treated as confirmed absence" in res["classification_reason"]


def test_non_operational_and_poor_condition_triggers_multi_factor_confirmed_gap() -> None:
    fac = {
        "id": uuid.uuid4(),
        "facility_name": "Village Sub Centre",
        "operational_status": "permanently_closed",
        "physical_condition": "critical",
        "verification_status": "verified",
        "epistemic_classification": "field_surveyed",
        "capacity_metrics": {"beds": 1},
        "latest_approved_assessment": {
            "assessment_date": "2026-11-01",
            "structural_condition": "critical",
            "functional_condition": "non_functional",
            "operational_readiness": "not_ready",
            "condition_score": 25.0,
            "critical_defects": ["Roof collapse"],
        },
        "latest_draft_assessment": None,
    }
    res = evaluate_village_category_gap(
        village=_base_village(),
        category=_health_cat(),
        norm=DEFAULT_PLAIN_CATEGORY_NORMS["healthcare"],
        weights=DEFAULT_SEVERITY_WEIGHTS,
        methodology_version_code="v1.0-phase7-plain",
        terrain_profile="plain",
        local_facilities=[fac],
        regional_facilities_inventoried_count=1,
        population={
            "total_population": 8000,
            "reference_year": 2025,
            "is_outdated": False,
            "source_name": "Block Survey",
            "verification_status": "verified",
            "epistemic_classification": "field_surveyed",
        },
        accessibility_result=None,
    )
    assert res["finding_status"] == "confirmed_gap"
    assert res["gap_type"] == "multi_factor_deficit"
    assert "non_operational_facility" in res["triggered_dimensions"]
    assert "poor_condition" in res["triggered_dimensions"]
    assert "insufficient_capacity" in res["triggered_dimensions"]
    assert res["severity_score"] is not None and res["severity_score"] >= 50.0
    assert res["supply_value"] == 1.0
    assert res["deficit_value"] is not None and res["deficit_value"] > 0.0
    assert "9_classification_reason" in res["explainability"]


def test_outdated_population_or_draft_assessment_downgrades_confirmed_to_suspected() -> None:
    fac = {
        "id": uuid.uuid4(),
        "facility_name": "PHC Draft Check",
        "operational_status": "operational",
        "physical_condition": "poor",
        "verification_status": "unverified",
        "epistemic_classification": "user_submitted",
        "capacity_metrics": {},
        "latest_approved_assessment": None,
        "latest_draft_assessment": {
            "assessment_date": "2026-12-01",
            "structural_condition": "poor",
            "functional_condition": "partially_functional",
            "condition_score": 40.0,
            "critical_defects": [],
        },
    }
    res = evaluate_village_category_gap(
        village=_base_village(),
        category=_health_cat(),
        norm=DEFAULT_PLAIN_CATEGORY_NORMS["healthcare"],
        weights=DEFAULT_SEVERITY_WEIGHTS,
        methodology_version_code="v1.0-phase7-plain",
        terrain_profile="plain",
        local_facilities=[fac],
        regional_facilities_inventoried_count=1,
        population={
            "total_population": 4500,
            "reference_year": 2011,
            "is_outdated": True,
            "source_name": "Census 2011",
            "verification_status": "verified",
            "epistemic_classification": "official_outdated",
        },
        accessibility_result=None,
    )
    assert res["finding_status"] == "suspected_gap"
    assert res["gap_type"] == "poor_condition"
    assert res["supply_value"] is None  # Missing capacity is NOT coerced to 0
    assert any("outdated" in m.lower() for m in res["missing_or_outdated_inputs"])


def test_unassessed_healthy_status_yields_not_assessed() -> None:
    fac = {
        "id": uuid.uuid4(),
        "facility_name": "New School",
        "operational_status": "operational",
        "physical_condition": "not_assessed",
        "verification_status": "verified",
        "epistemic_classification": "field_surveyed",
        "capacity_metrics": {"enrolment_capacity": 400},
        "latest_approved_assessment": None,
        "latest_draft_assessment": None,
    }
    res = evaluate_village_category_gap(
        village=_base_village(),
        category={"id": str(uuid.uuid4()), "code": "education", "name": "Education"},
        norm=DEFAULT_PLAIN_CATEGORY_NORMS["education"],
        weights=DEFAULT_SEVERITY_WEIGHTS,
        methodology_version_code="v1.0-phase7-plain",
        terrain_profile="plain",
        local_facilities=[fac],
        regional_facilities_inventoried_count=1,
        population={
            "total_population": 1200,
            "school_age_population": 180,
            "reference_year": 2025,
            "is_outdated": False,
            "source_name": "Survey",
            "verification_status": "verified",
            "epistemic_classification": "field_surveyed",
        },
        accessibility_result=None,
    )
    assert res["finding_status"] == "not_assessed"
    assert res["gap_type"] == "none"
    assert res["severity_score"] is None
    assert res["severity_band"] == "undetermined"


def test_accessibility_deficiency_and_no_identified_gap_cases() -> None:
    res_acc = evaluate_village_category_gap(
        village=_base_village(),
        category=_health_cat(),
        norm=DEFAULT_PLAIN_CATEGORY_NORMS["healthcare"],
        weights=DEFAULT_SEVERITY_WEIGHTS,
        methodology_version_code="v1.0-phase7-plain",
        terrain_profile="plain",
        local_facilities=[],
        regional_facilities_inventoried_count=2,
        population={
            "total_population": 1000,
            "reference_year": 2025,
            "is_outdated": False,
            "source_name": "Survey",
            "verification_status": "verified",
            "epistemic_classification": "field_surveyed",
        },
        accessibility_result={
            "state": "disconnected",
            "straight_line_distance_m": 3200.0,
            "network_distance_m": None,
            "estimated_travel_time_min": None,
            "e2sfca_score": None,
            "e2sfca_state": "disconnected",
            "nearest_facility_name": "Block PHC",
            "travel_mode": "motorized",
            "season_mode": "monsoon",
            "methodology_version_code": "v1.0-phase6",
        },
    )
    assert res_acc["finding_status"] == "suspected_gap"
    assert res_acc["gap_type"] == "accessibility_deficiency"
    assert res_acc["severity_score"] is not None and res_acc["severity_score"] >= 50.0

    # No gap when verified facility has good approved condition, ample capacity & E2SFCA
    fac_ok = {
        "id": uuid.uuid4(),
        "facility_name": "Model Health Centre",
        "operational_status": "operational",
        "physical_condition": "good",
        "verification_status": "verified",
        "epistemic_classification": "field_surveyed",
        "capacity_metrics": {"beds": 10},
        "latest_approved_assessment": {
            "assessment_date": "2026-11-15",
            "structural_condition": "good",
            "functional_condition": "fully_functional",
            "operational_readiness": "ready",
            "condition_score": 92.0,
            "critical_defects": [],
        },
        "latest_draft_assessment": None,
    }
    res_ok = evaluate_village_category_gap(
        village=_base_village(),
        category=_health_cat(),
        norm=DEFAULT_PLAIN_CATEGORY_NORMS["healthcare"],
        weights=DEFAULT_SEVERITY_WEIGHTS,
        methodology_version_code="v1.0-phase7-plain",
        terrain_profile="plain",
        local_facilities=[fac_ok],
        regional_facilities_inventoried_count=1,
        population={
            "total_population": 1200,
            "reference_year": 2025,
            "is_outdated": False,
            "source_name": "Survey",
            "verification_status": "verified",
            "epistemic_classification": "field_surveyed",
        },
        accessibility_result={
            "state": "calculated",
            "straight_line_distance_m": 400.0,
            "network_distance_m": 500.0,
            "estimated_travel_time_min": 5.0,
            "e2sfca_score": 8.0,
            "e2sfca_state": "calculated",
            "nearest_facility_name": "Model Health Centre",
            "travel_mode": "motorized",
            "season_mode": "dry",
            "methodology_version_code": "v1.0-phase6",
        },
    )
    assert res_ok["finding_status"] == "no_identified_gap"
    assert res_ok["gap_type"] == "none"
    assert res_ok["severity_score"] == 0.0
    assert res_ok["severity_band"] == "none"
