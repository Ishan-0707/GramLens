"""Phase 3 SQLAlchemy + GeoAlchemy2 ORM models for administrative geography and ingestion."""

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


class DataSource(Base):
    """Registered geographic or administrative dataset source for provenance tracking."""

    __tablename__ = "data_sources"
    __table_args__ = (
        UniqueConstraint("code", name="uq_data_sources_code"),
        Index("ix_data_sources_code", "code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    authority_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    license: Mapped[str | None] = mapped_column(String(120), nullable=True)
    default_epistemic_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_official: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    batches: Mapped[list["GeoIngestionBatch"]] = relationship(back_populates="data_source")
    entities: Mapped[list["GeographicEntity"]] = relationship(back_populates="data_source")


class GeoIngestionBatch(Base):
    """Audit and data-quality summary for an imported geographic boundary/directory batch."""

    __tablename__ = "geo_ingestion_batches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    data_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(32), nullable=False)
    file_checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_crs: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    mode: Mapped[str] = mapped_column(String(24), nullable=False, default="validate_only")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="validated")
    epistemic_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    total_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_identifiers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_parents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_geometries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    repaired_geometries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_lower_quality: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    data_source: Mapped["DataSource"] = relationship(back_populates="batches")
    rejections: Mapped[list["GeoIngestionRejection"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class GeoIngestionRejection(Base):
    """Per-record validation error or quarantine entry preserved during dataset ingestion."""

    __tablename__ = "geo_ingestion_rejections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geo_ingestion_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_identifier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    official_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    admin_level: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rejection_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rejection_reason: Mapped[str] = mapped_column(Text, nullable=False)
    raw_properties: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    batch: Mapped["GeoIngestionBatch"] = relationship(back_populates="rejections")


class GeographicEntity(Base):
    """Flexible Pan-India administrative geography unit anchored to optional LGD identifiers."""

    __tablename__ = "geographic_entities"
    __table_args__ = (
        CheckConstraint(
            "admin_level IN ("
            "'country','state','district','sub_district','block','gram_panchayat','village'"
            ")",
            name="ck_geographic_entities_admin_level",
        ),
        CheckConstraint(
            "geometry_status IN ('valid','repaired','missing','invalid')",
            name="ck_geographic_entities_geometry_status",
        ),
        CheckConstraint(
            "verification_status IN ('verified','unverified','conflicted')",
            name="ck_geographic_entities_verification_status",
        ),
        CheckConstraint(
            "epistemic_tier IN ("
            "'verified','official_outdated','estimated',"
            "'user_submitted','synthetic_fixture','unavailable'"
            ")",
            name="ck_geographic_entities_epistemic_tier",
        ),
        CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_geographic_entities_confidence_range",
        ),
        Index("ix_geo_entities_boundary_gist", "boundary_geom", postgresql_using="gist"),
        Index(
            "ix_geo_entities_boundary_simplified_gist",
            "boundary_simplified_geom",
            postgresql_using="gist",
        ),
        Index("ix_geo_entities_centroid_gist", "centroid_geom", postgresql_using="gist"),
        Index(
            "uq_geo_entities_scope_level_lgd",
            text(
                "COALESCE(organization_id, '00000000-0000-0000-0000-000000000000'::uuid)"
            ),
            "is_synthetic",
            "admin_level",
            "lgd_code",
            unique=True,
            postgresql_where=text("lgd_code IS NOT NULL AND is_active = true"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    admin_level: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    local_level_label: Mapped[str | None] = mapped_column(String(64), nullable=True)

    official_name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    lgd_code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    lgd_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unavailable")
    census_code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    external_source_code: Mapped[str | None] = mapped_column(String(128), nullable=True)

    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    state_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    district_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    hierarchy_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hierarchy_path: Mapped[str] = mapped_column(String(512), nullable=False, default="", index=True)
    aliases_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    source_crs: Mapped[str | None] = mapped_column(String(64), nullable=True)
    boundary_geom: Mapped[Any | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
        nullable=True,
    )
    boundary_simplified_geom: Mapped[Any | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
        nullable=True,
    )
    source_raw_geom: Mapped[Any | None] = mapped_column(
        Geometry(geometry_type="GEOMETRY", srid=4326, spatial_index=False),
        nullable=True,
    )
    centroid_geom: Mapped[Any | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=True,
    )
    area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    area_source: Mapped[str] = mapped_column(String(32), nullable=False, default="unavailable")
    geometry_status: Mapped[str] = mapped_column(String(24), nullable=False, default="missing")
    geometry_repair_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    data_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    ingestion_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geo_ingestion_batches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_record_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    epistemic_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="unavailable")
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unverified", index=True
    )
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    properties_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    data_source: Mapped["DataSource"] = relationship(back_populates="entities")
    parent: Mapped["GeographicEntity | None"] = relationship(
        remote_side="GeographicEntity.id",
        foreign_keys=[parent_id],
    )
    aliases: Mapped[list["GeographicAlias"]] = relationship(
        back_populates="entity", cascade="all, delete-orphan"
    )


class GeographicAlias(Base):
    """Normalized spelling variations and historical/local aliases for geographic entities."""

    __tablename__ = "geographic_aliases"
    __table_args__ = (
        UniqueConstraint("entity_id", "normalized_alias", name="uq_geo_aliases_entity_norm"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    alias_name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    alias_type: Mapped[str] = mapped_column(String(32), nullable=False, default="spelling_variant")
    source_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    entity: Mapped["GeographicEntity"] = relationship(back_populates="aliases")
