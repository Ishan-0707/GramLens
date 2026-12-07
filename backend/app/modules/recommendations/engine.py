"""Pure deterministic Phase 8 recommendation generation & MCDA ranking engine."""

from dataclasses import dataclass, field
from typing import Any

from app.modules.recommendations.cost_estimation import estimate_intervention_cost

FEASIBILITY_BY_INTERVENTION: dict[str, float] = {
    "operational_restoration": 95.0,
    "capacity_enhancement": 85.0,
    "facility_rehabilitation": 80.0,
    "coverage_improvement": 75.0,
    "facility_expansion": 75.0,
    "accessibility_improvement": 65.0,
    "new_construction": 55.0,
    "other_intervention": 40.0,
}

PRIORITY_ELIGIBLE_STATUSES = ("confirmed_need", "suspected_need")


@dataclass(frozen=True)
class GapCandidateInput:
    """Normalized input extracted from a Phase 7 VillageInfrastructureGap row."""

    source_gap_id: Any
    village_id: Any
    village_name: str
    category_id: Any
    facility_category_code: str
    facility_category_name: str
    primary_facility_id: Any | None
    primary_facility_name: str | None
    finding_status: str
    gap_type: str
    triggered_dimensions: list[str]
    severity_score: float | None
    severity_band: str
    population_total: int | None
    demand_value: float | None
    supply_value: float | None
    deficit_value: float | None
    travel_time_minutes: float | None
    network_distance_m: float | None
    e2sfca_score: float | None
    facility_condition_score: float | None
    confidence_score: float
    confidence_tier: str
    missing_or_outdated_inputs: list[str]
    norm_used: dict[str, Any]
    village_lon: float | None = None
    village_lat: float | None = None
    facility_lon: float | None = None
    facility_lat: float | None = None
    capacity_unit: str | None = None
    is_synthetic: bool = False


@dataclass
class GeneratedRecommendation:
    """Deterministic recommendation output ready for persistence or unit verification."""

    source_gap_id: Any
    village_id: Any
    village_name: str
    category_id: Any
    facility_category_code: str
    target_facility_id: Any | None
    eligibility_status: str
    intervention_category: str
    intervention_title: str
    mutual_exclusion_group_key: str
    priority_score: float | None
    priority_rank: int | None
    priority_band: str
    expected_beneficiaries: int | None
    target_capacity_delta: float | None
    capacity_unit: str | None
    estimated_travel_time_gain_min: float | None
    indicative_cost_inr: float | None
    cost_status: str
    cost_breakdown_json: dict[str, Any]
    proposed_lon: float | None
    proposed_lat: float | None
    is_proposed_simulated: bool
    confidence_score: float
    confidence_tier: str
    rationale_summary: str
    traceability_json: dict[str, Any] = field(default_factory=dict)
    is_synthetic: bool = False


def _priority_band(score: float | None, eligibility_status: str) -> str:
    if eligibility_status == "insufficient_evidence":
        return "deferred_evidence"
    if eligibility_status in ("not_eligible", "no_intervention_identified") or score is None:
        return "none"
    if score >= 80.0:
        return "critical_priority"
    if score >= 60.0:
        return "high_priority"
    if score >= 40.0:
        return "medium_priority"
    return "low_priority"


def _compute_priority_score(
    *,
    gap: GapCandidateInput,
    intervention_category: str,
    eligibility_status: str,
    multi_sector_gap_count: int,
    weights: dict[str, Any],
) -> tuple[float | None, dict[str, Any]]:
    if eligibility_status not in PRIORITY_ELIGIBLE_STATUSES:
        return None, {
            "scored": False,
            "reason": f"Not scored because eligibility_status='{eligibility_status}'.",
        }

    w_sev = float(weights.get("severity", 0.35))
    w_pop = float(weights.get("population", 0.25))
    w_acc = float(weights.get("accessibility_equity", 0.20))
    w_multi = float(weights.get("multi_sector", 0.10))
    w_feas = float(weights.get("feasibility", 0.10))
    w_sum = w_sev + w_pop + w_acc + w_multi + w_feas
    if w_sum <= 0:
        w_sev, w_pop, w_acc, w_multi, w_feas, w_sum = 0.35, 0.25, 0.20, 0.10, 0.10, 1.0

    sev_comp = float(gap.severity_score) if gap.severity_score is not None else 50.0
    if gap.population_total is not None and gap.population_total > 0:
        target_scale = float(gap.norm_used.get("target_population_per_facility") or 3000.0)
        pop_comp = min(100.0, (float(gap.population_total) / max(500.0, target_scale)) * 100.0)
    else:
        pop_comp = 35.0

    max_tt = float(gap.norm_used.get("max_travel_time_minutes") or 30.0)
    if gap.travel_time_minutes is not None:
        acc_comp = min(100.0, (float(gap.travel_time_minutes) / max(5.0, max_tt)) * 60.0)
    elif gap.gap_type in ("missing_facility", "accessibility_deficiency"):
        acc_comp = 80.0
    else:
        acc_comp = 35.0
    if gap.e2sfca_score is not None and gap.e2sfca_score < 1.0:
        acc_comp = min(100.0, acc_comp + (1.0 - max(0.0, gap.e2sfca_score)) * 25.0)

    multi_comp = min(100.0, float(max(1, multi_sector_gap_count)) * 25.0)
    feas_comp = FEASIBILITY_BY_INTERVENTION.get(intervention_category, 50.0)

    raw = (
        w_sev * sev_comp
        + w_pop * pop_comp
        + w_acc * acc_comp
        + w_multi * multi_comp
        + w_feas * feas_comp
    ) / w_sum

    epistemic_multiplier = 0.85 if eligibility_status == "suspected_need" else 1.0
    final_score = round(max(0.0, min(100.0, raw * epistemic_multiplier)), 2)

    return final_score, {
        "scored": True,
        "weights": {
            "severity": round(w_sev / w_sum, 4),
            "population": round(w_pop / w_sum, 4),
            "accessibility_equity": round(w_acc / w_sum, 4),
            "multi_sector": round(w_multi / w_sum, 4),
            "feasibility": round(w_feas / w_sum, 4),
        },
        "components": {
            "severity": round(sev_comp, 2),
            "population": round(pop_comp, 2),
            "accessibility_equity": round(acc_comp, 2),
            "multi_sector": round(multi_comp, 2),
            "feasibility": round(feas_comp, 2),
        },
        "epistemic_multiplier": epistemic_multiplier,
        "authority_type": "gramlens_assessment_rule",
    }


def _select_primary_and_alternative_interventions(
    gap: GapCandidateInput,
    rules: dict[str, Any],
    include_alternatives: bool,
) -> list[tuple[str, str, bool, float | None, str]]:
    """Return candidate tuples (category, title, uses_existing, tt_gain_min, why_reason)."""
    cat_code = gap.facility_category_code
    default_names = dict(rules.get("default_facility_names") or {})
    new_tt_map = dict(rules.get("expected_travel_time_by_new_construction_min") or {})
    unit_label = default_names.get(cat_code, gap.facility_category_name)
    fac_label = gap.primary_facility_name or f"Existing {gap.facility_category_name} Facility"

    new_tt_target = float(new_tt_map.get(cat_code, 12.0))
    tt_gain_new = (
        round(max(0.0, float(gap.travel_time_minutes) - new_tt_target), 2)
        if gap.travel_time_minutes is not None
        else 15.0
    )

    if gap.finding_status == "no_identified_gap":
        return [
            (
                "other_intervention",
                f"Maintain Routine Operations — {gap.village_name} ({gap.facility_category_name})",
                gap.primary_facility_id is not None,
                0.0,
                "No deficiency detected under methodology norms; maintain verification.",
            )
        ]

    if gap.finding_status in ("insufficient_data", "not_assessed"):
        return [
            (
                "other_intervention",
                f"Field Verification & Survey — {gap.village_name} ({gap.facility_category_name})",
                gap.primary_facility_id is not None,
                None,
                (
                    "Capital investment cannot be prioritized until missing inputs "
                    f"({', '.join(gap.missing_or_outdated_inputs) or 'baseline'}) are verified."
                ),
            )
        ]

    gtype = gap.gap_type
    has_fac = gap.primary_facility_id is not None

    if gtype == "non_operational_facility" and has_fac:
        items = [
            (
                "operational_restoration",
                f"Restore Operations at {fac_label} ({gap.village_name})",
                True,
                0.0,
                (
                    f"Existing asset ({fac_label}) in {gap.village_name} is non-operational. "
                    "Restoring staffing and utilities avoids redundant greenfield construction."
                ),
            )
        ]
        return items

    if gtype == "poor_condition" and has_fac:
        items = [
            (
                "facility_rehabilitation",
                f"Structural & Service Rehabilitation of {fac_label} ({gap.village_name})",
                True,
                0.0,
                (
                    f"Existing asset ({fac_label}) scored below condition norm "
                    f"({gap.facility_condition_score or 'low'}). "
                    "Targeted rehabilitation upgrades quality faster than greenfield build."
                ),
            )
        ]
        if include_alternatives:
            items.append(
                (
                    "new_construction",
                    f"Alternative: Replace with New {unit_label} in {gap.village_name}",
                    False,
                    tt_gain_new,
                    (
                        "Mutually exclusive replacement alternative if engineering audit finds "
                        f"{fac_label} beyond economical repair."
                    ),
                )
            )
        return items

    if gtype == "insufficient_capacity" and has_fac:
        items = [
            (
                "facility_expansion",
                f"Expand Capacity of {fac_label} ({gap.village_name})",
                True,
                0.0,
                (
                    f"Facility ({fac_label}) is reachable within norms but under-capacitated. "
                    "Expanding existing infrastructure saves land and recurring overhead."
                ),
            )
        ]
        if include_alternatives:
            items.append(
                (
                    "capacity_enhancement",
                    f"Alternative: Equipment & Staffing Augmentation at {fac_label}",
                    True,
                    0.0,
                    "Mutually exclusive non-civil capacity boost if physical space already exists.",
                )
            )
        return items

    if gtype == "insufficient_coverage" and has_fac:
        items = [
            (
                "coverage_improvement",
                f"Extend Service Coverage & Outreach from {fac_label} ({gap.village_name})",
                True,
                4.0,
                (
                    "Existing asset has footprint shortfall; extending catchment coverage and "
                    "feeder outreach resolves exclusion cost-effectively."
                ),
            )
        ]
        if include_alternatives:
            items.append(
                (
                    "new_construction",
                    f"Alternative: Construct Satellite {unit_label} for {gap.village_name}",
                    False,
                    tt_gain_new,
                    (
                        "Mutually exclusive greenfield satellite alternative if terrain prevents "
                        "catchment extension."
                    ),
                )
            )
        return items

    if gtype == "accessibility_deficiency":
        gain_link = (
            round(max(2.0, float(gap.travel_time_minutes) * 0.4), 2)
            if gap.travel_time_minutes is not None
            else 10.0
        )
        if cat_code == "roads_transport":
            return [
                (
                    "accessibility_improvement",
                    f"All-Weather Feeder Road & Transit Upgrade — {gap.village_name}",
                    has_fac,
                    gain_link,
                    (
                        "Direct road-network connectivity deficiency requires physical "
                        "all-weather feeder improvement."
                    ),
                )
            ]
        items = [
            (
                "accessibility_improvement",
                f"Last-Mile Link — {gap.village_name} ({gap.facility_category_name})",
                has_fac,
                gain_link,
                (
                    "Nearest operational facility is outside travel-time norm; last-mile feeder "
                    "improvement reduces reachability barriers without duplicating fixed assets."
                ),
            )
        ]
        if include_alternatives:
            items.append(
                (
                    "new_construction",
                    f"Alternative: Construct Local {unit_label} in {gap.village_name}",
                    False,
                    tt_gain_new,
                    (
                        "Mutually exclusive new facility option if travel-time barrier exceeds "
                        "road upgrade feasibility."
                    ),
                )
            )
        return items

    if gtype == "multi_factor_deficit" and has_fac:
        items = [
            (
                "facility_expansion",
                f"Integrated Expansion & Rehabilitation — {fac_label} ({gap.village_name})",
                True,
                3.0,
                (
                    "Multiple deficiencies co-occur around existing asset; combined expansion "
                    "and rehabilitation addresses capacity, condition, and coverage jointly."
                ),
            )
        ]
        if include_alternatives:
            items.append(
                (
                    "new_construction",
                    f"Alternative: New {unit_label} in {gap.village_name}",
                    False,
                    tt_gain_new,
                    "Mutually exclusive greenfield site alternative.",
                )
            )
        return items

    # missing_facility or no existing primary facility
    return [
        (
            "new_construction",
            f"Construct New {unit_label} in {gap.village_name}",
            False,
            tt_gain_new,
            (
                f"No adequate {gap.facility_category_name.lower()} serves {gap.village_name} "
                "within norms; greenfield siting establishes baseline service provision."
            ),
        )
    ]


def generate_recommendations_for_gaps(
    *,
    gaps: list[GapCandidateInput],
    priority_weights: dict[str, Any],
    intervention_rules: dict[str, Any],
    cost_norms: dict[str, Any],
    override_cost_norms: dict[str, Any] | None = None,
    include_alternatives: bool = True,
) -> list[GeneratedRecommendation]:
    """Generate ranked, traceable, mutually-exclusive-grouped Phase 8 recommendations."""
    multi_sector_counts: dict[Any, int] = {}
    for g in gaps:
        if g.finding_status in ("confirmed_gap", "suspected_gap"):
            multi_sector_counts[g.village_id] = multi_sector_counts.get(g.village_id, 0) + 1

    results: list[GeneratedRecommendation] = []
    for gap in gaps:
        if gap.finding_status == "no_identified_gap":
            elig = "no_intervention_identified"
        elif gap.finding_status in ("insufficient_data", "not_assessed"):
            elig = "insufficient_evidence"
        elif gap.finding_status == "suspected_gap":
            elig = "suspected_need"
        else:
            elig = "confirmed_need"

        candidates = _select_primary_and_alternative_interventions(
            gap, intervention_rules, include_alternatives
        )
        mutex_key = f"{gap.village_id}:{gap.facility_category_code}"

        for idx, (int_cat, title, uses_existing, tt_gain, why_text) in enumerate(candidates):
            prio_score, score_detail = _compute_priority_score(
                gap=gap,
                intervention_category=int_cat,
                eligibility_status=elig,
                multi_sector_gap_count=multi_sector_counts.get(gap.village_id, 1),
                weights=priority_weights,
            )

            expected_ben = (
                int(gap.population_total)
                if gap.population_total is not None and elig in PRIORITY_ELIGIBLE_STATUSES
                else None
            )
            if elig in PRIORITY_ELIGIBLE_STATUSES:
                if gap.deficit_value is not None and gap.deficit_value > 0:
                    cap_delta = round(float(gap.deficit_value), 2)
                elif (
                    gap.demand_value is not None
                    and gap.demand_value > 0
                    and int_cat == "new_construction"
                ):
                    cap_delta = round(float(gap.demand_value), 2)
                else:
                    cap_delta = None
            else:
                cap_delta = None

            cost_res = estimate_intervention_cost(
                facility_category_code=gap.facility_category_code,
                intervention_category=int_cat,
                target_capacity_delta=cap_delta,
                expected_beneficiaries=expected_ben,
                methodology_cost_norms=cost_norms,
                override_cost_norms=override_cost_norms,
            )

            # Proposed location: existing facility for upgrades, village centroid for greenfield
            if uses_existing and gap.facility_lon is not None and gap.facility_lat is not None:
                prop_lon, prop_lat = gap.facility_lon, gap.facility_lat
            else:
                prop_lon, prop_lat = gap.village_lon, gap.village_lat

            if elig == "no_intervention_identified":
                prop_lon, prop_lat = None, None

            traceability = {
                "is_primary_option": idx == 0,
                "mutual_exclusion_group_key": mutex_key,
                "1_source_gap_finding": gap.finding_status,
                "2_source_gap_type": gap.gap_type,
                "3_triggered_dimensions": list(gap.triggered_dimensions),
                "4_severity_and_priority_breakdown": {
                    "gap_severity_score": gap.severity_score,
                    "gap_severity_band": gap.severity_band,
                    "priority_calculation": score_detail,
                },
                "5_why_selected_vs_alternatives": why_text,
                "6_expected_beneficiaries_basis": (
                    f"Village target population ({expected_ben}) linked to verified observation."
                    if expected_ben is not None
                    else "Population observation unavailable — beneficiary count omitted."
                ),
                "7_cost_methodology_and_limitations": cost_res["cost_breakdown"],
                "8_expected_outcome_indicators": {
                    "target_capacity_delta": cap_delta,
                    "capacity_unit": gap.capacity_unit,
                    "estimated_travel_time_gain_min": tt_gain,
                    "epistemic_note": "Pre-simulation estimate; verified in simulation.",
                },
                "9_missing_evidence_and_warnings": list(gap.missing_or_outdated_inputs)
                + (
                    ["Suspected need only — field verification required before project sanction."]
                    if elig == "suspected_need"
                    else []
                ),
                "10_epistemic_labels": {
                    "sector_norm_authority": gap.norm_used.get(
                        "norm_authority_type", "gramlens_assessment_rule"
                    ),
                    "sector_norm_source": gap.norm_used.get("norm_source"),
                    "ranking_authority": "gramlens_assessment_rule",
                    "proposed_location_status": "proposed_simulated"
                    if prop_lon is not None
                    else "none",
                },
            }

            results.append(
                GeneratedRecommendation(
                    source_gap_id=gap.source_gap_id,
                    village_id=gap.village_id,
                    village_name=gap.village_name,
                    category_id=gap.category_id,
                    facility_category_code=gap.facility_category_code,
                    target_facility_id=gap.primary_facility_id if uses_existing else None,
                    eligibility_status=elig,
                    intervention_category=int_cat,
                    intervention_title=title[:220],
                    mutual_exclusion_group_key=mutex_key,
                    priority_score=prio_score,
                    priority_rank=None,
                    priority_band=_priority_band(prio_score, elig),
                    expected_beneficiaries=expected_ben,
                    target_capacity_delta=cap_delta,
                    capacity_unit=gap.capacity_unit,
                    estimated_travel_time_gain_min=tt_gain,
                    indicative_cost_inr=cost_res["indicative_cost_inr"],
                    cost_status=cost_res["cost_status"],
                    cost_breakdown_json=cost_res["cost_breakdown"],
                    proposed_lon=prop_lon,
                    proposed_lat=prop_lat,
                    is_proposed_simulated=True,
                    confidence_score=gap.confidence_score,
                    confidence_tier=gap.confidence_tier,
                    rationale_summary=why_text,
                    traceability_json=traceability,
                    is_synthetic=gap.is_synthetic,
                )
            )

    # Deterministic ranking: confirmed_need before suspected_need, primary first, score DESC
    rankable = [r for r in results if r.priority_score is not None]
    rankable.sort(
        key=lambda r: (
            0 if r.eligibility_status == "confirmed_need" else 1,
            0 if r.traceability_json.get("is_primary_option") else 1,
            -(r.priority_score or 0.0),
            r.village_name,
            r.facility_category_code,
        )
    )
    for rank_idx, rec in enumerate(rankable, start=1):
        rec.priority_rank = rank_idx

    return results
