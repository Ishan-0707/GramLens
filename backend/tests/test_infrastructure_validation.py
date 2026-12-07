"""Unit tests for Phase 4 taxonomy attributes, capacity validation, and data-quality checks."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.exceptions import AppError
from app.models.infrastructure import InfrastructureCategory, InfrastructureFacilityType
from app.modules.infrastructure.schemas import CapacityMetricInput
from app.modules.infrastructure.validation import (
    compute_data_quality,
    validate_and_normalize_capacity_metrics,
    validate_facility_attributes,
)


def _sample_education_cat() -> tuple[InfrastructureCategory, InfrastructureFacilityType]:
    cat = InfrastructureCategory(
        code="education",
        name="Education",
        attribute_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "udise_code": {"type": "string", "maxLength": 32},
                "has_electricity": {"type": "boolean"},
            },
        },
        capacity_metrics_schema=[
            {
                "key": "classrooms",
                "label": "Usable Classrooms",
                "unit": "rooms",
                "value_type": "integer",
                "min": 0,
            },
            {
                "key": "enrolment_capacity",
                "label": "Enrolment Capacity",
                "unit": "students",
                "value_type": "integer",
                "min": 0,
            },
        ],
    )
    ft = InfrastructureFacilityType(code="primary_school", name="Primary School")
    return cat, ft


def test_validate_facility_attributes_rejects_unknown_keys() -> None:
    cat, ft = _sample_education_cat()
    ok = validate_facility_attributes({"udise_code": "210101", "has_electricity": True}, cat, ft)
    assert ok["udise_code"] == "210101"

    with pytest.raises(AppError) as exc_info:
        validate_facility_attributes({"unexpected_prop": 123}, cat, ft)
    assert exc_info.value.code == "INVALID_FACILITY_ATTRIBUTES"


def test_capacity_validation_keeps_unknown_omitted_and_rejects_bad_units() -> None:
    cat, _ = _sample_education_cat()

    # Unknown / blank metrics are omitted cleanly instead of coerced to zero
    res = validate_and_normalize_capacity_metrics(
        [
            CapacityMetricInput(metric_key="classrooms", numeric_value=6, unit="rooms"),
            CapacityMetricInput(
                metric_key="enrolment_capacity", numeric_value=None, text_value=None
            ),
        ],
        cat,
    )
    assert len(res) == 1
    assert res[0]["metric_key"] == "classrooms"
    assert res[0]["numeric_value"] == 6

    with pytest.raises(AppError) as unit_err:
        validate_and_normalize_capacity_metrics(
            [CapacityMetricInput(metric_key="classrooms", numeric_value=4, unit="beds")],
            cat,
        )
    assert unit_err.value.code == "INCONSISTENT_MEASUREMENT_UNIT"

    with pytest.raises(AppError) as float_err:
        validate_and_normalize_capacity_metrics(
            [CapacityMetricInput(metric_key="classrooms", numeric_value=4.5, unit="rooms")],
            cat,
        )
    assert float_err.value.code == "INVALID_CAPACITY_VALUE"


def test_compute_data_quality_flags_missing_and_stale_without_adequacy_scoring() -> None:
    status_partial, issues_partial = compute_data_quality(
        latitude=None,
        longitude=None,
        external_identifier=None,
        operational_status="unknown",
        physical_condition="not_assessed",
        verification_status="pending_verification",
        last_verified_at=None,
        has_provenance=True,
        has_conflict=False,
    )
    assert status_partial == "partial"
    assert "missing_coordinates" in issues_partial
    assert "operational_status_unknown" in issues_partial
    assert "physical_condition_not_assessed" in issues_partial

    stale_date = datetime.now(UTC) - timedelta(days=400)
    status_conflict, issues_conflict = compute_data_quality(
        latitude=20.1,
        longitude=78.1,
        external_identifier="EXT-1",
        operational_status="operational",
        physical_condition="good",
        verification_status="verified",
        last_verified_at=stale_date,
        has_provenance=True,
        has_conflict=True,
    )
    assert status_conflict == "needs_review"
    assert "stale_verification_date" in issues_conflict
    assert "conflicting_source_observations" in issues_conflict
