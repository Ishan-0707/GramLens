"""Category-specific capacity-vs-demand & population coverage calculations for Phase 5."""

from datetime import UTC, datetime
from typing import Any

from app.models.assessment import PopulationObservation
from app.models.infrastructure import Facility


def _cap_metric_sum(facilities: list[Facility], metric_key: str) -> tuple[float | None, list[str]]:
    """Sum numeric capacity metrics without coercing missing records to zero."""
    values: list[float] = []
    sources: list[str] = []
    for fac in facilities:
        for m in fac.capacity_metrics:
            if m.metric_key == metric_key and m.numeric_value is not None:
                values.append(float(m.numeric_value))
                sources.append(f"facility:{fac.facility_name}:{metric_key}")
    if not values:
        return None, []
    return round(sum(values), 2), sources


def _coverage_sum(
    facilities: list[Facility], field: str
) -> tuple[int | None, list[str]]:
    """Sum latest reported coverage per facility where available."""
    values: list[int] = []
    sources: list[str] = []
    for fac in facilities:
        if not fac.service_coverages:
            continue
        latest = max(fac.service_coverages, key=lambda c: c.created_at)
        v = getattr(latest, field, None)
        if v is not None:
            values.append(int(v))
            sources.append(latest.source_name or f"facility:{fac.facility_name}:coverage")
    if not values:
        return None, []
    return sum(values), sources


def _population_age_state(pop: PopulationObservation | None) -> tuple[bool, list[str]]:
    if pop is None:
        return False, ["No population observation recorded for this village."]
    current_year = datetime.now(UTC).year
    age = current_year - pop.reference_year
    limitations: list[str] = []
    outdated = age > 5 or pop.epistemic_classification == "official_outdated"
    if outdated:
        limitations.append(
            f"Population baseline references {pop.reference_year} "
            f"({age} years old; flagged outdated)."
        )
    if pop.verification_status in {"unverified", "pending_verification"}:
        limitations.append(f"Population record verification_status is '{pop.verification_status}'.")
    return outdated, limitations


def compute_village_capacity_demand_metrics(
    *,
    facilities: list[Facility],
    population: PopulationObservation | None,
    methodology_version_code: str,
) -> list[dict[str, Any]]:
    """Compute traceable capacity-vs-demand indicators across relevant sectors."""
    now = datetime.now(UTC)
    pop_outdated, pop_limitations = _population_age_state(population)
    pop_source = (
        f"{population.source_name} ({population.reference_year})"
        if population is not None
        else "Unavailable"
    )
    pop_dates = (
        {
            "population_reference_year": population.reference_year,
            "population_collection_date": (
                population.collection_date.isoformat() if population.collection_date else None
            ),
        }
        if population is not None
        else {}
    )

    by_cat: dict[str, list[Facility]] = {}
    for f in facilities:
        by_cat.setdefault(f.category.code, []).append(f)

    results: list[dict[str, Any]] = []

    def _base_record(
        *,
        category_code: str,
        metric_code: str,
        metric_name: str,
        state: str,
        value: float | None,
        unit: str,
        formula: str,
        inputs: dict[str, Any],
        sources: list[str],
        limitations: list[str],
        confidence_tier: str,
    ) -> dict[str, Any]:
        return {
            "category_code": category_code,
            "metric_code": metric_code,
            "metric_name": metric_name,
            "state": state,
            "numeric_value": value,
            "unit": unit,
            "formula": formula,
            "inputs": inputs,
            "input_sources": sources,
            "reference_dates": pop_dates,
            "methodology_version_code": methodology_version_code,
            "confidence_tier": confidence_tier,
            "limitations": limitations,
            "calculated_at": now,
        }

    # 1. Education: classroom seat capacity vs school-age demand & enrolment utilization
    edu_facs = by_cat.get("education", [])
    total_classrooms, cls_sources = _cap_metric_sum(edu_facs, "classrooms")
    total_enrolment, enr_sources = _cap_metric_sum(edu_facs, "enrolled_students")
    total_student_cap, cap_sources = _cap_metric_sum(edu_facs, "student_capacity")

    school_demand = population.school_age_population if population else None
    if total_classrooms is not None and school_demand and school_demand > 0:
        norm_seats = total_classrooms * 30.0
        ratio = round((norm_seats / school_demand) * 100.0, 2)
        state = "outdated_input" if pop_outdated else "calculated"
        if population and population.verification_status in {"unverified", "pending_verification"}:
            state = "pending_verification" if not pop_outdated else "outdated_input"
        results.append(
            _base_record(
                category_code="education",
                metric_code="edu_classroom_capacity_vs_demand_pct",
                metric_name="School Classroom Capacity vs. School-Age Population",
                state=state,
                value=ratio,
                unit="%",
                formula="(sum(classrooms) * 30 RTE seat factor / school_age_population) * 100",
                inputs={
                    "available_classrooms": total_classrooms,
                    "rte_seat_factor": 30,
                    "school_age_population": school_demand,
                },
                sources=[*cls_sources, pop_source],
                limitations=[
                    *pop_limitations,
                    "Uses RTE 30:1 primary seat guideline; verify multi-grade allocation locally.",
                ],
                confidence_tier="medium" if not pop_outdated else "low",
            )
        )
    else:
        results.append(
            _base_record(
                category_code="education",
                metric_code="edu_classroom_capacity_vs_demand_pct",
                metric_name="School Classroom Capacity vs. School-Age Population",
                state="insufficient_data",
                value=None,
                unit="%",
                formula="(sum(classrooms) * 30 / school_age_population) * 100",
                inputs={
                    "available_classrooms": total_classrooms,
                    "school_age_population": school_demand,
                },
                sources=[*cls_sources, pop_source],
                limitations=[
                    "Missing classroom capacity or documented school-age population; "
                    "omitted rather than assumed zero."
                ],
                confidence_tier="insufficient",
            )
        )

    if total_enrolment is not None and total_student_cap and total_student_cap > 0:
        util_pct = round((total_enrolment / total_student_cap) * 100.0, 2)
        results.append(
            _base_record(
                category_code="education",
                metric_code="edu_enrolment_utilization_pct",
                metric_name="School Enrolment vs. Sanctioned Student Capacity",
                state="calculated",
                value=util_pct,
                unit="%",
                formula="(sum(enrolled_students) / sum(student_capacity)) * 100",
                inputs={
                    "enrolled_students": total_enrolment,
                    "student_capacity": total_student_cap,
                },
                sources=[*enr_sources, *cap_sources],
                limitations=[],
                confidence_tier="medium",
            )
        )

    # 2. Healthcare: beds per 10,000 population
    health_facs = by_cat.get("healthcare", [])
    total_beds, bed_sources = _cap_metric_sum(health_facs, "beds")
    health_pop = (
        (population.healthcare_target_population or population.total_population)
        if population
        else None
    )
    if total_beds is not None and health_pop and health_pop > 0:
        beds_per_10k = round((total_beds / health_pop) * 10000.0, 2)
        state = "outdated_input" if pop_outdated else "calculated"
        results.append(
            _base_record(
                category_code="healthcare",
                metric_code="health_beds_per_10k_pop",
                metric_name="Healthcare Beds per 10,000 Documented Population",
                state=state,
                value=beds_per_10k,
                unit="beds/10k pop",
                formula="(sum(beds) / target_population) * 10000",
                inputs={"total_beds": total_beds, "target_population": health_pop},
                sources=[*bed_sources, pop_source],
                limitations=[
                    *pop_limitations,
                    "Village-level beds exclude neighboring GP/Block PHCs/CHCs "
                    "(Phase 6 catchment).",
                ],
                confidence_tier="medium" if not pop_outdated else "low",
            )
        )
    elif health_facs:
        results.append(
            _base_record(
                category_code="healthcare",
                metric_code="health_beds_per_10k_pop",
                metric_name="Healthcare Beds per 10,000 Documented Population",
                state="insufficient_data",
                value=None,
                unit="beds/10k pop",
                formula="(sum(beds) / target_population) * 10000",
                inputs={"total_beds": total_beds, "target_population": health_pop},
                sources=[*bed_sources, pop_source],
                limitations=[
                    "Missing inpatient bed capacity or population demand record.",
                ],
                confidence_tier="insufficient",
            )
        )

    # 3. Drinking Water: households served vs documented drinking-water households
    water_facs = by_cat.get("drinking_water", [])
    hh_served, hh_cov_sources = _coverage_sum(water_facs, "households_served")
    water_hh_demand = (
        (population.drinking_water_households or population.household_count)
        if population
        else None
    )
    if hh_served is not None and water_hh_demand and water_hh_demand > 0:
        cov_pct = round(min(100.0, (hh_served / water_hh_demand) * 100.0), 2)
        state = "outdated_input" if pop_outdated else "calculated"
        results.append(
            _base_record(
                category_code="drinking_water",
                metric_code="water_household_coverage_pct",
                metric_name="Documented Households Served with Drinking Water (%)",
                state=state,
                value=cov_pct,
                unit="%",
                formula="(sum(households_served) / total_water_households) * 100",
                inputs={
                    "households_served": hh_served,
                    "total_water_households": water_hh_demand,
                },
                sources=[*hh_cov_sources, pop_source],
                limitations=[
                    *pop_limitations,
                    "Self-reported household coverage capped at 100% "
                    "pending FHTC meter verification.",
                ],
                confidence_tier="medium" if not pop_outdated else "low",
            )
        )
    else:
        results.append(
            _base_record(
                category_code="drinking_water",
                metric_code="water_household_coverage_pct",
                metric_name="Documented Households Served with Drinking Water (%)",
                state="insufficient_data",
                value=None,
                unit="%",
                formula="(sum(households_served) / total_water_households) * 100",
                inputs={
                    "households_served": hh_served,
                    "total_water_households": water_hh_demand,
                },
                sources=[*hh_cov_sources, pop_source],
                limitations=[
                    "Requires both drinking-water service coverage and village household count."
                ],
                confidence_tier="insufficient",
            )
        )

    return results
