"""Pydantic request and response schemas for Phase 3 geographic intelligence and ingestion."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AdminLevel = Literal[
    "country",
    "state",
    "district",
    "sub_district",
    "block",
    "gram_panchayat",
    "village",
]
EpistemicTier = Literal[
    "verified",
    "official_outdated",
    "estimated",
    "user_submitted",
    "synthetic_fixture",
    "unavailable",
]
VerificationStatus = Literal["verified", "unverified", "conflicted"]
GeometryStatus = Literal["valid", "repaired", "missing", "invalid"]
LgdStatus = Literal["available", "verified", "unavailable", "unverified"]


class DataSourceSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    source_type: str
    authority_name: str | None = None
    source_url: str | None = None
    license: str | None = None
    default_epistemic_tier: EpistemicTier
    description: str
    is_official: bool


class DataSourceListItem(DataSourceSummary):
    entity_count: int = 0


class GeoAncestorItem(BaseModel):
    id: uuid.UUID
    admin_level: AdminLevel
    official_name: str
    lgd_code: str | None = None


class GeoEntitySummary(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None = None
    admin_level: AdminLevel
    local_level_label: str | None = None
    official_name: str
    normalized_name: str
    lgd_code: str | None = None
    lgd_status: LgdStatus
    census_code: str | None = None
    external_source_code: str | None = None
    parent_id: uuid.UUID | None = None
    parent_name: str | None = None
    state_id: uuid.UUID | None = None
    district_id: uuid.UUID | None = None
    hierarchy_depth: int
    hierarchy_path: str
    aliases: list[str] = Field(default_factory=list)
    centroid: list[float] | None = None
    bbox: list[float] | None = None
    area_sq_km: float | None = None
    area_source: str
    geometry_status: GeometryStatus
    epistemic_tier: EpistemicTier
    verification_status: VerificationStatus
    confidence_score: float
    effective_date: date | None = None
    is_synthetic: bool
    data_source_code: str | None = None
    data_source_name: str | None = None


class GeoEntityDetailResponse(GeoEntitySummary):
    ancestors: list[GeoAncestorItem] = Field(default_factory=list)
    children_count: int = 0
    geometry_repair_note: str | None = None
    source_crs: str | None = None
    source_record_ref: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class PaginatedGeoEntitiesResponse(BaseModel):
    items: list[GeoEntitySummary]
    total: int
    page: int
    page_size: int
    has_next: bool


class GeoStatusResponse(BaseModel):
    pilot_district_status: str = "NOT_DECIDED"
    pilot_policy_note: str
    official_dataset_ready: bool
    total_entities: int
    official_entities: int
    synthetic_entities: int
    counts_by_level: dict[str, int]
    last_ingestion_at: datetime | None = None
    supported_formats: list[str]
    storage_crs: str = "EPSG:4326"
    area_calculation_crs: str = "EPSG:7755"


class GeoJsonFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str
    geometry: dict[str, Any] | None
    properties: dict[str, Any]


class GeoJsonFeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[GeoJsonFeature]
    metadata: dict[str, Any] = Field(default_factory=dict)


class GeoBoundaryResponse(BaseModel):
    entity: GeoEntitySummary
    feature: GeoJsonFeature | None = None
    simplified: bool = True


class GeoPointLookupResponse(BaseModel):
    lng: float
    lat: float
    matches: list[GeoEntitySummary]


class GeoIngestionRejectionItem(BaseModel):
    id: uuid.UUID
    row_index: int
    source_identifier: str | None = None
    official_name: str | None = None
    admin_level: str | None = None
    rejection_code: str
    rejection_reason: str
    raw_properties: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class GeoIngestionBatchItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID | None = None
    uploaded_by_user_id: uuid.UUID | None = None
    data_source_code: str
    data_source_name: str
    filename: str
    file_format: str
    file_checksum_sha256: str
    source_crs: str | None = None
    source_publication_date: date | None = None
    mode: Literal["validate_only", "commit"]
    status: str
    epistemic_tier: EpistemicTier
    is_synthetic: bool
    total_records: int
    valid_records: int
    invalid_records: int
    duplicate_records: int
    missing_identifiers: int
    missing_parents: int
    invalid_geometries: int
    repaired_geometries: int
    imported_records: int
    updated_records: int
    rejected_records: int
    skipped_lower_quality: int
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    completed_at: datetime | None = None


class GeoIngestionBatchDetailResponse(BaseModel):
    batch: GeoIngestionBatchItem
    rejections: list[GeoIngestionRejectionItem]


class PaginatedGeoBatchesResponse(BaseModel):
    items: list[GeoIngestionBatchItem]
    total: int
    page: int
    page_size: int
    has_next: bool
