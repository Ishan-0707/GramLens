"""Pydantic schemas for Phase 7 Infrastructure Gap Detection & Intelligence Engine."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

FindingStatus = Literal[
    "confirmed_gap",
    "suspected_gap",
    "insufficient_data",
    "not_assessed",
    "no_identified_gap",
]

GapType = Literal[
    "missing_facility",
    "non_operational_facility",
    "poor_condition",
    "insufficient_capacity",
    "insufficient_coverage",
    "accessibility_deficiency",
    "multi_factor_deficit",
    "none",
]

SeverityBand = Literal["critical", "high", "moderate", "low", "none", "undetermined"]


class GapMethodologyItem(BaseModel):
    id: uuid.UUID
    version_code: str
    name: str
    description: str
    terrain_profile: str
    category_norms_json: dict[str, Any]
    severity_weights_json: dict[str, Any]
    is_active: bool
    is_default: bool
    created_at: datetime


class GapMethodologyCreateRequest(BaseModel):
    version_code: str = Field(..., min_length=3, max_length=64)
    name: str = Field(..., min_length=3, max_length=180)
    description: str = Field(default="", max_length=1000)
    terrain_profile: Literal["plain", "hilly_tribal", "coastal", "custom"] = "custom"
    base_version_code: str | None = Field(default="v1.0-phase7-plain", max_length=64)
    category_norms_override: dict[str, dict[str, Any]] | None = None
    severity_weights_override: dict[str, float] | None = None
    is_default: bool = False


class GapRunRequest(BaseModel):
    region_entity_id: uuid.UUID | None = None
    methodology_version_code: str | None = None
    accessibility_run_id: uuid.UUID | None = None
    facility_category_code: str | None = None
    include_synthetic: bool = False


class VillageGapItem(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    village_id: uuid.UUID
    village_name: str
    village_lgd_code: str | None
    category_id: uuid.UUID
    facility_category_code: str
    facility_category_name: str
    primary_facility_id: uuid.UUID | None
    primary_facility_name: str | None
    finding_status: FindingStatus
    gap_type: GapType
    triggered_dimensions: list[str]
    severity_score: float | None
    severity_band: SeverityBand
    population_total: int | None
    population_reference_year: int | None
    demand_value: float | None
    supply_value: float | None
    deficit_value: float | None
    travel_time_minutes: float | None
    network_distance_m: float | None
    e2sfca_score: float | None
    facility_condition_score: float | None
    confidence_score: float
    confidence_tier: str
    classification_reason: str
    missing_or_outdated_inputs: list[str]
    norm_used: dict[str, Any]
    explainability: dict[str, Any]
    is_synthetic: bool
    detected_at: datetime


class RegionalGapSummaryItem(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    region_entity_id: uuid.UUID
    region_name: str
    region_lgd_code: str | None
    admin_level: str
    total_villages_count: int
    confirmed_gap_evaluations: int
    suspected_gap_evaluations: int
    insufficient_data_evaluations: int
    not_assessed_evaluations: int
    no_gap_evaluations: int
    affected_villages_count: int
    villages_with_incomplete_data_count: int
    avg_severity_score: float | None
    max_severity_score: float | None
    affected_population_confirmed_or_suspected: int | None
    villages_missing_population_count: int
    data_completeness_pct: float
    category_breakdown: dict[str, Any]
    limitations: list[str]
    is_synthetic: bool
    generated_at: datetime


class GapRunSummaryResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None
    region_entity_id: uuid.UUID | None
    methodology_version_code: str
    terrain_profile: str
    accessibility_run_id: uuid.UUID | None
    facility_category_code: str | None
    status: str
    summary: dict[str, Any]
    is_synthetic: bool
    created_at: datetime


class GapRunDetailResponse(GapRunSummaryResponse):
    village_gaps: list[VillageGapItem]
    regional_summaries: list[RegionalGapSummaryItem]


class PaginatedVillageGapsResponse(BaseModel):
    items: list[VillageGapItem]
    total: int
    page: int
    page_size: int
    has_next: bool


class GapDashboardSummaryResponse(BaseModel):
    total_runs: int
    active_methodology_version: str | None
    active_terrain_profile: str | None
    latest_run: GapRunSummaryResponse | None
    epistemic_counts: dict[str, int]
    gap_type_counts: dict[str, int]
    severity_band_counts: dict[str, int]
    khordha_status: dict[str, Any]
