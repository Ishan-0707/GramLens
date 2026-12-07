"""Phase 4 SQLAlchemy + GeoAlchemy2 ORM models for infrastructure taxonomy & facilities."""

import uuid
from datetime import date, datetime
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class InfrastructureCategory(Base):
    """Configurable top-level infrastructure domain with attribute & capacity validation schemas."""

    __tablename__ = "infrastructure_categories"
    __table_args__ = (
        UniqueConstraint("code", name="uq_infrastructure_categories_code"),
        Index("ix_infrastructure_categories_code", "code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    icon_key: Mapped[str] = mapped_column(String(48), nullable=False, default="layers")
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    attribute_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    capacity_metrics_schema: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    facility_types: Mapped[list["InfrastructureFacilityType"]] = relationship(
        back_populates="category", cascade="all, delete-orphan"
    )
    facilities: Mapped[list["Facility"]] = relationship(back_populates="category")


class InfrastructureFacilityType(Base):
    """Configurable sub-type inside an infrastructure domain (extensible without schema changes)."""

    __tablename__ = "infrastructure_facility_types"
    __table_args__ = (UniqueConstraint("category_id", "code", name="uq_infra_type_category_code"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("infrastructure_categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    extra_attribute_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    category: Mapped["InfrastructureCategory"] = relationship(back_populates="facility_types")
    facilities: Mapped[list["Facility"]] = relationship(back_populates="facility_type")


class InfraIngestionBatch(Base):
    """Upload, validation preview, error reporting, and commit tracking for facility datasets."""

    __tablename__ = "infra_ingestion_batches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    committed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(24), nullable=False)
    file_checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)

    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_organization: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    collection_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    epistemic_classification: Mapped[str] = mapped_column(
        String(40), nullable=False, default="user_submitted"
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="validated")

    column_mapping: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
    total_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conflict_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_protected_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    preview_rows_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    staged_records_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    rejections: Mapped[list["InfraIngestionRejection"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class InfraIngestionRejection(Base):
    """Preserved row-level rejection / error entry during infrastructure dataset validation."""

    __tablename__ = "infra_ingestion_rejections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("infra_ingestion_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    external_identifier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    facility_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False)
    error_reason: Mapped[str] = mapped_column(Text, nullable=False)
    raw_row_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    batch: Mapped["InfraIngestionBatch"] = relationship(back_populates="rejections")


class Facility(Base):
    """Core public-service/infrastructure facility integrated with geographic_entities."""

    __tablename__ = "facilities"
    __table_args__ = (
        CheckConstraint(
            "ownership_type IN ('government','private','community','ppp','ngo','unknown')",
            name="ck_facilities_ownership_type",
        ),
        CheckConstraint(
            "operational_status IN ("
            "'operational','partially_operational','temporarily_non_operational',"
            "'permanently_closed','under_construction','unknown'"
            ")",
            name="ck_facilities_operational_status",
        ),
        CheckConstraint(
            "physical_condition IN ('good','fair','poor','critical','not_assessed')",
            name="ck_facilities_physical_condition",
        ),
        CheckConstraint(
            "verification_status IN ("
            "'verified','pending_verification','unverified','rejected','outdated'"
            ")",
            name="ck_facilities_verification_status",
        ),
        CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_unverified_recent','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_facilities_epistemic_classification",
        ),
        CheckConstraint(
            "establishment_year IS NULL OR "
            "(establishment_year >= 1800 AND establishment_year <= 2100)",
            name="ck_facilities_establishment_year",
        ),
        Index("ix_facilities_location_gist", "location_geom", postgresql_using="gist"),
        Index(
            "uq_facilities_scope_ext_id",
            text(
                "COALESCE(organization_id, '00000000-0000-0000-0000-000000000000'::uuid)"
            ),
            "is_synthetic",
            "external_identifier",
            unique=True,
            postgresql_where=text("external_identifier IS NOT NULL AND is_active = true"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    geographic_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("infrastructure_categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    facility_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("infrastructure_facility_types.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    facility_name: Mapped[str] = mapped_column(String(240), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_geom: Mapped[Any | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=True,
    )
    address: Mapped[str | None] = mapped_column(Text, nullable=True)

    ownership_type: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    managing_authority: Mapped[str | None] = mapped_column(String(160), nullable=True)
    establishment_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    external_identifier: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    facility_reference_code: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Operational status & physical condition stored independently (never inferred from existence)
    operational_status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="unknown", index=True
    )
    operational_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    operational_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    physical_condition: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_assessed", index=True
    )
    condition_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    condition_assessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    attributes_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified", index=True
    )
    epistemic_classification: Mapped[str] = mapped_column(
        String(40), nullable=False, default="user_submitted", index=True
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    data_quality_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="partial", index=True
    )
    data_quality_issues: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    deactivation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    category: Mapped["InfrastructureCategory"] = relationship(back_populates="facilities")
    facility_type: Mapped["InfrastructureFacilityType"] = relationship(back_populates="facilities")
    geographic_entity = relationship("GeographicEntity")
    capacity_metrics: Mapped[list["FacilityCapacityMetric"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    service_coverages: Mapped[list["FacilityServiceCoverage"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    provenance_records: Mapped[list["FacilityProvenanceRecord"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )
    history_entries: Mapped[list["FacilityHistory"]] = relationship(
        back_populates="facility", cascade="all, delete-orphan"
    )


class FacilityProvenanceRecord(Base):
    """Multi-source observation & provenance record tracking conflicts & verification state."""

    __tablename__ = "facility_provenance_records"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ("
            "'government_dataset','government_report','official_registry',"
            "'census_dataset','field_survey','authorized_submission','other_documented'"
            ")",
            name="ck_facility_provenance_source_type",
        ),
        CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_unverified_recent','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_facility_provenance_epistemic",
        ),
        CheckConstraint(
            "verification_status IN ("
            "'verified','pending_verification','unverified','rejected','outdated'"
            ")",
            name="ck_facility_provenance_verification",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    facility_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_organization: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    collection_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_verification_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ingestion_method: Mapped[str] = mapped_column(
        String(32), nullable=False, default="manual_entry"
    )
    external_identifier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    supporting_document_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("infra_ingestion_batches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    epistemic_classification: Mapped[str] = mapped_column(
        String(40), nullable=False, default="user_submitted"
    )
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_verification", index=True
    )
    is_conflicting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    conflict_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    facility: Mapped["Facility"] = relationship(back_populates="provenance_records")


class FacilityCapacityMetric(Base):
    """Structured category-appropriate capacity attribute with explicit unit (null != 0)."""

    __tablename__ = "facility_capacity_metrics"
    __table_args__ = (
        UniqueConstraint("facility_id", "metric_key", name="uq_facility_capacity_metric_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    facility_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    metric_label: Mapped[str] = mapped_column(String(120), nullable=False)
    numeric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    text_value: Mapped[str | None] = mapped_column(String(200), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(48), nullable=True)
    measurement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    provenance_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facility_provenance_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    facility: Mapped["Facility"] = relationship(back_populates="capacity_metrics")


class FacilityServiceCoverage(Base):
    """Reported or estimated facility service reach without Phase 5+ adequacy/gap scoring."""

    __tablename__ = "facility_service_coverages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    facility_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    households_served: Mapped[int | None] = mapped_column(Integer, nullable=True)
    population_served: Mapped[int | None] = mapped_column(Integer, nullable=True)
    villages_served_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    served_geographic_entity_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    coverage_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    coverage_basis: Mapped[str] = mapped_column(String(24), nullable=False, default="reported")
    source_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    measurement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    provenance_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facility_provenance_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    facility: Mapped["Facility"] = relationship(back_populates="service_coverages")


class FacilityHistory(Base):
    """Historical change log tracking status, condition, capacity, location, and verification."""

    __tablename__ = "facility_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    facility_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    change_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    previous_values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    new_values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facility_provenance_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    facility: Mapped["Facility"] = relationship(back_populates="history_entries")
