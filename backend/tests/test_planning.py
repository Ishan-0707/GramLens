import uuid

import pytest
from pydantic import ValidationError

from app.api.v1.routes.intelligence import PlanningConstraints, PortfolioPlanningRequest
from app.modules.recommendations.planning import (
    optimize_constrained_portfolio,
    optimize_development_portfolio,
    preview_roadmap_schedule,
    schedule_portfolio,
)


def intervention(
    recommendation_id: str,
    *,
    sector: str = "water",
    village: str = "village-a",
    cost: float | None = 50,
    priority: float = 50,
) -> dict[str, object]:
    return {
        "recommendation_id": recommendation_id,
        "facility_category_code": sector,
        "village_id": village,
        "indicative_cost_inr": cost,
        "cost_status": "user_configured" if cost is not None else "insufficient_data",
        "cost_source": "approved test source" if cost is not None else None,
        "priority_score": priority,
        "expected_beneficiaries": 100,
        "mutual_exclusion_group_key": recommendation_id,
    }


def test_exact_optimizer_never_rounds_a_cost_down_below_the_budget_ceiling() -> None:
    result = optimize_development_portfolio(
        interventions=[intervention("expensive", cost=100.02)],
        budget_inr=100.01,
    )

    assert result["selected"] == []
    assert result["total_cost_inr"] == 0


def test_sector_constraint_codes_are_normalized_and_duplicate_keys_rejected() -> None:
    constraints = PlanningConstraints.model_validate({"sector_min_inr": {" water ": 10}})
    assert constraints.sector_min_inr == {"water": 10}

    with pytest.raises(ValidationError, match="Duplicate sector category code"):
        PlanningConstraints.model_validate({"sector_min_inr": {"water": 10, " water ": 20}})


def test_optimizer_request_defaults_to_empty_constraints_and_accepts_explicit_constraints() -> None:
    default_request = PortfolioPlanningRequest(recommendation_run_id=uuid.uuid4())
    constrained_request = PortfolioPlanningRequest(
        recommendation_run_id=uuid.uuid4(),
        constraints={"sector_min_inr": {"health": 10}},
    )

    assert default_request.constraints.sector_min_inr == {}
    assert constrained_request.constraints.sector_min_inr == {"health": 10}


def test_constrained_optimizer_enforces_sector_and_geographic_spread_caps() -> None:
    result = optimize_constrained_portfolio(
        interventions=[
            intervention("health-a", sector="health", village="village-a", cost=60, priority=90),
            intervention(
                "education-b", sector="education", village="village-b", cost=50, priority=80
            ),
            intervention("health-b", sector="health", village="village-b", cost=30, priority=60),
            intervention("unknown", sector="water", village="village-c", cost=None),
        ],
        budget_inr=120,
        sector_min_inr={"education": 50},
        sector_max_inr={"health": 60},
        max_village_budget_share_pct=50,
    )

    assert {item["recommendation_id"] for item in result["selected"]} == {
        "health-a",
        "education-b",
    }
    assert result["sector_allocations_inr"] == {"education": 50, "health": 60}
    assert result["village_budget_cap_inr"] == 60
    assert [item["recommendation_id"] for item in result["missing_cost_inputs"]] == ["unknown"]


def test_constrained_optimizer_reports_infeasible_minimum_without_partial_plan() -> None:
    result = optimize_constrained_portfolio(
        interventions=[intervention("water", cost=20)],
        budget_inr=100,
        sector_min_inr={"health": 10},
    )

    assert result["status"] == "infeasible_constraints"
    assert result["selected"] == []


def test_schedule_requires_source_backed_durations_and_respects_dependencies() -> None:
    selected = [
        {
            "recommendation_id": "first",
            "cost_inr": 100,
            "cost_status": "user_configured",
            "cost_source": "approved test estimate",
        },
        {
            "recommendation_id": "second",
            "cost_inr": 50,
            "cost_status": "estimated",
            "cost_source": "district project schedule",
        },
    ]
    result = schedule_portfolio(
        selected=selected,
        annual_budgets={2027: 100, 2028: 50},
        duration_inputs={
            "first": {"months": 12, "source": "approved engineering estimate"},
            "second": {"months": 6, "source": "district project schedule"},
        },
        dependencies=[
            {
                "recommendation_id": "second",
                "depends_on_recommendation_id": "first",
            }
        ],
    )

    assert result["status"] == "scheduled"
    assert [(item["recommendation_id"], item["start_year"]) for item in result["scheduled"]] == [
        ("first", 2027),
        ("second", 2028),
    ]
    assert result["annual_remaining_budget_inr"] == {2027: 0, 2028: 0}


def test_schedule_does_not_infer_missing_duration() -> None:
    result = schedule_portfolio(
        selected=[{"recommendation_id": "first", "cost_inr": 25}],
        annual_budgets={2027: 100},
        duration_inputs={},
        dependencies=[],
    )

    assert result["status"] == "partially_scheduled"
    assert result["scheduled"] == []
    assert "no duration is inferred" in result["unscheduled"][0]["reason"]


def test_schedule_rejects_costs_without_provenance() -> None:
    result = schedule_portfolio(
        selected=[
            {
                "recommendation_id": "first",
                "cost_inr": 25,
                "cost_status": "user_configured",
            }
        ],
        annual_budgets={2027: 100},
        duration_inputs={"first": {"months": 6, "source": "approved estimate"}},
        dependencies=[],
    )

    assert result["scheduled"] == []
    assert "source-backed known cost" in result["unscheduled"][0]["reason"]


def test_schedule_rejects_dependency_cycles() -> None:
    with pytest.raises(ValueError, match="contain a cycle"):
        schedule_portfolio(
            selected=[
                {"recommendation_id": "first", "cost_inr": 25},
                {"recommendation_id": "second", "cost_inr": 25},
            ],
            annual_budgets={2027: 100},
            duration_inputs={
                "first": {"months": 6, "source": "source a"},
                "second": {"months": 6, "source": "source b"},
            },
            dependencies=[
                {"recommendation_id": "first", "depends_on_recommendation_id": "second"},
                {"recommendation_id": "second", "depends_on_recommendation_id": "first"},
            ],
        )


def test_schedule_prioritizes_higher_priority_and_tracks_periods_and_yearly_allocations() -> None:
    result = schedule_portfolio(
        selected=[
            {
                "recommendation_id": "low_prio",
                "village_id": "village-a",
                "priority_score": 40.0,
                "expected_beneficiaries": 120,
                "cost_inr": 100,
                "cost_status": "user_configured",
                "cost_source": "District SOR",
            },
            {
                "recommendation_id": "high_prio",
                "village_id": "village-a",
                "priority_score": 95.0,
                "expected_beneficiaries": 200,
                "cost_inr": 100,
                "cost_status": "estimated",
                "cost_source": "PHE Estimate",
            },
        ],
        annual_budgets={2027: 100, 2028: 100},
        duration_inputs={
            "low_prio": {"months": 6, "source": "District works plan"},
            "high_prio": {"months": 14, "source": "PHE engineering norm"},
        },
        dependencies=[],
    )

    assert result["status"] == "scheduled"
    scheduled = {item["recommendation_id"]: item for item in result["scheduled"]}
    assert scheduled["high_prio"]["start_year"] == 2027
    assert scheduled["high_prio"]["start_month"] == 1
    assert scheduled["high_prio"]["end_year"] == 2028
    assert scheduled["high_prio"]["end_month"] == 2
    assert scheduled["high_prio"]["start_period"] == "FY2027-M01"
    assert scheduled["high_prio"]["end_period"] == "FY2028-M02"
    assert scheduled["low_prio"]["start_year"] == 2028
    assert scheduled["low_prio"]["start_period"] == "FY2028-M01"
    assert scheduled["low_prio"]["end_period"] == "FY2028-M06"
    # Both share village-a so deduplicated beneficiaries stays at 1 unique village;
    # sum per fiscal year retains expected_beneficiaries sum (200 + 120)
    assert result["total_expected_beneficiaries"] == 1
    assert result["total_scheduled_cost_inr"] == 200.0
    assert [row["year"] for row in result["yearly_allocations"]] == [2027, 2028]
    assert result["yearly_allocations"][0]["allocated_inr"] == 100.0
    assert result["yearly_allocations"][0]["expected_beneficiaries_sum"] == 200
    assert result["yearly_allocations"][1]["allocated_inr"] == 100.0


def test_preview_roadmap_schedule_returns_structured_conflicts_on_cycle() -> None:
    preview = preview_roadmap_schedule(
        selected=[
            {
                "recommendation_id": "a",
                "cost_inr": 50,
                "cost_status": "user_configured",
                "cost_source": "SOR",
            },
            {
                "recommendation_id": "b",
                "cost_inr": 50,
                "cost_status": "user_configured",
                "cost_source": "SOR",
            },
        ],
        annual_budgets={2027: 100},
        duration_inputs={
            "a": {"months": 6, "source": "SOR"},
            "b": {"months": 6, "source": "SOR"},
        },
        dependencies=[
            {"recommendation_id": "a", "depends_on_recommendation_id": "b"},
            {"recommendation_id": "b", "depends_on_recommendation_id": "a"},
        ],
    )

    assert preview["status"] == "infeasible_schedule"
    assert preview["scheduled"] == []
    assert any(c["conflict_type"] == "dependency_cycle" for c in preview["conflicts"])

