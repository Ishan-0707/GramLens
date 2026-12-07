"""Pure, deterministic, explainable Phase 7 gap-detection scoring & classification engine.

Core epistemic guarantees:
1. Missing observations (facilities, population, capacity, road access, condition assessments)
   are NEVER coerced to zero and never mislabeled as confirmed absence of infrastructure.
2. Separates confirmed gaps, suspected gaps, insufficient data, not assessed, and no identified gap.
3. Explicitly labels official government standards vs GramLens assessment rules & model assumptions.
4. Strictly limited to Phase 7 Gap Detection (no Phase 8 intervention recommendations or budgets).
"""

from typing import Any


def _severity_band_for(score: float | None, finding_status: str) -> str:
    if finding_status in {"insufficient_data", "not_assessed"} or score is None:
        return "undetermined"
    if finding_status == "no_identified_gap" or score <= 0.0:
        return "none"
    if score >= 75.0:
        return "critical"
    if score >= 50.0:
        return "high"
    if score >= 25.0:
        return "moderate"
    return "low"


def _confidence_tier_for(score: float) -> str:
    if score >= 0.75:
        return "verified"
    if score >= 0.50:
        return "estimated"
    if score > 0.0:
        return "low"
    return "insufficient"


def evaluate_village_category_gap(
    *,
    village: dict[str, Any],
    category: dict[str, Any],
    norm: dict[str, Any],
    weights: dict[str, float],
    methodology_version_code: str,
    terrain_profile: str,
    local_facilities: list[dict[str, Any]],
    regional_facilities_inventoried_count: int,
    population: dict[str, Any] | None,
    accessibility_result: dict[str, Any] | None,
    straight_line_fallback: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate one (village, infrastructure_category) pair with full traceability."""
    triggered: list[str] = []
    missing_or_outdated: list[str] = []
    source_records: list[dict[str, Any]] = []
    assessment_criteria_notes: list[str] = []
    reasons: list[str] = []

    if village.get("verification_status"):
        source_records.append(
            {
                "entity": "geographic_entity",
                "id": village["id"],
                "name": village["official_name"],
                "lgd_code": village.get("lgd_code"),
                "epistemic_tier": village.get("epistemic_tier"),
                "verification_status": village.get("verification_status"),
            }
        )

    # Extract population/demand safely without zero substitution
    pop_total: int | None = None
    pop_year: int | None = None
    demand_val: float | None = None
    pop_outdated = False
    pop_verified = False

    if population is not None and population.get("total_population") is not None:
        pop_total = int(population["total_population"])
        pop_year = population.get("reference_year")
        pop_outdated = bool(population.get("is_outdated", False))
        pop_verified = population.get("verification_status") == "verified"
        demand_field = str(norm.get("demand_field") or "total_population")
        raw_d = population.get(demand_field)
        demand_val = float(raw_d) if raw_d is not None else float(pop_total)
        source_records.append(
            {
                "entity": "population_observation",
                "source_name": population.get("source_name"),
                "reference_year": pop_year,
                "epistemic_classification": population.get("epistemic_classification"),
                "verification_status": population.get("verification_status"),
            }
        )
        if pop_outdated:
            missing_or_outdated.append(
                f"Population baseline ({pop_year}) is >5 years old (outdated input)."
            )
    else:
        missing_or_outdated.append(
            "Missing village population observation (cannot confirm demand/per-capita adequacy)."
        )

    # Inspect operational status, physical condition, capacity, coverage, and accessibility
    primary_fac = local_facilities[0] if local_facilities else None
    fac_condition_score: float | None = None
    supply_val: float | None = None
    deficit_val: float | None = None
    travel_time_min: float | None = None
    network_dist_m: float | None = None
    e2sfca_val: float | None = None

    has_verified_facility_evidence = False
    has_unverified_only_facility = False
    has_unassessed_facility = False
    critical_defect_flag = False
    monsoon_isolated_flag = False

    dim_availability_score = 0.0
    dim_condition_score = 0.0
    dim_capacity_score = 0.0
    dim_coverage_score = 0.0
    dim_eval_count = 0

    # ------------------------------------------------------------------
    # Case A: No local facility AND no wider category inventory/routing
    # ------------------------------------------------------------------
    if (
        not local_facilities
        and regional_facilities_inventoried_count == 0
        and accessibility_result is None
    ):
        missing_or_outdated.append(
            f"No {category['name']} facility inventory or accessibility run recorded in scope."
        )
        reason = (
            f"Insufficient data for {category['name']} in {village['official_name']}: "
            "no facility registry or road-accessibility baseline exists in scope. "
            "Absence of data is NOT treated as confirmed absence of infrastructure."
        )
        return {
            "primary_facility_id": None,
            "primary_facility_name": None,
            "finding_status": "insufficient_data",
            "gap_type": "none",
            "triggered_dimensions": [],
            "severity_score": None,
            "severity_band": "undetermined",
            "population_total": pop_total,
            "population_reference_year": pop_year,
            "demand_value": demand_val,
            "supply_value": None,
            "deficit_value": None,
            "travel_time_minutes": None,
            "network_distance_m": None,
            "e2sfca_score": None,
            "facility_condition_score": None,
            "confidence_score": 0.1,
            "confidence_tier": "insufficient",
            "classification_reason": reason,
            "missing_or_outdated_inputs": missing_or_outdated,
            "norm_used": norm,
            "explainability": {
                "1_source_records": source_records,
                "2_assessment_criteria": [],
                "3_population_and_demand": population or {"status": "unavailable"},
                "4_accessibility_inputs": {"status": "unavailable"},
                "5_thresholds_and_assumptions": norm,
                "6_methodology_version": f"{methodology_version_code} ({terrain_profile})",
                "7_confidence": {"score": 0.1, "tier": "insufficient"},
                "8_missing_or_outdated_inputs": missing_or_outdated,
                "9_classification_reason": reason,
            },
        }

    # ------------------------------------------------------------------
    # Case B: Local facilities exist inside village
    # ------------------------------------------------------------------
    if local_facilities:
        # Prefer verified/approved facility as primary
        for f in local_facilities:
            source_records.append(
                {
                    "entity": "facility",
                    "id": str(f["id"]),
                    "name": f["facility_name"],
                    "operational_status": f["operational_status"],
                    "physical_condition": f["physical_condition"],
                    "verification_status": f["verification_status"],
                    "epistemic_classification": f["epistemic_classification"],
                }
            )
            if f["verification_status"] == "verified":
                has_verified_facility_evidence = True
            else:
                has_unverified_only_facility = True

        operational_facs = [
            f
            for f in local_facilities
            if f["operational_status"] in {"operational", "partially_operational"}
        ]
        if not operational_facs:
            statuses = {f["operational_status"] for f in local_facilities}
            if statuses <= {"unknown"}:
                missing_or_outdated.append(
                    "Local facility operational_status is 'unknown' (not verified operational)."
                )
            else:
                triggered.append("non_operational_facility")
                dim_availability_score = 90.0 if "permanently_closed" in statuses else 75.0
                dim_eval_count += 1
                reasons.append(
                    f"Existing local {category['name']} facility is not operational "
                    f"({', '.join(sorted(statuses))})."
                )
        else:
            dim_eval_count += 1
            if all(f["operational_status"] == "partially_operational" for f in operational_facs):
                triggered.append("non_operational_facility")
                dim_availability_score = 45.0
                reasons.append(f"Local {category['name']} facility is only partially operational.")

        # Physical / functional condition evaluation
        min_cond = float(norm.get("min_condition_score", 60.0))
        assessed_scores: list[float] = []
        for f in local_facilities:
            app_assess = f.get("latest_approved_assessment")
            draft_assess = f.get("latest_draft_assessment")
            if app_assess is not None:
                has_verified_facility_evidence = True
                if app_assess.get("condition_score") is not None:
                    assessed_scores.append(float(app_assess["condition_score"]))
                assessment_criteria_notes.append(
                    f"Approved assessment ({app_assess.get('assessment_date')}): "
                    f"structural={app_assess.get('structural_condition')}, "
                    f"functional={app_assess.get('functional_condition')}, "
                    f"score={app_assess.get('condition_score')}."
                )
                if (
                    app_assess.get("structural_condition") in {"poor", "critical"}
                    or app_assess.get("functional_condition") in {"non_functional"}
                    or (
                        app_assess.get("condition_score") is not None
                        and float(app_assess["condition_score"]) < min_cond
                    )
                    or len(app_assess.get("critical_defects", [])) > 0
                ):
                    if "poor_condition" not in triggered:
                        triggered.append("poor_condition")
                    if len(app_assess.get("critical_defects", [])) > 0:
                        critical_defect_flag = True
                    cond_val = float(app_assess.get("condition_score") or 30.0)
                    dim_condition_score = max(
                        dim_condition_score, max(20.0, min(100.0, 100.0 - cond_val))
                    )
                    reasons.append(
                        f"Approved inspection recorded poor/critical condition on "
                        f"'{f['facility_name']}' (score={app_assess.get('condition_score')}, "
                        f"norm>={min_cond})."
                    )
                dim_eval_count += 1
            elif draft_assess is not None:
                has_unverified_only_facility = True
                missing_or_outdated.append(
                    f"Condition assessment on '{f['facility_name']}' is pending/unapproved."
                )
                if draft_assess.get("condition_score") is not None:
                    assessed_scores.append(float(draft_assess["condition_score"]))
                if (
                    draft_assess.get("structural_condition") in {"poor", "critical"}
                    or draft_assess.get("functional_condition") == "non_functional"
                    or (
                        draft_assess.get("condition_score") is not None
                        and float(draft_assess["condition_score"]) < min_cond
                    )
                ):
                    if "poor_condition" not in triggered:
                        triggered.append("poor_condition")
                    dim_condition_score = max(dim_condition_score, 60.0)
                    reasons.append(
                        f"Unapproved draft inspection indicates poor condition on "
                        f"'{f['facility_name']}'."
                    )
                dim_eval_count += 1
            elif f["physical_condition"] in {"poor", "critical"}:
                if "poor_condition" not in triggered:
                    triggered.append("poor_condition")
                dim_condition_score = max(
                    dim_condition_score, 85.0 if f["physical_condition"] == "critical" else 65.0
                )
                reasons.append(
                    f"Facility '{f['facility_name']}' physical condition grade is "
                    f"'{f['physical_condition']}'."
                )
                dim_eval_count += 1
            elif f["physical_condition"] == "not_assessed":
                has_unassessed_facility = True
                missing_or_outdated.append(
                    f"Facility '{f['facility_name']}' has not been physically assessed."
                )
            else:
                dim_eval_count += 1

        if assessed_scores:
            fac_condition_score = round(sum(assessed_scores) / len(assessed_scores), 2)

        # Capacity vs population demand evaluation (never coerces missing capacity or pop to 0)
        cap_key = str(norm.get("capacity_metric_key") or "")
        total_cap_units: float | None = None
        cap_vals: list[float] = []
        for f in local_facilities:
            cm = f.get("capacity_metrics") or {}
            if cap_key and cm.get(cap_key) is not None:
                cap_vals.append(float(cm[cap_key]))
        if cap_vals:
            total_cap_units = sum(cap_vals)
            supply_val = round(total_cap_units, 2)

        if demand_val is not None:
            per_10k = norm.get("min_capacity_per_10000_pop")
            target_pop_per_fac = norm.get("target_population_per_facility")
            required_units: float | None = None
            if per_10k is not None and cap_key:
                required_units = round((float(pop_total or 0) / 10000.0) * float(per_10k), 2)
            elif cap_key in {"households_connected", "enrolment_capacity"}:
                required_units = round(float(demand_val), 2)

            if required_units is not None and total_cap_units is not None:
                dim_eval_count += 1
                max_u = float(norm.get("max_utilization_ratio", 1.0))
                if required_units > 0 and (total_cap_units / required_units) < (1.0 / max_u):
                    deficit = round(max(0.0, required_units - total_cap_units), 2)
                    deficit_val = deficit
                    if "insufficient_capacity" not in triggered:
                        triggered.append("insufficient_capacity")
                    ratio = deficit / required_units if required_units > 0 else 0.5
                    dim_capacity_score = max(
                        dim_capacity_score, min(100.0, round(ratio * 100.0, 2))
                    )
                    reasons.append(
                        f"Capacity metric '{cap_key}' ({total_cap_units}) falls short of "
                        f"normative demand requirement ({required_units})."
                    )
            elif target_pop_per_fac is not None and len(operational_facs) > 0:
                dim_eval_count += 1
                served_capacity = len(operational_facs) * float(target_pop_per_fac)
                if per_10k is not None and cap_key:
                    missing_or_outdated.append(
                        f"Capacity metric '{cap_key}' unavailable; checked unit-to-population norm."
                    )
                if float(pop_total or 0) > served_capacity:
                    deficit = round(float(pop_total or 0) - served_capacity, 2)
                    deficit_val = deficit
                    if "insufficient_capacity" not in triggered:
                        triggered.append("insufficient_capacity")
                    dim_capacity_score = max(
                        dim_capacity_score,
                        min(100.0, round((deficit / float(pop_total)) * 100.0, 2)),
                    )
                    reasons.append(
                        f"Village population ({pop_total}) exceeds normative facility population "
                        f"norm ({int(served_capacity)} for {len(operational_facs)} unit(s))."
                    )
            else:
                missing_or_outdated.append(
                    f"Capacity metric '{cap_key}' unavailable to verify capacity adequacy."
                )
    else:
        # ------------------------------------------------------------------
        # Case C: No facility inside village -> evaluate catchment & distance
        # ------------------------------------------------------------------
        max_time = float(norm.get("max_travel_time_minutes", 30.0))
        max_dist = float(norm.get("max_distance_meters", 5000.0))

        if accessibility_result is not None:
            dim_eval_count += 1
            travel_time_min = accessibility_result.get("estimated_travel_time_min")
            network_dist_m = accessibility_result.get("network_distance_m")
            straight_m = accessibility_result.get("straight_line_distance_m")
            e2sfca_val = accessibility_result.get("e2sfca_score")
            acc_state = accessibility_result.get("state")

            source_records.append(
                {
                    "entity": "village_accessibility_result",
                    "nearest_facility_name": accessibility_result.get("nearest_facility_name"),
                    "state": acc_state,
                    "travel_mode": accessibility_result.get("travel_mode"),
                    "season_mode": accessibility_result.get("season_mode"),
                    "methodology_version": accessibility_result.get("methodology_version_code"),
                }
            )
            if accessibility_result.get("season_mode") == "monsoon":
                monsoon_isolated_flag = acc_state == "disconnected" or (
                    travel_time_min is not None and float(travel_time_min) > max_time
                )

            if acc_state == "disconnected":
                missing_or_outdated.append(
                    "Road-network result is disconnected; this may indicate incomplete or unnoded "
                    "topology rather than a confirmed absence of connectivity."
                )
                if straight_m is not None and float(straight_m) <= max_dist:
                    triggered.append("accessibility_deficiency")
                    dim_availability_score = 80.0
                    reasons.append(
                        f"Nearest {category['name']} facility is {int(straight_m)}m straight-line "
                        "but road network is disconnected / unpassable."
                    )
                else:
                    triggered.append("missing_facility")
                    dim_availability_score = 90.0
                    reasons.append(
                        f"No local or road-connected {category['name']} facility within norm."
                    )
            elif travel_time_min is not None and float(travel_time_min) > max_time:
                if straight_m is not None and float(straight_m) <= max_dist:
                    triggered.append("accessibility_deficiency")
                    dim_availability_score = min(
                        95.0,
                        round(40.0 + ((float(travel_time_min) - max_time) / max_time) * 50.0, 2),
                    )
                    reasons.append(
                        f"Facility exists within {int(straight_m)}m straight-line but modeled "
                        f"travel time ({travel_time_min} min) exceeds {max_time} min norm."
                    )
                else:
                    triggered.append("missing_facility")
                    dim_availability_score = min(
                        100.0,
                        round(50.0 + ((float(travel_time_min) - max_time) / max_time) * 40.0, 2),
                    )
                    reasons.append(
                        f"Nearest {category['name']} facility takes {travel_time_min} min "
                        f"(norm <={max_time} min) and is outside {int(max_dist)}m reach."
                    )
            elif network_dist_m is not None and float(network_dist_m) > max_dist:
                triggered.append("accessibility_deficiency")
                dim_availability_score = 60.0
                reasons.append(
                    f"Road distance ({int(network_dist_m)}m) exceeds normative {int(max_dist)}m."
                )

            # Check E2SFCA spatial coverage when calculated
            min_e2 = norm.get("min_e2sfca_score")
            if (
                min_e2 is not None
                and e2sfca_val is not None
                and accessibility_result.get("e2sfca_state") in {"calculated", "outdated_input"}
            ):
                dim_eval_count += 1
                if float(e2sfca_val) < float(min_e2):
                    triggered.append("insufficient_coverage")
                    dim_coverage_score = min(
                        100.0,
                        round(((float(min_e2) - float(e2sfca_val)) / float(min_e2)) * 85.0, 2),
                    )
                    reasons.append(
                        f"E2SFCA service coverage ({e2sfca_val}) is below norm ({min_e2})."
                    )
        elif straight_line_fallback is not None:
            dim_eval_count += 1
            straight_m = straight_line_fallback.get("distance_m")
            missing_or_outdated.append(
                "No Phase 6 road-network accessibility run linked; evaluated using straight-line "
                "distance fallback (model assumption)."
            )
            if straight_m is None or float(straight_m) > max_dist:
                triggered.append("missing_facility")
                dim_availability_score = 80.0
                reasons.append(
                    f"No {category['name']} facility located within {int(max_dist)}m straight-line "
                    f"of village (nearest: {int(straight_m)}m)."
                    if straight_m is not None
                    else f"No operational {category['name']} facility available in regional scope."
                )
        else:
            missing_or_outdated.append(
                "No road-network accessibility run or regional catchment link available."
            )

    # Also apply accessibility / E2SFCA check when local facility exists & run is linked
    if local_facilities and accessibility_result is not None:
        travel_time_min = accessibility_result.get("estimated_travel_time_min")
        network_dist_m = accessibility_result.get("network_distance_m")
        e2sfca_val = accessibility_result.get("e2sfca_score")
        min_e2 = norm.get("min_e2sfca_score")
        if (
            min_e2 is not None
            and e2sfca_val is not None
            and accessibility_result.get("e2sfca_state") in {"calculated", "outdated_input"}
        ):
            dim_eval_count += 1
            if float(e2sfca_val) < float(min_e2):
                if "insufficient_coverage" not in triggered:
                    triggered.append("insufficient_coverage")
                e2_ratio = (float(min_e2) - float(e2sfca_val)) / float(min_e2)
                dim_coverage_score = max(
                    dim_coverage_score,
                    min(100.0, round(e2_ratio * 85.0, 2)),
                )
                reasons.append(
                    f"Catchment E2SFCA coverage ({e2sfca_val}) falls below norm ({min_e2})."
                )

    # ------------------------------------------------------------------
    # Resolve Final Gap Type, Epistemic Finding Status & Severity Score
    # ------------------------------------------------------------------
    unique_triggered = list(dict.fromkeys(triggered))
    if len(unique_triggered) >= 2:
        gap_type = "multi_factor_deficit"
    elif len(unique_triggered) == 1:
        gap_type = unique_triggered[0]
    else:
        gap_type = "none"

    has_model_only_acc = (accessibility_result is None and straight_line_fallback is not None) or (
        accessibility_result is not None
        and accessibility_result.get("state") in {"unverified_network", "outdated_input"}
    )
    has_disconnected_network_evidence = (
        accessibility_result is not None and accessibility_result.get("state") == "disconnected"
    )

    if unique_triggered:
        acc_confirmed_ok = accessibility_result is not None and not local_facilities
        is_confirmed = (
            (has_verified_facility_evidence or acc_confirmed_ok)
            and not has_unverified_only_facility
            and not pop_outdated
            and not has_model_only_acc
            and not has_disconnected_network_evidence
        )
        finding_status = "confirmed_gap" if is_confirmed else "suspected_gap"
        w_avail = float(weights.get("availability_or_access_weight", 0.35))
        w_cond = float(weights.get("condition_weight", 0.25))
        w_cap = float(weights.get("capacity_demand_weight", 0.25))
        w_cov = float(weights.get("coverage_weight", 0.15))

        raw_sev = (
            w_avail * dim_availability_score
            + w_cond * dim_condition_score
            + w_cap * dim_capacity_score
            + w_cov * dim_coverage_score
        )
        # Ensure single-factor critical gaps keep proportional severity
        max_dim = max(
            dim_availability_score, dim_condition_score, dim_capacity_score, dim_coverage_score
        )
        severity = max(raw_sev, max_dim * 0.65)
        if critical_defect_flag:
            severity += float(weights.get("critical_defect_bonus", 10.0))
        if monsoon_isolated_flag:
            severity += float(weights.get("monsoon_isolation_bonus", 10.0))
        severity_score: float | None = round(min(100.0, max(10.0, severity)), 2)
    else:
        if has_unassessed_facility:
            finding_status = "not_assessed"
            severity_score = None
            reasons.append(
                f"Facility exists in {village['official_name']} but condition/readiness assessment "
                "has not been completed."
            )
        elif dim_eval_count == 0 or (not local_facilities and accessibility_result is None):
            finding_status = "insufficient_data"
            severity_score = None
            reasons.append(
                f"Insufficient verified evidence to confirm whether {category['name']} meets norms "
                f"in {village['official_name']}."
            )
        else:
            finding_status = "no_identified_gap"
            severity_score = 0.0
            reasons.append(
                f"No identified {category['name']} gap under {methodology_version_code} norms "
                "based on currently available records."
            )

    # Confidence calculation reflecting epistemic provenance & missing/outdated inputs
    conf = 0.25
    if local_facilities and has_verified_facility_evidence:
        conf += 0.35
    elif local_facilities:
        conf += 0.15
    if population is not None and not pop_outdated and pop_verified:
        conf += 0.20
    elif population is not None and not pop_outdated:
        conf += 0.12
    elif population is not None:
        conf += 0.05
    if accessibility_result is not None and accessibility_result.get("state") == "calculated":
        conf += 0.20
    elif accessibility_result is not None:
        conf += 0.08
    conf = round(max(0.05, min(0.98, conf - 0.05 * min(4, len(missing_or_outdated)))), 2)
    if finding_status == "insufficient_data":
        conf = min(conf, 0.35)

    final_reason = " ".join(reasons) if reasons else "Evaluated under Phase 7 rules."

    return {
        "primary_facility_id": primary_fac["id"] if primary_fac else None,
        "primary_facility_name": primary_fac["facility_name"] if primary_fac else None,
        "finding_status": finding_status,
        "gap_type": gap_type,
        "triggered_dimensions": unique_triggered,
        "severity_score": severity_score,
        "severity_band": _severity_band_for(severity_score, finding_status),
        "population_total": pop_total,
        "population_reference_year": pop_year,
        "demand_value": demand_val,
        "supply_value": supply_val,
        "deficit_value": deficit_val,
        "travel_time_minutes": travel_time_min,
        "network_distance_m": network_dist_m,
        "e2sfca_score": e2sfca_val,
        "facility_condition_score": fac_condition_score,
        "confidence_score": conf,
        "confidence_tier": _confidence_tier_for(conf),
        "classification_reason": final_reason,
        "missing_or_outdated_inputs": missing_or_outdated,
        "norm_used": norm,
        "explainability": {
            "1_source_records": source_records,
            "2_assessment_criteria": assessment_criteria_notes,
            "3_population_and_demand": {
                "total_population": pop_total,
                "reference_year": pop_year,
                "outdated_gt_5_years": pop_outdated,
                "demand_value": demand_val,
                "supply_value": supply_val,
                "deficit_value": deficit_val,
            },
            "4_accessibility_inputs": accessibility_result
            or (straight_line_fallback or {"status": "unavailable"}),
            "5_thresholds_and_assumptions": norm,
            "6_methodology_version": f"{methodology_version_code} ({terrain_profile})",
            "7_confidence": {
                "score": conf,
                "tier": _confidence_tier_for(conf),
            },
            "8_missing_or_outdated_inputs": missing_or_outdated,
            "9_classification_reason": final_reason,
            "10_severity_breakdown": {
                "availability_or_access_component": dim_availability_score,
                "condition_component": dim_condition_score,
                "capacity_demand_component": dim_capacity_score,
                "coverage_component": dim_coverage_score,
                "weights": weights,
                "final_severity_score": severity_score,
            },
        },
    }
