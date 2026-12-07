"""Pydantic v2 request and response schemas for Phase 6 GIS Accessibility & Connectivity."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

TravelMode = Literal["walking", "cycling", "motorized"]
SeasonMode = Literal["dry", "monsoon"]
AccessibilityState = Literal[
    "calculated",
    "insufficient_data",
    "outdated_input",
    "unverified_network",
    "disconnected",
    "not_applicable",
]


class NetworkTopologyReportItem(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    total_segments: int
    valid_segments: int
    rejected_segments: int
    duplicate_segments: int
    snapped_endpoints: int
    junction_count: int
    connected_components_count: int
    largest_component_segments: int
    isolated_segments_count: int
    connectivity_ratio_pct: float
    rejections: list[dict[str, Any]]
    notes: list[str]
    generated_at: datetime


class RoadNetworkDatasetItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None
    region_entity_id: uuid.UUID | None
    dataset_code: str
    name: str
    version_number: int
    version_label: str
    source_name: str
    source_type: str
    publication_date: date | None
    license_info: str
    source_crs: str
    snap_tolerance_meters: float
    epistemic_classification: str
    topology_status: str
    is_active: bool
    is_synthetic: bool
    created_at: datetime
    latest_topology_report: NetworkTopologyReportItem | None = None


class RoadIngestionResponse(BaseModel):
    dataset: RoadNetworkDatasetItem
    topology_report: NetworkTopologyReportItem


class RoadSegmentItem(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    external_segment_id: str | None
    name: str | None
    road_class: str
    surface_type: str
    physical_condition: str
    width_m: float | None
    length_m: float
    one_way: str
    has_bridge_or_culvert: bool
    seasonal_restricted: bool
    monsoon_passable: bool
    allowed_modes: list[str]
    component_id: int
    source_name: str
    epistemic_classification: str
    is_valid_topology: bool


class AccessibilityMethodologyItem(BaseModel):
    id: uuid.UUID
    version_code: str
    name: str
    description: str
    travel_modes: dict[str, Any]
    category_thresholds: dict[str, Any]
    e2sfca_config: dict[str, Any]
    is_active: bool
    is_default: bool
    created_at: datetime


class AccessibilityMethodologyCreateRequest(BaseModel):
    version_code: str = Field(..., min_length=2, max_length=48)
    name: str = Field(..., min_length=3, max_length=160)
    description: str = Field(default="", max_length=1000)
    clone_from_version_code: str = Field(default="v1.0-phase6", max_length=48)
    travel_modes: dict[str, Any] | None = None
    category_thresholds: dict[str, Any] | None = None
    e2sfca_config: dict[str, Any] | None = None
    make_default: bool = False


class RouteCalculationRequest(BaseModel):
    origin_village_id: uuid.UUID
    destination_facility_id: uuid.UUID | None = None
    facility_category_code: str | None = None
    dataset_id: uuid.UUID | None = None
    methodology_version_code: str | None = None
    travel_mode: TravelMode = "motorized"
    season_mode: SeasonMode = "dry"
    max_snap_distance_m: float = Field(default=2000.0, ge=50.0, le=50000.0)


class RouteCalculationResponse(BaseModel):
    origin_village_id: uuid.UUID
    origin_village_name: str
    destination_facility_id: uuid.UUID | None
    destination_facility_name: str | None
    facility_category_code: str
    state: AccessibilityState
    travel_mode: TravelMode
    season_mode: SeasonMode
    straight_line_distance_m: float | None
    network_distance_m: float | None
    estimated_travel_time_min: float | None
    assumed_speed_kmh: float | None
    origin_snap_distance_m: float | None
    dest_snap_distance_m: float | None
    route_available: bool
    route_geojson: dict[str, Any] | None
    limitations: list[str]
    explainability: dict[str, Any]


class AccessibilityRunRequest(BaseModel):
    region_entity_id: uuid.UUID | None = None
    dataset_id: uuid.UUID | None = None
    methodology_version_code: str | None = None
    facility_category_code: str | None = None
    travel_mode: TravelMode = "motorized"
    season_mode: SeasonMode = "dry"
    threshold_minutes: float | None = Field(default=None, gt=0.0, le=300.0)
    include_synthetic: bool = True
    max_snap_distance_m: float = Field(default=2000.0, ge=50.0, le=50000.0)


class VillageAccessibilityItem(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    village_id: uuid.UUID
    village_name: str
    village_lgd_code: str | None
    facility_category_code: str
    nearest_facility_id: uuid.UUID | None
    nearest_facility_name: str | None
    state: AccessibilityState
    straight_line_distance_m: float | None
    network_distance_m: float | None
    estimated_travel_time_min: float | None
    assumed_speed_kmh: float | None
    origin_snap_distance_m: float | None
    dest_snap_distance_m: float | None
    route_available: bool
    route_geojson: dict[str, Any] | None
    e2sfca_score: float | None
    e2sfca_state: str
    population_total: int | None
    population_reference_year: int | None
    facility_capacity_summary: dict[str, Any]
    confidence_score: float
    confidence_tier: str
    limitations: list[str]
    explainability: dict[str, Any]
    calculated_at: datetime


class FacilityServiceAreaItem(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    facility_id: uuid.UUID
    facility_name: str
    facility_category_code: str
    travel_mode: TravelMode
    season_mode: SeasonMode
    threshold_minutes: float
    state: AccessibilityState
    covered_villages_count: int
    uncovered_villages_count: int
    disconnected_villages_count: int
    covered_population: int | None
    area_sq_km: float | None
    covered_village_ids: list[str]
    service_area_geojson: dict[str, Any] | None
    limitations: list[str]
    explainability: dict[str, Any]
    generated_at: datetime


class AccessibilityRunResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None
    region_entity_id: uuid.UUID | None
    dataset_id: uuid.UUID | None
    methodology_version_code: str
    travel_mode: TravelMode
    season_mode: SeasonMode
    facility_category_code: str | None
    threshold_minutes: float | None
    status: str
    summary: dict[str, Any]
    is_synthetic: bool
    created_at: datetime
    village_results: list[VillageAccessibilityItem] = Field(default_factory=list)
    service_areas: list[FacilityServiceAreaItem] = Field(default_factory=list)


class AccessibilityDashboardSummaryResponse(BaseModel):
    routing_engine_selected: str
    routing_engine_rationale: str
    total_road_datasets: int
    total_road_segments: int
    validated_network_datasets: int
    total_analysis_runs: int
    villages_evaluated: int
    villages_reachable_within_threshold: int
    villages_disconnected: int
    villages_insufficient_or_outdated: int
    facilities_analyzed: int
    service_areas_generated: int
    documented_population_total: int | None
    documented_population_covered: int | None
    latest_run_id: uuid.UUID | None
    methodology_version_code: str
    notes: list[str]
