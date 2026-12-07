"""Phase 6 ORM models for road networks, topology, routing, accessibility & dev local OIDC."""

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
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class DevLocalIdentity(Base):
    """Strictly local-development-only credential record for opt-in dev OIDC issuer."""

    __tablename__ = "dev_local_identities"
    __table_args__ = (
        UniqueConstraint("email", name="dev_local_identities_email_key"),
        Index("ix_dev_local_identities_email", "email"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    supabase_sub: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    password_salt: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    totp_factor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    totp_friendly_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class RoadNetworkDataset(Base):
    """Versioned road-network dataset supporting multi-tenant and pilot-isolation."""

    __tablename__ = "road_network_datasets"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ("
            "'pmgsy_geosadak','osm','state_pwd','merged','synthetic_test_fixture'"
            ")",
            name="ck_road_dataset_source_type",
        ),
        CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_outdated','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_road_dataset_epistemic",
        ),
        CheckConstraint(
            "topology_status IN ('pending','validated','issues_detected','failed')",
            name="ck_road_dataset_topology",
        ),
        Index("ix_road_network_datasets_org", "organization_id"),
        Index("ix_road_network_datasets_code", "dataset_code"),
        Index("ix_road_network_datasets_synth", "is_synthetic"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    region_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    dataset_code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version_label: Mapped[str] = mapped_column(String(64), nullable=False, default="v1")
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(48), nullable=False, default="osm")
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    license_info: Mapped[str] = mapped_column(
        String(200), nullable=False, default="Attribution required"
    )
    source_crs: Mapped[str] = mapped_column(String(64), nullable=False, default="EPSG:4326")
    snap_tolerance_meters: Mapped[float] = mapped_column(Float, nullable=False, default=25.0)
    epistemic_classification: Mapped[str] = mapped_column(
        String(40), nullable=False, default="field_surveyed"
    )
    topology_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    junctions: Mapped[list["RoadJunction"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )
    segments: Mapped[list["RoadSegment"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )
    topology_reports: Mapped[list["NetworkTopologyReport"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )


class RoadJunction(Base):
    """Routable road graph node (intersection or endpoint)."""

    __tablename__ = "road_junctions"
    __table_args__ = (
        Index("ix_road_junctions_geom", "geom", postgresql_using="gist"),
        Index("ix_road_junctions_dataset", "dataset_id"),
        Index("ix_road_junctions_comp", "component_id"),
        UniqueConstraint("dataset_id", "junction_key", name="uq_road_junction_dataset_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("road_network_datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    junction_key: Mapped[str] = mapped_column(String(64), nullable=False)
    geom: Mapped[Any] = mapped_column(Geometry("POINT", srid=4326), nullable=False)
    component_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    degree: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_isolated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    snap_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    dataset: Mapped["RoadNetworkDataset"] = relationship(back_populates="junctions")


class RoadSegment(Base):
    """Routable directed/bidirectional road edge preserving provenance and restrictions."""

    __tablename__ = "road_segments"
    __table_args__ = (
        CheckConstraint(
            "road_class IN ('nh','sh','mdr','odr','vr','track','footpath','unknown')",
            name="ck_road_seg_class",
        ),
        CheckConstraint(
            "surface_type IN ('paved','gravel','unpaved','earthen','unknown')",
            name="ck_road_seg_surface",
        ),
        CheckConstraint(
            "physical_condition IN ('good','fair','poor','critical','not_assessed')",
            name="ck_road_seg_condition",
        ),
        CheckConstraint(
            "one_way IN ('bidirectional','forward','reverse')",
            name="ck_road_seg_one_way",
        ),
        Index("ix_road_segments_geom", "geom", postgresql_using="gist"),
        Index("ix_road_segments_dataset", "dataset_id"),
        Index("ix_road_segments_src", "source_junction_id"),
        Index("ix_road_segments_tgt", "target_junction_id"),
        Index("ix_road_segments_comp", "component_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("road_network_datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    external_segment_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    road_class: Mapped[str] = mapped_column(String(24), nullable=False, default="vr")
    surface_type: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    physical_condition: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_assessed"
    )
    width_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    length_m: Mapped[float] = mapped_column(Float, nullable=False)
    one_way: Mapped[str] = mapped_column(String(16), nullable=False, default="bidirectional")
    has_bridge_or_culvert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    seasonal_restricted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    monsoon_passable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allowed_modes_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    restrictions_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    source_junction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("road_junctions.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_junction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("road_junctions.id", ondelete="CASCADE"),
        nullable=False,
    )
    component_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_license: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    epistemic_classification: Mapped[str] = mapped_column(
        String(40), nullable=False, default="field_surveyed"
    )
    is_valid_topology: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    validation_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    geom: Mapped[Any] = mapped_column(Geometry("LINESTRING", srid=4326), nullable=False)
    raw_properties_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    dataset: Mapped["RoadNetworkDataset"] = relationship(back_populates="segments")


class NetworkTopologyReport(Base):
    """Persisted validation and graph-connectivity report for an ingested road dataset."""

    __tablename__ = "network_topology_reports"
    __table_args__ = (Index("ix_network_topology_reports_dataset", "dataset_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("road_network_datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    total_segments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_segments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_segments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_segments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    snapped_endpoints: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    junction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    connected_components_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    largest_component_segments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    isolated_segments_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    connectivity_ratio_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    rejections_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    notes_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    generated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    dataset: Mapped["RoadNetworkDataset"] = relationship(back_populates="topology_reports")


class AccessibilityMethodologyVersion(Base):
    """Immutable versioned travel-speed assumptions, thresholds, and E2SFCA configuration."""

    __tablename__ = "accessibility_methodology_versions"
    __table_args__ = (
        UniqueConstraint(
            "version_code",
            name="accessibility_methodology_versions_version_code_key",
        ),
        Index("ix_acc_methodology_version_code", "version_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_code: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    travel_modes_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    category_thresholds_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    e2sfca_config_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AccessibilityAnalysisRun(Base):
    """Reproducible regional/village accessibility & service-area analysis execution record."""

    __tablename__ = "accessibility_analysis_runs"
    __table_args__ = (
        CheckConstraint(
            "travel_mode IN ('walking','cycling','motorized')",
            name="ck_acc_run_mode",
        ),
        CheckConstraint("season_mode IN ('dry','monsoon')", name="ck_acc_run_season"),
        Index("ix_acc_runs_org", "organization_id"),
        Index("ix_acc_runs_created", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    region_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("road_network_datasets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accessibility_methodology_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    travel_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="motorized")
    season_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="dry")
    facility_category_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    threshold_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    run_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class VillageAccessibilityResult(Base):
    """Per-(village, facility_category) accessibility record with full 16-point traceability."""

    __tablename__ = "village_accessibility_results"
    __table_args__ = (
        CheckConstraint(
            "state IN ("
            "'calculated','insufficient_data','outdated_input',"
            "'unverified_network','disconnected','not_applicable'"
            ")",
            name="ck_village_acc_state",
        ),
        Index("ix_village_acc_route_geom", "route_geom", postgresql_using="gist"),
        Index("ix_village_acc_run", "run_id"),
        Index("ix_village_acc_village", "village_id"),
        Index("ix_village_acc_cat", "facility_category_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accessibility_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    village_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    facility_category_code: Mapped[str] = mapped_column(String(64), nullable=False)
    nearest_facility_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    straight_line_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    network_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_travel_time_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    assumed_speed_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    origin_snap_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    dest_snap_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    route_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    route_geom: Mapped[Any | None] = mapped_column(Geometry("LINESTRING", srid=4326), nullable=True)
    e2sfca_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    e2sfca_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="insufficient_data"
    )
    population_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    population_reference_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    facility_capacity_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="insufficient")
    limitations_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    explainability_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FacilityServiceArea(Base):
    """Persisted travel-time catchment polygon & population coverage around a facility."""

    __tablename__ = "facility_service_areas"
    __table_args__ = (
        CheckConstraint(
            "state IN ("
            "'calculated','insufficient_data','outdated_input',"
            "'unverified_network','disconnected','not_applicable'"
            ")",
            name="ck_service_area_state",
        ),
        Index("ix_service_area_geom", "service_area_geom", postgresql_using="gist"),
        Index("ix_service_area_run", "run_id"),
        Index("ix_service_area_fac", "facility_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accessibility_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    facility_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    facility_category_code: Mapped[str] = mapped_column(String(64), nullable=False)
    travel_mode: Mapped[str] = mapped_column(String(24), nullable=False)
    season_mode: Mapped[str] = mapped_column(String(24), nullable=False)
    threshold_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    covered_villages_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uncovered_villages_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    disconnected_villages_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    covered_population: Mapped[int | None] = mapped_column(Integer, nullable=True)
    area_sq_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    covered_village_ids_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    service_area_geom: Mapped[Any | None] = mapped_column(
        Geometry("MULTIPOLYGON", srid=4326), nullable=True
    )
    limitations_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    explainability_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
