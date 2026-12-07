"""Pure deterministic counterfactual Impact Simulation engine (non-destructive)."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SelectedSimulationItem:
    """Normalized intervention selection for simulation."""

    recommendation_id: Any
    village_id: Any
    village_name: str
    facility_category_code: str
    intervention_category: str
    intervention_title: str
    mutual_exclusion_group_key: str
    eligibility_status: str
    target_capacity_delta: float | None
    expected_beneficiaries: int | None
    estimated_travel_time_gain_min: float | None
    indicative_cost_inr: float | None
    cost_status: str
    custom_scale_factor: float = 1.0
    custom_cost_override_inr: float | None = None


@dataclass(frozen=True)
class BaselineGapOutcomeInput:
    """Normalized baseline row from Phase 7 VillageInfrastructureGap."""

    village_id: Any
    village_name: str
    facility_category_code: str
    finding_status: str
    severity_score: float | None
    travel_time_minutes: float | None
    population_total: int | None
    demand_value: float | None
    supply_value: float | None
    deficit_value: float | None
    is_synthetic: bool = False


def simulate_counterfactual_scenario(
    *,
    baseline_rows: list[BaselineGapOutcomeInput],
    selected_items: list[SelectedSimulationItem],
    assumptions: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run non-destructive counterfactual simulation across baseline village-category rows.

    Returns (per_village_outcomes, summary_dict). Always tags outputs is_simulated=True.
    """
    demand_growth_pct = float(assumptions.get("demand_growth_pct", 0.0) or 0.0)
    adoption_factor = max(0.1, min(1.0, float(assumptions.get("adoption_factor", 0.90) or 0.90)))
    utilization_factor = max(
        0.1, min(1.0, float(assumptions.get("capacity_utilization_factor", 0.85) or 0.85))
    )
    travel_speed_factor = max(
        0.5, min(1.5, float(assumptions.get("travel_speed_factor", 1.0) or 1.0))
    )
    variance_pct = max(
        0.0, min(50.0, float(assumptions.get("sensitivity_variance_pct", 15.0) or 15.0))
    )

    by_key: dict[tuple[Any, str], SelectedSimulationItem] = {
        (item.village_id, item.facility_category_code): item for item in selected_items
    }

    outcomes: list[dict[str, Any]] = []
    baseline_confirmed_or_suspected = 0
    simulated_resolved_count = 0
    total_pop_newly_served = 0
    severity_reductions: list[float] = []
    travel_time_gains: list[float] = []
    total_cost_inr = 0.0
    costed_items = 0
    missing_cost_items = 0
    deduplicated_population_by_village: dict[Any, int] = {}

    for item in selected_items:
        eff_cost = (
            float(item.custom_cost_override_inr)
            if item.custom_cost_override_inr is not None
            else item.indicative_cost_inr
        )
        if eff_cost is not None:
            total_cost_inr += eff_cost * max(0.1, float(item.custom_scale_factor))
            costed_items += 1
        else:
            missing_cost_items += 1

    growth_mult = 1.0 + (demand_growth_pct / 100.0)

    for base in baseline_rows:
        if base.finding_status in ("confirmed_gap", "suspected_gap"):
            baseline_confirmed_or_suspected += 1

        chosen = by_key.get((base.village_id, base.facility_category_code))
        if chosen is None:
            continue

        scale = max(0.1, float(chosen.custom_scale_factor))
        base_demand = float(base.demand_value) if base.demand_value is not None else None
        sim_demand = round(base_demand * growth_mult, 2) if base_demand is not None else None
        base_supply = float(base.supply_value) if base.supply_value is not None else 0.0
        base_unmet = (
            float(base.deficit_value)
            if base.deficit_value is not None
            else (max(0.0, sim_demand - base_supply) if sim_demand is not None else None)
        )

        added_capacity = (
            round(float(chosen.target_capacity_delta) * scale * utilization_factor, 2)
            if chosen.target_capacity_delta is not None
            else None
        )
        sim_supply = (
            round(base_supply + added_capacity, 2) if added_capacity is not None else base_supply
        )
        sim_unmet = (
            round(max(0.0, (sim_demand if sim_demand is not None else 0.0) - sim_supply), 2)
            if sim_demand is not None
            else None
        )
        unmet_delta = (
            round(sim_unmet - base_unmet, 2)
            if (sim_unmet is not None and base_unmet is not None)
            else None
        )

        # Travel time counterfactual
        base_tt = float(base.travel_time_minutes) if base.travel_time_minutes is not None else None
        raw_gain = (
            float(chosen.estimated_travel_time_gain_min) * travel_speed_factor
            if chosen.estimated_travel_time_gain_min is not None
            else 0.0
        )
        if base_tt is not None:
            sim_tt = round(max(2.0, base_tt - raw_gain), 2)
            tt_delta = round(sim_tt - base_tt, 2)
            if tt_delta < 0:
                travel_time_gains.append(abs(tt_delta))
        else:
            sim_tt = None
            tt_delta = None

        # Newly served population & coverage delta
        if base.population_total is not None:
            if sim_unmet is not None and base_unmet is not None and base_unmet > 0:
                closed_ratio = max(0.0, min(1.0, (base_unmet - sim_unmet) / base_unmet))
                cov_delta = round(closed_ratio * adoption_factor * 100.0, 2)
                pop_served = int(round(base.population_total * closed_ratio * adoption_factor))
            elif chosen.intervention_category in (
                "operational_restoration",
                "facility_rehabilitation",
                "accessibility_improvement",
                "coverage_improvement",
                "new_construction",
            ):
                cov_delta = round(adoption_factor * 85.0, 2)
                pop_served = int(round(base.population_total * adoption_factor * 0.85))
            else:
                cov_delta = 0.0
                pop_served = 0
        else:
            cov_delta = None
            pop_served = None

        if pop_served is not None:
            total_pop_newly_served += pop_served
            existing = deduplicated_population_by_village.get(base.village_id)
            if existing is None or pop_served > existing:
                deduplicated_population_by_village[base.village_id] = pop_served

        # Severity & simulated gap status projection
        base_sev = float(base.severity_score) if base.severity_score is not None else None
        if base_sev is not None:
            reduction_ratio = (
                (cov_delta / 100.0)
                if cov_delta is not None and cov_delta > 0
                else 0.70 * adoption_factor
            )
            sim_sev = round(max(0.0, base_sev * (1.0 - min(0.95, reduction_ratio))), 2)
            sev_delta = round(sim_sev - base_sev, 2)
            severity_reductions.append(abs(sev_delta))
        else:
            sim_sev = None
            sev_delta = None

        if base.finding_status in ("insufficient_data", "not_assessed"):
            sim_gap_status = "insufficient_evidence_simulated"
        elif sim_sev is not None and sim_sev <= 25.0 and (sim_unmet is None or sim_unmet <= 0.01):
            sim_gap_status = "resolved_simulated"
            simulated_resolved_count += 1
        elif sev_delta is not None and sev_delta < -5.0:
            sim_gap_status = "reduced_gap_simulated"
        else:
            sim_gap_status = "partial_mitigation_simulated"

        sens_low = (
            round(max(0.0, (cov_delta or 0.0) * (1.0 - variance_pct / 100.0)), 2)
            if cov_delta is not None
            else None
        )
        sens_high = (
            round(min(100.0, (cov_delta or 0.0) * (1.0 + variance_pct / 100.0)), 2)
            if cov_delta is not None
            else None
        )

        outcomes.append(
            {
                "village_id": base.village_id,
                "village_name": base.village_name,
                "facility_category_code": base.facility_category_code,
                "baseline_gap_status": base.finding_status,
                "simulated_gap_status": sim_gap_status,
                "baseline_severity_score": base_sev,
                "simulated_severity_score": sim_sev,
                "severity_delta": sev_delta,
                "baseline_travel_time_min": base_tt,
                "simulated_travel_time_min": sim_tt,
                "travel_time_delta_min": tt_delta,
                "baseline_capacity": base_supply if base.supply_value is not None else None,
                "simulated_capacity": sim_supply if added_capacity is not None else None,
                "capacity_delta": added_capacity,
                "baseline_unmet_demand": base_unmet,
                "simulated_unmet_demand": sim_unmet,
                "unmet_demand_delta": unmet_delta,
                "population_newly_served": pop_served,
                "coverage_delta_pct": cov_delta,
                "sensitivity_low_pct": sens_low,
                "sensitivity_high_pct": sens_high,
                "is_simulated": True,
                "is_synthetic": base.is_synthetic,
                "explainability_json": {
                    "applied_intervention": chosen.intervention_title,
                    "intervention_category": chosen.intervention_category,
                    "scale_factor": scale,
                    "assumptions_applied": {
                        "demand_growth_pct": demand_growth_pct,
                        "adoption_factor": adoption_factor,
                        "capacity_utilization_factor": utilization_factor,
                        "travel_speed_factor": travel_speed_factor,
                        "sensitivity_variance_pct": variance_pct,
                    },
                    "epistemic_notice": (
                        "Counterfactual simulated outcome only; baseline facility, population, "
                        "and gap tables remain completely unmodified."
                    ),
                },
            }
        )

    avg_sev_reduction = (
        round(sum(severity_reductions) / len(severity_reductions), 2)
        if severity_reductions
        else 0.0
    )
    avg_tt_gain = (
        round(sum(travel_time_gains) / len(travel_time_gains), 2) if travel_time_gains else 0.0
    )

    summary = {
        "is_simulated": True,
        "explicit_disclaimer": (
            "COUNTERFACTUAL SIMULATION ONLY: Outcomes represent modeled projections under "
            "stated assumptions (+/- sensitivity range) and do not alter baseline records."
        ),
        "total_interventions_selected": len(selected_items),
        "total_villages_impacted": len({o["village_id"] for o in outcomes}),
        "baseline_gap_evaluations": len(baseline_rows),
        "baseline_confirmed_or_suspected_gaps": baseline_confirmed_or_suspected,
        "simulated_resolved_count": simulated_resolved_count,
        "total_population_newly_served": total_pop_newly_served,
        "total_population_newly_served_deduplicated": sum(
            deduplicated_population_by_village.values()
        ),
        "beneficiary_overlap_method": (
            "Deduplicated at village level by retaining the largest modeled intervention "
            "beneficiary estimate for each village. Category-level estimates remain separate "
            "and must not be summed across overlapping populations."
        ),
        "population_newly_served_sensitivity_band": {
            "conservative": int(round(total_pop_newly_served * (1.0 - variance_pct / 100.0))),
            "expected": total_pop_newly_served,
            "optimistic": int(round(total_pop_newly_served * (1.0 + variance_pct / 100.0))),
            "variance_pct": variance_pct,
        },
        "avg_severity_reduction": avg_sev_reduction,
        "avg_travel_time_gain_min": avg_tt_gain,
        "total_indicative_cost_inr": round(total_cost_inr, 2) if costed_items > 0 else None,
        "costed_interventions_count": costed_items,
        "items_missing_cost_count": missing_cost_items,
    }
    return outcomes, summary
