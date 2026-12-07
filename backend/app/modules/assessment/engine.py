"""Transparent Phase 5 facility scoring & epistemic confidence calculation engine."""

from datetime import UTC, date, datetime
from typing import Any

from app.models.assessment import AssessmentCriterion
from app.models.infrastructure import Facility

STRUCTURAL_SCORE_MAP: dict[str, float] = {
    "excellent": 100.0,
    "good": 82.0,
    "fair": 60.0,
    "poor": 35.0,
    "critical": 15.0,
}

FUNCTIONAL_SCORE_MAP: dict[str, float] = {
    "fully_functional": 100.0,
    "partially_functional": 55.0,
    "non_functional": 10.0,
}

READINESS_MAP: dict[str, float] = {
    "ready": 100.0,
    "partially_ready": 55.0,
    "not_ready": 15.0,
}

OP_STATUS_READINESS_MAP: dict[str, float] = {
    "operational": 100.0,
    "partially_operational": 55.0,
    "temporarily_non_operational": 15.0,
    "under_construction": 10.0,
    "permanently_closed": 0.0,
}

AUTHORITY_SCORE_MAP: dict[str, float] = {
    "official_verified": 1.0,
    "field_surveyed": 0.85,
    "official_unverified_recent": 0.72,
    "official_outdated": 0.60,
    "user_submitted": 0.50,
    "estimated": 0.40,
    "unavailable": 0.15,
}


def _evaluate_criterion_value(
    crit: AssessmentCriterion,
    raw_value: Any,
) -> tuple[float | None, str]:
    """Score a single criterion cleanly without substituting missing values with 0."""
    if raw_value is None or raw_value == "":
        return None, "missing"

    dt = crit.data_type
    th = crit.threshold_json or {}

    if dt == "boolean":
        expected = bool(th.get("expected", True))
        matched = bool(raw_value) is expected
        return (100.0 if matched else 20.0), ("meets_threshold" if matched else "below_threshold")

    if dt == "rating_1_5":
        try:
            num = float(raw_value)
        except (TypeError, ValueError):
            return None, "invalid_value"
        clamped = max(1.0, min(5.0, num))
        score = round(((clamped - 1.0) / 4.0) * 100.0, 2)
        min_pass = float(th.get("min_pass", 3))
        return score, ("meets_threshold" if clamped >= min_pass else "below_threshold")

    if dt in {"integer", "number"}:
        try:
            num = float(raw_value)
        except (TypeError, ValueError):
            return None, "invalid_value"
        if "min_lpcd" in th:
            target = float(th["min_lpcd"])
            ratio = min(1.0, num / target) if target > 0 else 1.0
            status = "meets_threshold" if num >= target else "below_threshold"
            return round(ratio * 100.0, 2), status
        if "min_hours" in th:
            target = float(th["min_hours"])
            ratio = min(1.0, num / target) if target > 0 else 1.0
            status = "meets_threshold" if num >= target else "below_threshold"
            return round(ratio * 100.0, 2), status
        if "min_staff" in th:
            target = float(th["min_staff"])
            return (100.0 if num >= target else 25.0), (
                "meets_threshold" if num >= target else "below_threshold"
            )
        return (100.0 if num > 0 else 30.0), ("recorded_positive" if num > 0 else "zero_observed")

    return 75.0, "qualitative_recorded"


def evaluate_facility_assessment(
    *,
    facility: Facility,
    criteria: list[AssessmentCriterion],
    methodology_version_code: str,
    assessment_date: date,
    structural_condition: str,
    functional_condition: str,
    operational_readiness: str,
    maintenance_requirement: str,
    observations: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
    verification_status: str,
    critical_defects: list[str],
    has_conflicting_sources: bool,
) -> dict[str, Any]:
    """Compute explainable condition, readiness, and independent confidence metrics."""
    criteria_breakdown: list[dict[str, Any]] = []
    weighted_sum = 0.0
    weight_total = 0.0
    observed_criteria_count = 0

    applicable_criteria = [
        c
        for c in criteria
        if not c.applicable_facility_type_codes
        or facility.facility_type.code in c.applicable_facility_type_codes
    ]

    for c in applicable_criteria:
        val = observations.get(c.criterion_code)
        c_score, eval_state = _evaluate_criterion_value(c, val)
        if c_score is not None:
            observed_criteria_count += 1
        w = float(c.weight) if c.weight is not None else 0.0
        contribution = round(c_score * w, 2) if (c_score is not None and w > 0) else None
        if contribution is not None:
            weighted_sum += contribution
            weight_total += w

        criteria_breakdown.append(
            {
                "criterion_code": c.criterion_code,
                "criterion_name": c.name,
                "measured_value": val,
                "unit": c.unit,
                "status": eval_state,
                "criterion_score": c_score,
                "weight": c.weight,
                "weighted_contribution": contribution,
                "threshold": c.threshold_json,
                "threshold_authority_type": c.threshold_authority_type,
                "threshold_source": c.threshold_source,
                "threshold_publication_date": (
                    c.threshold_publication_date.isoformat()
                    if c.threshold_publication_date
                    else None
                ),
            }
        )

    # Condition score: combines structural/functional observations + criterion rubric where present
    struct_val = STRUCTURAL_SCORE_MAP.get(structural_condition)
    func_val = FUNCTIONAL_SCORE_MAP.get(functional_condition)
    criteria_pct = round(weighted_sum / weight_total, 2) if weight_total > 0 else None

    cond_components: list[tuple[str, float, float]] = []
    if struct_val is not None:
        cond_components.append(("structural_condition", struct_val, 0.40))
    if func_val is not None:
        cond_components.append(("functional_condition", func_val, 0.30))
    if criteria_pct is not None:
        cond_components.append(("template_criteria", criteria_pct, 0.30))

    if cond_components:
        total_cw = sum(w for _, _, w in cond_components)
        raw_cond = sum(val * w for _, val, w in cond_components) / total_cw
        defect_penalty = min(25.0, len(critical_defects) * 10.0)
        condition_score: float | None = round(max(0.0, raw_cond - defect_penalty), 2)
    else:
        condition_score = None

    # Operational readiness score: distinct from physical condition
    ready_val = READINESS_MAP.get(operational_readiness)
    op_val = OP_STATUS_READINESS_MAP.get(facility.operational_status)
    ready_components: list[tuple[str, float, float]] = []
    if ready_val is not None:
        ready_components.append(("assessed_operational_readiness", ready_val, 0.60))
    if op_val is not None:
        ready_components.append(("facility_operational_status", op_val, 0.40))

    if ready_components:
        total_rw = sum(w for _, _, w in ready_components)
        readiness_score: float | None = round(
            sum(val * w for _, val, w in ready_components) / total_rw, 2
        )
    else:
        readiness_score = None

    if verification_status == "rejected":
        score_status = "pending_verification"
    elif condition_score is None and readiness_score is None:
        score_status = "insufficient_data"
    else:
        score_status = "calculated"

    # Independent epistemic confidence (reflects evidence & reliability, NOT facility condition)
    auth_score = AUTHORITY_SCORE_MAP.get(facility.epistemic_classification, 0.45)
    verif_score = {
        "verified": 1.0,
        "pending_verification": 0.55,
        "unverified": 0.35,
        "rejected": 0.10,
    }.get(verification_status, 0.35)

    age_days = max(0, (datetime.now(UTC).date() - assessment_date).days)
    if age_days <= 180:
        freshness_score = 1.0
    elif age_days <= 365:
        freshness_score = 0.80
    elif age_days <= 730:
        freshness_score = 0.55
    else:
        freshness_score = 0.30

    total_crit = len(applicable_criteria)
    completeness_ratio = (observed_criteria_count / total_crit) if total_crit > 0 else 0.0
    evidence_score = min(1.0, len(evidence_refs) * 0.5)
    if has_conflicting_sources:
        evidence_score = max(0.0, evidence_score - 0.40)

    confidence_score = round(
        0.25 * auth_score
        + 0.25 * verif_score
        + 0.20 * freshness_score
        + 0.15 * completeness_ratio
        + 0.15 * evidence_score,
        3,
    )

    if observed_criteria_count == 0 and structural_condition == "not_assessed":
        confidence_tier = "insufficient"
    elif (
        confidence_score >= 0.78
        and not has_conflicting_sources
        and verification_status == "verified"
    ):
        confidence_tier = "high"
    elif confidence_score >= 0.50:
        confidence_tier = "medium"
    else:
        confidence_tier = "low"

    return {
        "condition_score": condition_score,
        "readiness_score": readiness_score,
        "score_status": score_status,
        "score_breakdown_json": {
            "methodology_version_code": methodology_version_code,
            "calculation_date": datetime.now(UTC).isoformat(),
            "structural_condition": structural_condition,
            "functional_condition": functional_condition,
            "operational_readiness": operational_readiness,
            "maintenance_requirement": maintenance_requirement,
            "facility_operational_status": facility.operational_status,
            "critical_defects_penalty": min(25.0, len(critical_defects) * 10.0),
            "criteria_evaluated": f"{observed_criteria_count}/{total_crit}",
            "criteria": criteria_breakdown,
        },
        "confidence_score": confidence_score,
        "confidence_tier": confidence_tier,
        "confidence_breakdown_json": {
            "source_authority": round(auth_score, 3),
            "verification_factor": round(verif_score, 3),
            "freshness_factor": round(freshness_score, 3),
            "criteria_completeness": round(completeness_ratio, 3),
            "evidence_and_agreement": round(evidence_score, 3),
            "assessment_age_days": age_days,
            "evidence_count": len(evidence_refs),
            "has_conflicting_sources": has_conflicting_sources,
        },
    }
