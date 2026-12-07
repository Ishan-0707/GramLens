"""Validation & non-adequacy data-quality helpers for Phase 4 infrastructure management."""

import copy
from datetime import UTC, datetime, timedelta
from typing import Any

import jsonschema
from fastapi import status

from app.core.exceptions import AppError
from app.models.infrastructure import InfrastructureCategory, InfrastructureFacilityType
from app.modules.infrastructure.schemas import CapacityMetricInput


def validate_facility_attributes(
    attributes: dict[str, Any],
    category: InfrastructureCategory,
    facility_type: InfrastructureFacilityType,
) -> dict[str, Any]:
    """Validate category/type-specific attributes JSONB against configured JSON Schemas."""
    schema: dict[str, Any] = copy.deepcopy(category.attribute_schema or {"type": "object"})
    if facility_type.extra_attribute_schema:
        extra_props = facility_type.extra_attribute_schema.get("properties", {})
        schema.setdefault("properties", {}).update(extra_props)
        if facility_type.extra_attribute_schema.get("additionalProperties") is True:
            schema["additionalProperties"] = True

    try:
        jsonschema.validate(instance=attributes, schema=schema)
    except jsonschema.ValidationError as exc:
        field_path = ".".join(str(p) for p in exc.path) if exc.path else "attributes"
        raise AppError(
            code="INVALID_FACILITY_ATTRIBUTES",
            message=(
                f"Facility attributes failed schema check for category "
                f"'{category.code}': {exc.message}"
            ),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            details=[{"field": field_path, "issue": exc.message}],
        ) from exc
    return attributes


def validate_and_normalize_capacity_metrics(
    metrics: list[CapacityMetricInput],
    category: InfrastructureCategory,
) -> list[dict[str, Any]]:
    """Validate category-appropriate capacity metrics without coercing missing values to zero."""
    schema_defs: dict[str, dict[str, Any]] = {
        str(item["key"]): item
        for item in (category.capacity_metrics_schema or [])
        if isinstance(item, dict) and item.get("key")
    }

    normalized: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for m in metrics:
        key = m.metric_key.strip()
        if key in seen_keys:
            raise AppError(
                code="DUPLICATE_CAPACITY_METRIC",
                message=f"Duplicate capacity metric '{key}' in request.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        seen_keys.add(key)

        definition = schema_defs.get(key)
        # Skip empty unknown metrics cleanly rather than fabricating zeros
        if m.numeric_value is None and (m.text_value is None or not m.text_value.strip()):
            continue

        if definition:
            val_type = definition.get("value_type", "number")
            expected_unit = definition.get("unit")
            label = m.metric_label or str(definition.get("label") or key)
            unit = m.unit or expected_unit

            if (
                expected_unit
                and m.unit
                and m.unit.strip().lower() != str(expected_unit).strip().lower()
            ):
                raise AppError(
                    code="INCONSISTENT_MEASUREMENT_UNIT",
                    message=(f"Metric '{key}' expects unit '{expected_unit}', got '{m.unit}'."),
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )

            if val_type in {"integer", "number"}:
                if m.numeric_value is None:
                    raise AppError(
                        code="INVALID_CAPACITY_VALUE",
                        message=f"Capacity metric '{key}' requires a numeric value.",
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    )
                min_val = definition.get("min")
                if min_val is not None and m.numeric_value < float(min_val):
                    raise AppError(
                        code="INVALID_CAPACITY_VALUE",
                        message=f"Metric '{key}' must be >= {min_val}.",
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    )
                if val_type == "integer" and not float(m.numeric_value).is_integer():
                    raise AppError(
                        code="INVALID_CAPACITY_VALUE",
                        message=f"Metric '{key}' requires a whole integer value.",
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    )
        else:
            label = m.metric_label or key.replace("_", " ").title()
            unit = m.unit

        normalized.append(
            {
                "metric_key": key,
                "metric_label": label,
                "numeric_value": m.numeric_value,
                "text_value": m.text_value.strip() if m.text_value else None,
                "unit": unit,
                "measurement_date": m.measurement_date,
            }
        )

    return normalized


def compute_data_quality(
    *,
    latitude: float | None,
    longitude: float | None,
    external_identifier: str | None,
    operational_status: str,
    physical_condition: str,
    verification_status: str,
    last_verified_at: datetime | None,
    has_provenance: bool,
    has_conflict: bool = False,
) -> tuple[str, list[str]]:
    """Evaluate strictly Phase 4 record completeness & freshness (never adequacy scoring)."""
    issues: list[str] = []

    if latitude is None or longitude is None:
        issues.append("missing_coordinates")
    if not external_identifier:
        issues.append("missing_external_identifier")
    if operational_status == "unknown":
        issues.append("operational_status_unknown")
    if physical_condition == "not_assessed":
        issues.append("physical_condition_not_assessed")
    if not has_provenance:
        issues.append("missing_source_provenance")
    if verification_status in {"unverified", "pending_verification"}:
        issues.append("verification_incomplete")
    elif verification_status == "rejected":
        issues.append("verification_rejected")
    elif verification_status == "outdated":
        issues.append("verification_outdated")

    if last_verified_at is not None:
        ref = last_verified_at if last_verified_at.tzinfo else last_verified_at.replace(tzinfo=UTC)
        if datetime.now(UTC) - ref > timedelta(days=365):
            issues.append("stale_verification_date")

    if has_conflict:
        issues.append("conflicting_source_observations")

    if has_conflict or "missing_source_provenance" in issues or verification_status == "rejected":
        quality_status = "needs_review"
    elif len(issues) == 0:
        quality_status = "complete"
    else:
        quality_status = "partial"

    return quality_status, issues
