"""Pure unit tests for Phase 5 assessment scoring, confidence, and capacity/demand rules."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

from app.modules.assessment.capacity_demand import compute_village_capacity_demand_metrics
from app.modules.assessment.engine import evaluate_facility_assessment


def _make_criterion(
    code: str,
    name: str,
    data_type: str,
    *,
    weight: float = 0.5,
    threshold: dict | None = None,
    authority: str = "gramlens_assessment_rule",
    applicable_types: list[str] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        criterion_code=code,
        name=name,
        data_type=data_type,
        unit=None,
        weight=weight,
        threshold_json=threshold or {},
        threshold_authority_type=authority,
        threshold_source="Test norm" if authority == "official_standard" else None,
        threshold_publication_date=date(2024, 1, 1) if authority == "official_standard" else None,
        applicable_facility_type_codes=applicable_types or [],
    )


def _make_facility(
    name: str = "Test School",
    cat_code: str = "education",
    type_code: str = "primary_school",
    op_status: str = "operational",
    epistemic: str = "official_verified",
    capacity_metrics: list[tuple[str, float]] | None = None,
    households_served: int | None = None,
) -> SimpleNamespace:
    now = datetime.now(UTC)
    return SimpleNamespace(
        facility_name=name,
        category=SimpleNamespace(code=cat_code),
        facility_type=SimpleNamespace(code=type_code),
        operational_status=op_status,
        epistemic_classification=epistemic,
        capacity_metrics=[
            SimpleNamespace(metric_key=k, numeric_value=v)
            for k, v in (capacity_metrics or [])
        ],
        service_coverages=(
            [
                SimpleNamespace(
                    households_served=households_served,
                    created_at=now,
                    source_name="JJM Extract",
                )
            ]
            if households_served is not None
            else []
        ),
    )


def test_assessment_scoring_separates_condition_readiness_and_confidence() -> None:
    fac = _make_facility(op_status="operational", epistemic="official_verified")
    criteria = [
        _make_criterion("drinking_water", "Safe Water", "boolean", weight=0.5),
        _make_criterion(
            "toilet_score", "Toilets", "rating_1_5", weight=0.5, threshold={"min_pass": 3}
        ),
    ]
    res = evaluate_facility_assessment(
        facility=fac,  # type: ignore[arg-type]
        criteria=criteria,  # type: ignore[arg-type]
        methodology_version_code="v1.0-phase5",
        assessment_date=datetime.now(UTC).date(),
        structural_condition="good",
        functional_condition="fully_functional",
        operational_readiness="ready",
        maintenance_requirement="routine",
        observations={"drinking_water": True, "toilet_score": 5},
        evidence_refs=[
            {"label": "Inspect", "url_or_ref": "ref://1"},
            {"label": "Photo", "url_or_ref": "ref://2"},
        ],
        verification_status="verified",
        critical_defects=[],
        has_conflicting_sources=False,
    )
    assert res["score_status"] == "calculated"
    assert res["condition_score"] is not None and res["condition_score"] >= 90.0
    assert res["readiness_score"] == 100.0
    assert res["confidence_tier"] == "high"
    assert res["confidence_score"] >= 0.85


def test_missing_observations_reduce_confidence_without_zero_substitution() -> None:
    fac = _make_facility(op_status="unknown", epistemic="user_submitted")
    criteria = [
        _make_criterion("c1", "Building", "rating_1_5", weight=0.5),
        _make_criterion("c2", "Electricity", "boolean", weight=0.5),
    ]
    res = evaluate_facility_assessment(
        facility=fac,  # type: ignore[arg-type]
        criteria=criteria,  # type: ignore[arg-type]
        methodology_version_code="v1.0-phase5",
        assessment_date=datetime.now(UTC).date() - timedelta(days=900),
        structural_condition="not_assessed",
        functional_condition="not_assessed",
        operational_readiness="not_assessed",
        maintenance_requirement="not_assessed",
        observations={},
        evidence_refs=[],
        verification_status="unverified",
        critical_defects=[],
        has_conflicting_sources=True,
    )
    assert res["condition_score"] is None
    assert res["readiness_score"] is None
    assert res["score_status"] == "insufficient_data"
    assert res["confidence_tier"] == "insufficient"


def test_critical_defect_penalty_and_numeric_threshold_rules() -> None:
    fac = _make_facility(cat_code="drinking_water", type_code="piped_water_scheme")
    criteria = [
        _make_criterion(
            "water_lpcd",
            "Supply LPCD",
            "number",
            weight=1.0,
            threshold={"min_lpcd": 55},
            authority="official_standard",
        )
    ]
    res = evaluate_facility_assessment(
        facility=fac,  # type: ignore[arg-type]
        criteria=criteria,  # type: ignore[arg-type]
        methodology_version_code="v1.0-phase5",
        assessment_date=datetime.now(UTC).date(),
        structural_condition="good",
        functional_condition="fully_functional",
        operational_readiness="partially_ready",
        maintenance_requirement="major_repair",
        observations={"water_lpcd": 27.5},
        evidence_refs=[{"label": "Lab", "url_or_ref": "ref://lab"}],
        verification_status="pending_verification",
        critical_defects=["contamination_detected"],
        has_conflicting_sources=False,
    )
    assert res["score_breakdown_json"]["critical_defects_penalty"] == 10.0
    assert res["condition_score"] is not None
    assert res["condition_score"] < 80.0
    assert res["score_breakdown_json"]["criteria"][0]["status"] == "below_threshold"
    assert res["confidence_tier"] in {"low", "medium"}


def test_capacity_demand_metrics_handle_calculated_outdated_and_insufficient_states() -> None:
    edu = _make_facility(
        name="Gov School",
        cat_code="education",
        capacity_metrics=[("classrooms", 6), ("enrolled_students", 150), ("student_capacity", 180)],
    )
    water = _make_facility(
        name="RWSS Water",
        cat_code="drinking_water",
        households_served=180,
    )

    recent_pop = SimpleNamespace(
        reference_year=datetime.now(UTC).year - 1,
        epistemic_classification="field_surveyed",
        verification_status="verified",
        source_name="Gram Panchayat Survey",
        collection_date=date(2025, 2, 1),
        total_population=1200,
        household_count=240,
        school_age_population=200,
        healthcare_target_population=1200,
        drinking_water_households=240,
    )
    metrics_recent = {
        m["metric_code"]: m
        for m in compute_village_capacity_demand_metrics(
            facilities=[edu, water],  # type: ignore[list-item]
            population=recent_pop,  # type: ignore[arg-type]
            methodology_version_code="v1.0-phase5",
        )
    }
    assert metrics_recent["edu_classroom_capacity_vs_demand_pct"]["state"] == "calculated"
    assert metrics_recent["edu_classroom_capacity_vs_demand_pct"]["numeric_value"] == 90.0
    assert metrics_recent["edu_enrolment_utilization_pct"]["numeric_value"] == 83.33
    assert metrics_recent["water_household_coverage_pct"]["numeric_value"] == 75.0

    census_2011 = SimpleNamespace(
        reference_year=2011,
        epistemic_classification="official_outdated",
        verification_status="verified",
        source_name="Census 2011 PCA",
        collection_date=None,
        total_population=1000,
        household_count=200,
        school_age_population=180,
        healthcare_target_population=1000,
        drinking_water_households=200,
    )
    metrics_old = {
        m["metric_code"]: m
        for m in compute_village_capacity_demand_metrics(
            facilities=[edu, water],  # type: ignore[list-item]
            population=census_2011,  # type: ignore[arg-type]
            methodology_version_code="v1.0-phase5",
        )
    }
    assert metrics_old["edu_classroom_capacity_vs_demand_pct"]["state"] == "outdated_input"
    lims = " ".join(metrics_old["edu_classroom_capacity_vs_demand_pct"]["limitations"]).lower()
    assert "outdated" in lims

    metrics_missing = {
        m["metric_code"]: m
        for m in compute_village_capacity_demand_metrics(
            facilities=[edu],  # type: ignore[list-item]
            population=None,
            methodology_version_code="v1.0-phase5",
        )
    }
    assert metrics_missing["edu_classroom_capacity_vs_demand_pct"]["state"] == "insufficient_data"
    assert metrics_missing["edu_classroom_capacity_vs_demand_pct"]["numeric_value"] is None
