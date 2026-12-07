"""Pydantic schemas for Phase 4 infrastructure taxonomy, facilities, provenance & ingestion."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

OwnershipType = Literal["government", "private", "community", "ppp", "ngo", "unknown"]
OperationalStatus = Literal[
    "operational",
    "partially_operational",
    "temporarily_non_operational",
    "permanently_closed",
    "under_construction",
    "unknown",
]
PhysicalCondition = Literal["good", "fair", "poor", "critical", "not_assessed"]
VerificationStatus = Literal[
    "verified", "pending_verification", "unverified", "rejected", "outdated"
]
EpistemicClassification = Literal[
    "official_verified",
    "official_unverified_recent",
    "field_surveyed",
    "user_submitted",
    "estimated",
    "unavailable",
]
SourceType = Literal[
    "government_dataset",
    "government_report",
    "official_registry",
    "census_dataset",
    "field_survey",
    "authorized_submission",
    "other_documented",
]
IngestionMethod = Literal["manual_entry", "bulk_csv", "bulk_xlsx", "bulk_geojson", "field_app"]
CoverageBasis = Literal["reported", "estimated", "unavailable"]


# ---------------------------------------------------------------------------
# Taxonomy Schemas
# ---------------------------------------------------------------------------
class CapacityMetricDefinition(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=120)
    unit: str | None = Field(default=None, max_length=48)
    value_type: Literal["integer", "number", "string", "boolean"] = "number"
    min: float | None = Field(default=0)


class FacilityTypeSummary(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    code: str
    name: str
    description: str
    extra_attribute_schema: dict[str, Any] | None = None
    is_system: bool
    is_active: bool


class InfrastructureCategoryItem(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str
    icon_key: str
    display_order: int
    attribute_schema: dict[str, Any] = Field(default_factory=dict)
    capacity_metrics_schema: list[dict[str, Any]] = Field(default_factory=list)
    is_system: bool
    is_active: bool
    facility_types: list[FacilityTypeSummary] = Field(default_factory=list)


class CategoryCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=64, pattern="^[a-z0-9_]+$")
    name: str = Field(..., min_length=2, max_length=140)
    description: str = Field(default="", max_length=500)
    icon_key: str = Field(default="layers", max_length=48)
    display_order: int = Field(default=100, ge=1, le=999)
    attribute_schema: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "additionalProperties": True, "properties": {}}
    )
    capacity_metrics_schema: list[CapacityMetricDefinition] = Field(default_factory=list)


class FacilityTypeCreateRequest(BaseModel):
    category_id: uuid.UUID
    code: str = Field(..., min_length=2, max_length=80, pattern="^[a-z0-9_]+$")
    name: str = Field(..., min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    extra_attribute_schema: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Capacity, Service Coverage, Provenance & History Schemas
# ---------------------------------------------------------------------------
class CapacityMetricInput(BaseModel):
    metric_key: str = Field(..., min_length=1, max_length=64)
    metric_label: str | None = Field(default=None, max_length=120)
    numeric_value: float | None = Field(default=None, ge=0)
    text_value: str | None = Field(default=None, max_length=200)
    unit: str | None = Field(default=None, max_length=48)
    measurement_date: date | None = None


class CapacityMetricItem(BaseModel):
    id: uuid.UUID
    metric_key: str
    metric_label: str
    numeric_value: float | None = None
    text_value: str | None = None
    unit: str | None = None
    measurement_date: date | None = None
    provenance_record_id: uuid.UUID | None = None
    updated_at: datetime


class ServiceCoverageInput(BaseModel):
    households_served: int | None = Field(default=None, ge=0)
    population_served: int | None = Field(default=None, ge=0)
    villages_served_count: int | None = Field(default=None, ge=0)
    served_geographic_entity_ids: list[uuid.UUID] = Field(default_factory=list)
    coverage_description: str | None = Field(default=None, max_length=1000)
    service_area_sq_km: float | None = Field(default=None, ge=0)
    coverage_basis: CoverageBasis = "reported"
    source_name: str | None = Field(default=None, max_length=160)
    measurement_date: date | None = None


class ServiceCoverageItem(BaseModel):
    id: uuid.UUID
    households_served: int | None = None
    population_served: int | None = None
    villages_served_count: int | None = None
    served_geographic_entity_ids: list[str] = Field(default_factory=list)
    coverage_description: str | None = None
    service_area_sq_km: float | None = None
    coverage_basis: CoverageBasis
    source_name: str | None = None
    measurement_date: date | None = None
    created_at: datetime


class ProvenanceCreateRequest(BaseModel):
    source_type: SourceType = "authorized_submission"
    source_name: str = Field(..., min_length=2, max_length=200)
    source_organization: str | None = Field(default=None, max_length=200)
    source_url: str | None = Field(default=None, max_length=512)
    collection_date: date | None = None
    publication_date: date | None = None
    ingestion_method: IngestionMethod = "manual_entry"
    external_identifier: str | None = Field(default=None, max_length=128)
    supporting_document_ref: str | None = Field(default=None, max_length=255)
    epistemic_classification: EpistemicClassification = "user_submitted"
    observed_operational_status: OperationalStatus | None = None
    observed_physical_condition: PhysicalCondition | None = None
    observed_payload: dict[str, Any] = Field(default_factory=dict)


class ProvenanceRecordItem(BaseModel):
    id: uuid.UUID
    facility_id: uuid.UUID
    source_type: SourceType
    source_name: str
    source_organization: str | None = None
    source_url: str | None = None
    collection_date: date | None = None
    publication_date: date | None = None
    last_verification_date: datetime | None = None
    ingestion_method: str
    external_identifier: str | None = None
    supporting_document_ref: str | None = None
    source_checksum: str | None = None
    import_batch_id: uuid.UUID | None = None
    epistemic_classification: EpistemicClassification
    verification_status: VerificationStatus
    is_conflicting: bool
    conflict_notes: str | None = None
    observed_payload: dict[str, Any] = Field(default_factory=dict)
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    created_at: datetime


class FacilityHistoryItem(BaseModel):
    id: uuid.UUID
    change_type: str
    previous_values: dict[str, Any] = Field(default_factory=dict)
    new_values: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None
    provenance_record_id: uuid.UUID | None = None
    changed_by: uuid.UUID | None = None
    changed_at: datetime


# ---------------------------------------------------------------------------
# Facility Schemas
# ---------------------------------------------------------------------------
class FacilityCreateRequest(BaseModel):
    facility_name: str = Field(..., min_length=2, max_length=240)
    geographic_entity_id: uuid.UUID
    category_id: uuid.UUID
    facility_type_id: uuid.UUID
    description: str | None = Field(default=None, max_length=2000)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    address: str | None = Field(default=None, max_length=1000)
    ownership_type: OwnershipType = "unknown"
    managing_authority: str | None = Field(default=None, max_length=160)
    establishment_year: int | None = Field(default=None, ge=1800, le=2100)
    external_identifier: str | None = Field(default=None, max_length=128)
    facility_reference_code: str | None = Field(default=None, max_length=128)

    operational_status: OperationalStatus = "unknown"
    operational_notes: str | None = Field(default=None, max_length=1000)
    physical_condition: PhysicalCondition = "not_assessed"
    condition_notes: str | None = Field(default=None, max_length=1000)

    attributes: dict[str, Any] = Field(default_factory=dict)
    capacity_metrics: list[CapacityMetricInput] = Field(default_factory=list)
    service_coverage: ServiceCoverageInput | None = None
    provenance: ProvenanceCreateRequest | None = None
    is_synthetic: bool = False
    organization_id: uuid.UUID | None = None

    @field_validator("longitude")
    @classmethod
    def check_coord_pair(cls, v: float | None, info) -> float | None:
        lat = info.data.get("latitude")
        if (lat is None) != (v is None):
            raise ValueError("Provide both latitude and longitude or omit both.")
        return v


class FacilityUpdateRequest(BaseModel):
    facility_name: str | None = Field(default=None, min_length=2, max_length=240)
    geographic_entity_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    facility_type_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    address: str | None = Field(default=None, max_length=1000)
    ownership_type: OwnershipType | None = None
    managing_authority: str | None = Field(default=None, max_length=160)
    establishment_year: int | None = Field(default=None, ge=1800, le=2100)
    external_identifier: str | None = Field(default=None, max_length=128)
    facility_reference_code: str | None = Field(default=None, max_length=128)
    attributes: dict[str, Any] | None = None
    reason: str | None = Field(default=None, max_length=500)


class OperationalStatusUpdateRequest(BaseModel):
    operational_status: OperationalStatus
    operational_notes: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=500)
    source_name: str | None = Field(default=None, max_length=200)
    source_type: SourceType = "authorized_submission"


class ConditionUpdateRequest(BaseModel):
    physical_condition: PhysicalCondition
    condition_notes: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=500)
    source_name: str | None = Field(default=None, max_length=200)
    source_type: SourceType = "field_survey"


class CapacityUpdateRequest(BaseModel):
    metrics: list[CapacityMetricInput]
    reason: str | None = Field(default=None, max_length=500)


class VerificationActionRequest(BaseModel):
    verification_status: Literal["verified", "rejected", "outdated", "pending_verification"]
    epistemic_classification: EpistemicClassification | None = None
    provenance_record_id: uuid.UUID | None = None
    apply_observed_status: OperationalStatus | None = None
    apply_observed_condition: PhysicalCondition | None = None
    review_notes: str | None = Field(default=None, max_length=1000)


class DeactivateFacilityRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class FacilityGeoRef(BaseModel):
    id: uuid.UUID
    official_name: str
    admin_level: str
    lgd_code: str | None = None


class FacilitySummaryItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None = None
    facility_name: str
    category_id: uuid.UUID
    category_code: str
    category_name: str
    facility_type_id: uuid.UUID
    facility_type_code: str
    facility_type_name: str
    geographic_entity: FacilityGeoRef
    latitude: float | None = None
    longitude: float | None = None
    ownership_type: OwnershipType
    managing_authority: str | None = None
    external_identifier: str | None = None
    operational_status: OperationalStatus
    physical_condition: PhysicalCondition
    verification_status: VerificationStatus
    epistemic_classification: EpistemicClassification
    data_quality_status: str
    data_quality_issues: list[str] = Field(default_factory=list)
    last_verified_at: datetime | None = None
    is_synthetic: bool
    is_active: bool
    has_conflicting_sources: bool = False
    updated_at: datetime


class FacilityDetailResponse(FacilitySummaryItem):
    description: str | None = None
    address: str | None = None
    establishment_year: int | None = None
    facility_reference_code: str | None = None
    operational_notes: str | None = None
    operational_updated_at: datetime | None = None
    condition_notes: str | None = None
    condition_assessed_at: datetime | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    capacity_metrics: list[CapacityMetricItem] = Field(default_factory=list)
    service_coverages: list[ServiceCoverageItem] = Field(default_factory=list)
    provenance_records: list[ProvenanceRecordItem] = Field(default_factory=list)
    history: list[FacilityHistoryItem] = Field(default_factory=list)
    created_at: datetime


class PaginatedFacilitiesResponse(BaseModel):
    items: list[FacilitySummaryItem]
    total: int
    page: int
    page_size: int
    has_next: bool


class FacilityGeoJsonResponse(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[dict[str, Any]]
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Ingestion & Reporting Schemas
# ---------------------------------------------------------------------------
class InfraIngestionRejectionItem(BaseModel):
    id: uuid.UUID
    row_index: int
    external_identifier: str | None = None
    facility_name: str | None = None
    error_code: str
    error_reason: str
    raw_row: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class InfraIngestionBatchItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None = None
    uploaded_by_user_id: uuid.UUID | None = None
    committed_by_user_id: uuid.UUID | None = None
    filename: str
    file_format: str
    file_checksum_sha256: str
    source_type: SourceType
    source_name: str
    source_organization: str | None = None
    epistemic_classification: EpistemicClassification
    is_synthetic: bool
    status: str
    column_mapping: dict[str, str] = Field(default_factory=dict)
    total_records: int
    valid_records: int
    invalid_records: int
    duplicate_records: int
    conflict_records: int
    imported_records: int
    updated_records: int
    rejected_records: int
    skipped_protected_records: int
    created_at: datetime
    committed_at: datetime | None = None


class InfraIngestionBatchDetailResponse(BaseModel):
    batch: InfraIngestionBatchItem
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)
    rejections: list[InfraIngestionRejectionItem] = Field(default_factory=list)
    detected_columns: list[str] = Field(default_factory=list)


class PaginatedInfraBatchesResponse(BaseModel):
    items: list[InfraIngestionBatchItem]
    total: int
    page: int
    page_size: int
    has_next: bool


class InfraInventorySummaryResponse(BaseModel):
    pilot_district_status: str = "NOT_DECIDED"
    total_facilities: int
    official_facilities: int
    synthetic_facilities: int
    pending_verification_count: int
    conflicting_source_count: int
    by_category: list[dict[str, Any]]
    by_facility_type: list[dict[str, Any]]
    by_operational_status: dict[str, int]
    by_physical_condition: dict[str, int]
    by_verification_status: dict[str, int]
    recently_updated: list[FacilitySummaryItem]
    recent_batches: list[InfraIngestionBatchItem]
