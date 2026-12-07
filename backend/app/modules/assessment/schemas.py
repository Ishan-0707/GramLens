"""Pydantic schemas for Phase 5 assessment methodology, facilities, population & profiles."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

StructuralCondition = Literal[
    "excellent", "good", "fair", "poor", "critical", "not_assessed"
]
FunctionalCondition = Literal[
    "fully_functional", "partially_functional", "non_functional", "not_assessed"
]
OperationalReadiness = Literal["ready", "partially_ready", "not_ready", "not_assessed"]
MaintenanceRequirement = Literal[
    "none", "routine", "major_repair", "rehabilitation", "replacement", "not_assessed"
]
WorkflowStatus = Literal["draft", "submitted", "approved", "rejected", "superseded"]
MetricState = Literal[
    "calculated", "insufficient_data", "outdated_input", "pending_verification", "not_applicable"
]
ConfidenceTier = Literal["high", "medium", "low", "insufficient"]


# ---------------------------------------------------------------------------
# Methodology, Templates & Criteria
# ---------------------------------------------------------------------------
class AssessmentCriterionItem(BaseModel):
    id: uuid.UUID
    criterion_code: str
    name: str
    description: str
    applicable_facility_type_codes: list[str]
    measurement_definition: str
    data_type: str
    unit: str | None
    assessment_method: str
    acceptable_values_json: dict[str, Any]
    threshold_json: dict[str, Any]
    threshold_authority_type: str
    threshold_source: str | None
    threshold_publication_date: date | None
    threshold_applicability: str | None
    required_evidence: str
    freshness_max_days: int
    confidence_requirement: str
    weight: float | None
    display_order: int


class AssessmentTemplateItem(BaseModel):
    id: uuid.UUID
    methodology_version_id: uuid.UUID
    methodology_version_code: str
    category_id: uuid.UUID | None
    category_code: str
    code: str
    name: str
    description: str
    checklist_schema_json: dict[str, Any]
    is_system: bool
    is_active: bool
    criteria: list[AssessmentCriterionItem]


class AssessmentMethodologyVersionItem(BaseModel):
    id: uuid.UUID
    version_code: str
    name: str
    description: str
    scoring_policy_json: dict[str, Any]
    is_active: bool
    is_default: bool
    created_at: datetime


class CriterionCreateRequest(BaseModel):
    criterion_code: str = Field(..., min_length=2, max_length=80, pattern="^[a-z0-9_]+$")
    name: str = Field(..., min_length=2, max_length=160)
    description: str = Field(default="", max_length=800)
    applicable_facility_type_codes: list[str] = Field(default_factory=list)
    measurement_definition: str = Field(default="", max_length=500)
    data_type: Literal[
        "boolean", "integer", "number", "categorical", "rating_1_5", "text"
    ] = "categorical"
    unit: str | None = Field(default=None, max_length=48)
    assessment_method: str = Field(default="field_inspection", max_length=64)
    acceptable_values_json: dict[str, Any] = Field(default_factory=dict)
    threshold_json: dict[str, Any] = Field(default_factory=dict)
    threshold_authority_type: Literal[
        "official_standard", "gramlens_assessment_rule"
    ] = "gramlens_assessment_rule"
    threshold_source: str | None = Field(default=None, max_length=240)
    threshold_publication_date: date | None = None
    threshold_applicability: str | None = Field(default=None, max_length=400)
    required_evidence: str = Field(default="", max_length=400)
    freshness_max_days: int = Field(default=365, ge=1, le=3650)
    confidence_requirement: str = Field(default="medium", max_length=24)
    weight: float | None = Field(default=None, ge=0.0, le=1.0)


class MethodologyVersionCreateRequest(BaseModel):
    version_code: str = Field(..., min_length=3, max_length=48, pattern="^[a-z0-9._-]+$")
    name: str = Field(..., min_length=3, max_length=160)
    description: str = Field(default="", max_length=1000)
    clone_from_version_code: str | None = Field(default="v1.0-phase5")
    make_default: bool = False


class TemplateCreateRequest(BaseModel):
    methodology_version_code: str = Field(default="v1.0-phase5")
    category_code: str = Field(..., min_length=2, max_length=64)
    code: str = Field(..., min_length=2, max_length=80, pattern="^[a-z0-9_]+$")
    name: str = Field(..., min_length=2, max_length=160)
    description: str = Field(default="", max_length=800)
    checklist_schema_json: dict[str, Any] = Field(default_factory=dict)
    criteria: list[CriterionCreateRequest] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Population & Service Demand Observations
# ---------------------------------------------------------------------------
class PopulationObservationCreateRequest(BaseModel):
    geographic_entity_id: uuid.UUID
    organization_id: uuid.UUID | None = None
    reference_year: int = Field(..., ge=1950, le=2100)
    observation_period: str = Field(default="annual", max_length=64)
    measurement_definition: str = Field(..., min_length=3, max_length=500)
    total_population: int | None = Field(default=None, ge=0)
    household_count: int | None = Field(default=None, ge=0)
    school_age_population: int | None = Field(default=None, ge=0)
    healthcare_target_population: int | None = Field(default=None, ge=0)
    drinking_water_households: int | None = Field(default=None, ge=0)
    agricultural_households: int | None = Field(default=None, ge=0)
    age_distribution_json: dict[str, Any] = Field(default_factory=dict)
    demand_indicators_json: dict[str, Any] = Field(default_factory=dict)
    source_name: str = Field(..., min_length=2, max_length=200)
    source_type: Literal[
        "official_census",
        "government_registry",
        "district_survey",
        "authorized_submission",
        "estimated",
        "synthetic_test_fixture",
    ] = "authorized_submission"
    collection_date: date | None = None
    publication_date: date | None = None
    epistemic_classification: Literal[
        "official_verified",
        "official_outdated",
        "field_surveyed",
        "user_submitted",
        "estimated",
        "unavailable",
    ] = "user_submitted"
    notes: str | None = Field(default=None, max_length=1000)
    is_synthetic: bool = False


class PopulationObservationItem(BaseModel):
    id: uuid.UUID
    geographic_entity_id: uuid.UUID
    geographic_entity_name: str
    reference_year: int
    observation_period: str
    measurement_definition: str
    total_population: int | None
    household_count: int | None
    school_age_population: int | None
    healthcare_target_population: int | None
    drinking_water_households: int | None
    agricultural_households: int | None
    age_distribution_json: dict[str, Any]
    demand_indicators_json: dict[str, Any]
    source_name: str
    source_type: str
    collection_date: date | None
    publication_date: date | None
    verification_status: str
    epistemic_classification: str
    confidence_level: str
    is_outdated: bool
    age_warning: str | None
    notes: str | None
    is_synthetic: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# Facility Assessments & Review Workflow
# ---------------------------------------------------------------------------
class EvidenceRefInput(BaseModel):
    label: str = Field(..., min_length=2, max_length=160)
    url_or_ref: str = Field(..., min_length=2, max_length=400)
    doc_type: Literal["photo", "survey_form", "official_extract", "lab_report", "other"] = "other"
    captured_at: date | None = None


class FacilityAssessmentCreateRequest(BaseModel):
    facility_id: uuid.UUID
    template_id: uuid.UUID | None = None
    methodology_version_code: str = Field(default="v1.0-phase5")
    assessment_date: date | None = None
    structural_condition: StructuralCondition = "not_assessed"
    functional_condition: FunctionalCondition = "not_assessed"
    operational_readiness: OperationalReadiness = "not_assessed"
    maintenance_requirement: MaintenanceRequirement = "not_assessed"
    deficiencies: list[str] = Field(default_factory=list)
    critical_defects: list[str] = Field(default_factory=list)
    observations: dict[str, Any] = Field(default_factory=dict)
    evidence_refs: list[EvidenceRefInput] = Field(default_factory=list)
    field_remarks: str | None = Field(default=None, max_length=2000)
    submit_immediately: bool = False

    @field_validator("deficiencies", "critical_defects")
    @classmethod
    def clean_list(cls, items: list[str]) -> list[str]:
        return [i.strip() for i in items if i and i.strip()]


class FacilityAssessmentUpdateRequest(BaseModel):
    structural_condition: StructuralCondition | None = None
    functional_condition: FunctionalCondition | None = None
    operational_readiness: OperationalReadiness | None = None
    maintenance_requirement: MaintenanceRequirement | None = None
    deficiencies: list[str] | None = None
    critical_defects: list[str] | None = None
    observations: dict[str, Any] | None = None
    evidence_refs: list[EvidenceRefInput] | None = None
    field_remarks: str | None = Field(default=None, max_length=2000)


class AssessmentReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    review_notes: str | None = Field(default=None, max_length=1000)


class FacilityAssessmentItem(BaseModel):
    id: uuid.UUID
    facility_id: uuid.UUID
    facility_name: str
    category_code: str
    facility_type_name: str
    geographic_entity_id: uuid.UUID
    geographic_entity_name: str
    template_id: uuid.UUID
    template_code: str
    methodology_version_code: str
    version_number: int
    assessor_user_id: uuid.UUID | None
    assessment_date: date
    workflow_status: WorkflowStatus
    verification_status: str
    structural_condition: StructuralCondition
    functional_condition: FunctionalCondition
    operational_readiness: OperationalReadiness
    maintenance_requirement: MaintenanceRequirement
    deficiencies: list[str]
    critical_defects: list[str]
    observations: dict[str, Any]
    evidence_refs: list[dict[str, Any]]
    field_remarks: str | None
    review_notes: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    condition_score: float | None
    readiness_score: float | None
    score_breakdown: dict[str, Any]
    score_status: str
    confidence_score: float
    confidence_tier: ConfidenceTier
    confidence_breakdown: dict[str, Any]
    is_synthetic: bool
    created_at: datetime
    updated_at: datetime


class PaginatedAssessmentsResponse(BaseModel):
    items: list[FacilityAssessmentItem]
    total: int
    page: int
    page_size: int
    has_next: bool


# ---------------------------------------------------------------------------
# Traceable Calculated Metrics, Village Profiles & Regional Profiles
# ---------------------------------------------------------------------------
class CalculatedMetricItem(BaseModel):
    metric_code: str
    metric_name: str
    category_code: str
    facility_id: uuid.UUID | None = None
    state: MetricState
    numeric_value: float | None
    unit: str
    formula: str
    inputs: dict[str, Any]
    input_sources: list[str]
    reference_dates: dict[str, Any]
    methodology_version_code: str
    confidence_tier: ConfidenceTier
    limitations: list[str]
    calculated_at: datetime


class VillageProfileResponse(BaseModel):
    id: uuid.UUID
    geographic_entity_id: uuid.UUID
    village_name: str
    lgd_code: str | None
    methodology_version_code: str
    version_number: int
    profile_status: str
    geographic_identity: dict[str, Any]
    infrastructure_inventory: dict[str, Any]
    service_capacity: dict[str, Any]
    infrastructure_assessment: dict[str, Any]
    population_profile: dict[str, Any]
    data_reliability: dict[str, Any]
    calculated_metrics: list[CalculatedMetricItem]
    facility_assessments: list[FacilityAssessmentItem]
    confidence_score: float
    confidence_tier: ConfidenceTier
    data_completeness_pct: float
    assessed_categories_count: int
    total_facilities_count: int
    verified_facilities_count: int
    is_synthetic: bool
    generated_at: datetime


class VillageProfileHistoryItem(BaseModel):
    id: uuid.UUID
    version_number: int
    methodology_version_code: str
    profile_status: str
    confidence_score: float
    confidence_tier: ConfidenceTier
    data_completeness_pct: float
    total_facilities_count: int
    verified_facilities_count: int
    assessed_categories_count: int
    generated_at: datetime


class RegionalProfileResponse(BaseModel):
    id: uuid.UUID
    geographic_entity_id: uuid.UUID
    region_name: str
    admin_level: str
    lgd_code: str | None
    methodology_version_code: str
    version_number: int
    total_villages: int
    assessed_villages: int
    partially_assessed_villages: int
    unassessed_villages: int
    aggregation_method_note: str
    inventory_summary: dict[str, Any]
    condition_distribution: dict[str, Any]
    operational_distribution: dict[str, Any]
    capacity_demand_summary: dict[str, Any]
    population_coverage: dict[str, Any]
    data_completeness_pct: float
    confidence_distribution: dict[str, Any]
    is_synthetic: bool
    generated_at: datetime


class AssessmentDashboardSummaryResponse(BaseModel):
    total_villages: int
    assessed_villages: int
    partially_assessed_villages: int
    unassessed_villages: int
    total_assessments: int
    draft_assessments: int
    pending_review_assessments: int
    approved_assessments: int
    rejected_assessments: int
    avg_data_completeness_pct: float
    confidence_distribution: dict[str, int]
    category_summaries: list[dict[str, Any]]
    methodology_version_code: str


class KhordhaDataSourceStatus(BaseModel):
    source_code: str
    source_name: str
    domain: str
    authority: str
    availability_status: Literal[
        "open_dashboard_or_extract", "restricted_institutional", "outdated_baseline"
    ]
    publication_vintage: str
    coverage: str
    limitations: str
    imported_record_count: int
    onboarding_action: str


class KhordhaPilotReadinessResponse(BaseModel):
    pilot_district: str
    pilot_state: str
    district_lgd_code: str
    state_lgd_code: str
    selection_status: str
    known_cd_blocks: list[str]
    approximate_gp_count: int
    approximate_village_count_range: str
    database_counts: dict[str, int]
    readiness_checklist: list[dict[str, Any]]
    data_sources: list[KhordhaDataSourceStatus]
    honest_status_note: str
