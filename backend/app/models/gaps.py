"""Phase 7 SQLAlchemy models for Infrastructure Gap Detection & Intelligence Engine."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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


class GapMethodologyVersion(Base):
    """Versioned, terrain-aware policy norms & severity weights for gap detection."""

    __tablename__ = "gap_methodology_versions"
    __table_args__ = (
        CheckConstraint(
            "terrain_profile IN ('plain','hilly_tribal','coastal','custom')",
            name="ck_gap_meth_terrain",
        ),
        UniqueConstraint("version_code", name="gap_methodology_versions_version_code_key"),
        Index("ix_gap_methodology_versions_code", "version_code", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    terrain_profile: Mapped[str] = mapped_column(String(32), nullable=False, default="plain")
    category_norms_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    severity_weights_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GapAnalysisRun(Base):
    """Reproducible multi-sector or sector-specific gap detection execution run."""

    __tablename__ = "gap_analysis_runs"
    __table_args__ = (
        Index("ix_gap_analysis_runs_org", "organization_id"),
        Index("ix_gap_analysis_runs_region", "region_entity_id"),
        Index("ix_gap_analysis_runs_acc", "accessibility_run_id"),
        Index("ix_gap_analysis_runs_syn", "is_synthetic"),
        Index("ix_gap_analysis_runs_created", "created_at"),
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
    )
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gap_methodology_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    accessibility_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accessibility_analysis_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    facility_category_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    run_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    village_gaps: Mapped[list["VillageInfrastructureGap"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    regional_summaries: Mapped[list["RegionalGapSummary"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class VillageInfrastructureGap(Base):
    """Per-(village, infrastructure_category) gap classification & full explainability."""

    __tablename__ = "village_infrastructure_gaps"
    __table_args__ = (
        CheckConstraint(
            "finding_status IN ("
            "'confirmed_gap','suspected_gap','insufficient_data','not_assessed','no_identified_gap'"
            ")",
            name="ck_village_gap_finding_status",
        ),
        CheckConstraint(
            "gap_type IN ("
            "'missing_facility','non_operational_facility','poor_condition',"
            "'insufficient_capacity','insufficient_coverage','accessibility_deficiency',"
            "'multi_factor_deficit','none'"
            ")",
            name="ck_village_gap_type",
        ),
        CheckConstraint(
            "severity_band IN ('critical','high','moderate','low','none','undetermined')",
            name="ck_village_gap_severity_band",
        ),
        CheckConstraint(
            "severity_score IS NULL OR (severity_score >= 0.0 AND severity_score <= 100.0)",
            name="ck_village_gap_severity_bounds",
        ),
        Index("ix_village_gaps_run", "run_id"),
        Index("ix_village_gaps_org", "organization_id"),
        Index("ix_village_gaps_village", "village_id"),
        Index("ix_village_gaps_category", "category_id"),
        Index("ix_village_gaps_cat_code", "facility_category_code"),
        Index("ix_village_gaps_finding", "finding_status"),
        Index("ix_village_gaps_type", "gap_type"),
        Index("ix_village_gaps_band", "severity_band"),
        Index("ix_village_gaps_syn", "is_synthetic"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gap_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    village_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("infrastructure_categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    facility_category_code: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_facility_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    finding_status: Mapped[str] = mapped_column(String(32), nullable=False)
    gap_type: Mapped[str] = mapped_column(String(40), nullable=False)
    triggered_dimensions_json: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    severity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    severity_band: Mapped[str] = mapped_column(String(24), nullable=False)

    population_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    population_reference_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    demand_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    supply_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    deficit_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    travel_time_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    network_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    e2sfca_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    facility_condition_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="insufficient")
    classification_reason: Mapped[str] = mapped_column(Text, nullable=False)
    missing_or_outdated_inputs_json: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    norm_used_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    explainability_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    run: Mapped["GapAnalysisRun"] = relationship(back_populates="village_gaps")


class RegionalGapSummary(Base):
    """Persisted GP/Block/District gap rollup explicitly reporting incomplete villages."""

    __tablename__ = "regional_gap_summaries"
    __table_args__ = (
        CheckConstraint(
            "admin_level IN ('state','district','sub_district','block','gram_panchayat','village')",
            name="ck_reg_gap_admin_level",
        ),
        Index("ix_reg_gap_summaries_run", "run_id"),
        Index("ix_reg_gap_summaries_org", "organization_id"),
        Index("ix_reg_gap_summaries_reg", "region_entity_id"),
        Index("ix_reg_gap_summaries_lvl", "admin_level"),
        Index("ix_reg_gap_summaries_syn", "is_synthetic"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gap_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    region_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    admin_level: Mapped[str] = mapped_column(String(32), nullable=False)
    total_villages_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    confirmed_gap_evaluations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    suspected_gap_evaluations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    insufficient_data_evaluations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    not_assessed_evaluations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    no_gap_evaluations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    affected_villages_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    villages_with_incomplete_data_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    avg_severity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_severity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    affected_population_confirmed_or_suspected: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    villages_missing_population_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    data_completeness_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    category_breakdown_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    limitations_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    run: Mapped["GapAnalysisRun"] = relationship(back_populates="regional_summaries")
