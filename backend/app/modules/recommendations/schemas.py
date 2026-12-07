"""Pydantic v2 request and response schemas for Phase 8 Recommendations & Simulation."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RecommendationMethodologyItem(BaseModel):
    """Serialized versioned recommendation methodology & cost catalog."""

    id: uuid.UUID
    version_code: str
    name: str
    description: str
    priority_weights_json: dict[str, Any]
    intervention_rules_json: dict[str, Any]
    cost_norms_json: dict[str, Any]
    is_active: bool
    is_default: bool
    created_at: datetime


class RecommendationMethodologyCreateRequest(BaseModel):
    """Create a custom methodology profile or attach verified/configured cost norms."""

    version_code: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=3, max_length=180)
    description: str = ""
    base_version_code: str | None = "v1.0-phase8-baseline"
    priority_weights_json: dict[str, Any] | None = None
    intervention_rules_json: dict[str, Any] | None = None
    cost_norms_json: dict[str, Any] | None = None
    set_as_default: bool = False


class RecommendationRunRequest(BaseModel):
    """Trigger a traceable recommendation generation run from a Phase 7 gap run."""

    gap_run_id: uuid.UUID
    methodology_version_code: str | None = None
    facility_category_code: str | None = None
    include_alternatives: bool = True
    override_cost_norms: dict[str, Any] | None = None


class RecommendationRunSummaryResponse(BaseModel):
    """Summary of a persisted recommendation generation run."""

    id: uuid.UUID
    organization_id: uuid.UUID | None
    region_entity_id: uuid.UUID | None
    region_name: str | None
    gap_run_id: uuid.UUID
    methodology_version_code: str
    facility_category_code: str | None
    status: str
    summary_json: dict[str, Any]
    is_synthetic: bool
    created_at: datetime


class DevelopmentRecommendationItem(BaseModel):
    """Serialized candidate intervention with cost status and 10-point traceability."""

    id: uuid.UUID
    run_id: uuid.UUID
    source_gap_id: uuid.UUID
    village_id: uuid.UUID
    village_name: str
    village_lgd_code: str | None
    category_id: uuid.UUID
    facility_category_code: str
    facility_category_name: str
    target_facility_id: uuid.UUID | None
    target_facility_name: str | None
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
    traceability_json: dict[str, Any]
    is_synthetic: bool
    created_at: datetime


class RecommendationRunDetailResponse(BaseModel):
    """Full recommendation run detail including ranked top items & epistemic counts."""

    run: RecommendationRunSummaryResponse
    recommendations: list[DevelopmentRecommendationItem]


class PaginatedRecommendationsResponse(BaseModel):
    """Paginated & filtered candidate recommendations list."""

    items: list[DevelopmentRecommendationItem]
    total: int
    page: int
    page_size: int
    has_next: bool


class SimulationAssumptionsInput(BaseModel):
    """Explicit scenario assumptions documented in simulation output."""

    demand_growth_pct: float = Field(default=0.0, ge=-20.0, le=50.0)
    adoption_factor: float = Field(default=0.90, ge=0.10, le=1.0)
    capacity_utilization_factor: float = Field(default=0.85, ge=0.10, le=1.0)
    travel_speed_factor: float = Field(default=1.0, ge=0.50, le=1.50)
    sensitivity_variance_pct: float = Field(default=15.0, ge=0.0, le=50.0)


class SimulationInterventionSelectionInput(BaseModel):
    """Selected candidate intervention in a counterfactual scenario."""

    recommendation_id: uuid.UUID
    custom_scale_factor: float = Field(default=1.0, ge=0.1, le=5.0)
    custom_cost_override_inr: float | None = Field(default=None, ge=0.0)
    notes: str = ""


class ImpactSimulationCreateRequest(BaseModel):
    """Create and execute a counterfactual Impact Simulation scenario."""

    recommendation_run_id: uuid.UUID
    name: str = Field(min_length=2, max_length=180)
    description: str = ""
    items: list[SimulationInterventionSelectionInput] = Field(min_length=1)
    assumptions: SimulationAssumptionsInput = Field(default_factory=SimulationAssumptionsInput)
    resolve_mutual_exclusion: bool = False


class SimulationVillageOutcomeItem(BaseModel):
    """Per-(village, category) counterfactual simulated impact row."""

    id: uuid.UUID
    village_id: uuid.UUID
    village_name: str
    facility_category_code: str
    baseline_gap_status: str
    simulated_gap_status: str
    baseline_severity_score: float | None
    simulated_severity_score: float | None
    severity_delta: float | None
    baseline_travel_time_min: float | None
    simulated_travel_time_min: float | None
    travel_time_delta_min: float | None
    baseline_capacity: float | None
    simulated_capacity: float | None
    capacity_delta: float | None
    baseline_unmet_demand: float | None
    simulated_unmet_demand: float | None
    unmet_demand_delta: float | None
    population_newly_served: int | None
    coverage_delta_pct: float | None
    sensitivity_low_pct: float | None
    sensitivity_high_pct: float | None
    explainability_json: dict[str, Any]
    is_simulated: bool
    is_synthetic: bool


class SimulationScenarioSummaryResponse(BaseModel):
    """Summary of a persisted counterfactual impact simulation scenario."""

    id: uuid.UUID
    organization_id: uuid.UUID | None
    recommendation_run_id: uuid.UUID
    baseline_gap_run_id: uuid.UUID
    name: str
    description: str
    assumptions_json: dict[str, Any]
    is_simulated: bool
    status: str
    summary_json: dict[str, Any]
    is_synthetic: bool
    created_at: datetime


class SimulationScenarioDetailResponse(BaseModel):
    """Detailed scenario with selected interventions and simulated village outcomes."""

    scenario: SimulationScenarioSummaryResponse
    selected_recommendations: list[DevelopmentRecommendationItem]
    village_outcomes: list[SimulationVillageOutcomeItem]


class ScenarioComparisonVillageDiff(BaseModel):
    """Per-village-category side-by-side delta between Scenario A and Scenario B."""

    village_id: uuid.UUID
    village_name: str
    facility_category_code: str
    scenario_a_status: str | None
    scenario_b_status: str | None
    scenario_a_pop_served: int | None
    scenario_b_pop_served: int | None
    scenario_a_severity_delta: float | None
    scenario_b_severity_delta: float | None
    scenario_a_travel_time_delta_min: float | None
    scenario_b_travel_time_delta_min: float | None


class ScenarioComparisonResponse(BaseModel):
    """Side-by-side comparison of two counterfactual impact simulation scenarios."""

    scenario_a: SimulationScenarioSummaryResponse
    scenario_b: SimulationScenarioSummaryResponse
    comparison_metrics: dict[str, Any]
    village_diffs: list[ScenarioComparisonVillageDiff]
    is_simulated: bool = True
    explicit_disclaimer: str


class RecommendationDashboardSummaryResponse(BaseModel):
    """Workspace landing summary for Phase 8 Recommendations & Impact Simulation."""

    total_recommendation_runs: int
    total_simulation_scenarios: int
    latest_run: RecommendationRunSummaryResponse | None
    eligibility_counts: dict[str, int]
    intervention_category_counts: dict[str, int]
    cost_status_counts: dict[str, int]
    latest_scenarios: list[SimulationScenarioSummaryResponse]
    methodologies: list[RecommendationMethodologyItem]
    khordha_pilot_ready: bool
    khordha_status_note: str
