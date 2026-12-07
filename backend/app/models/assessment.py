"""Phase 5 SQLAlchemy ORM models for infrastructure assessments, demographics, and profiles."""

import uuid
from datetime import date, datetime
from typing import Any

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


class AssessmentMethodologyVersion(Base):
    """Versioned assessment framework rules preserving historical reproducibility."""

    __tablename__ = "assessment_methodology_versions"
    __table_args__ = (
        UniqueConstraint("version_code", name="uq_assessment_methodology_version_code"),
        Index("ix_assessment_methodology_versions_code", "version_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_code: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    scoring_policy_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    templates: Mapped[list["AssessmentTemplate"]] = relationship(
        back_populates="methodology_version", cascade="all, delete-orphan"
    )


class AssessmentTemplate(Base):
    """Category-specific structured assessment template tied to a methodology version."""

    __tablename__ = "assessment_templates"
    __table_args__ = (
        UniqueConstraint("methodology_version_id", "code", name="uq_assessment_tpl_version_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_methodology_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("infrastructure_categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    category_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    checklist_schema_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    methodology_version: Mapped["AssessmentMethodologyVersion"] = relationship(
        back_populates="templates"
    )
    criteria: Mapped[list["AssessmentCriterion"]] = relationship(
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="AssessmentCriterion.display_order",
    )


class AssessmentCriterion(Base):
    """Configurable individual criterion inside an assessment template."""

    __tablename__ = "assessment_criteria"
    __table_args__ = (
        UniqueConstraint("template_id", "criterion_code", name="uq_assessment_criterion_code"),
        CheckConstraint(
            "threshold_authority_type IN ('official_standard','gramlens_assessment_rule')",
            name="ck_criterion_threshold_authority",
        ),
        CheckConstraint(
            "data_type IN ('boolean','integer','number','categorical','rating_1_5','text')",
            name="ck_criterion_data_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_templates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    criterion_code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    applicable_facility_type_codes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    measurement_definition: Mapped[str] = mapped_column(Text, nullable=False, default="")
    data_type: Mapped[str] = mapped_column(String(24), nullable=False, default="categorical")
    unit: Mapped[str | None] = mapped_column(String(48), nullable=True)
    assessment_method: Mapped[str] = mapped_column(String(64), nullable=False, default="inspection")
    acceptable_values_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    threshold_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    threshold_authority_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="gramlens_assessment_rule"
    )
    threshold_source: Mapped[str | None] = mapped_column(String(240), nullable=True)
    threshold_publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    threshold_applicability: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_evidence: Mapped[str] = mapped_column(Text, nullable=False, default="")
    freshness_max_days: Mapped[int] = mapped_column(Integer, nullable=False, default=365)
    confidence_requirement: Mapped[str] = mapped_column(
        String(24), nullable=False, default="medium"
    )
    weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)

    template: Mapped["AssessmentTemplate"] = relationship(back_populates="criteria")


class PopulationObservation(Base):
    """Structured geographic demographic & demand record with explicit vintage and provenance."""

    __tablename__ = "population_observations"
    __table_args__ = (
        CheckConstraint(
            "reference_year >= 1950 AND reference_year <= 2100",
            name="ck_pop_obs_ref_year",
        ),
        CheckConstraint(
            "total_population IS NULL OR total_population >= 0",
            name="ck_pop_obs_total_nonneg",
        ),
        CheckConstraint(
            "household_count IS NULL OR household_count >= 0",
            name="ck_pop_obs_hh_nonneg",
        ),
        CheckConstraint(
            "verification_status IN ("
            "'verified','pending_verification','unverified','rejected','outdated'"
            ")",
            name="ck_pop_obs_verification_status",
        ),
        CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_outdated','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_pop_obs_epistemic",
        ),
        Index("ix_population_observations_geo", "geographic_entity_id"),
        Index("ix_population_observations_year", "reference_year"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    geographic_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reference_year: Mapped[int] = mapped_column(Integer, nullable=False)
    observation_period: Mapped[str] = mapped_column(String(64), nullable=False, default="annual")
    measurement_definition: Mapped[str] = mapped_column(Text, nullable=False)

    total_population: Mapped[int | None] = mapped_column(Integer, nullable=True)
    household_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    school_age_population: Mapped[int | None] = mapped_column(Integer, nullable=True)
    healthcare_target_population: Mapped[int | None] = mapped_column(Integer, nullable=True)
    drinking_water_households: Mapped[int | None] = mapped_column(Integer, nullable=True)
    agricultural_households: Mapped[int | None] = mapped_column(Integer, nullable=True)
    age_distribution_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    demand_indicators_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(48), nullable=False, default="authorized_submission"
    )
    collection_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified"
    )
    epistemic_classification: Mapped[str] = mapped_column(
        String(40), nullable=False, default="user_submitted"
    )
    confidence_level: Mapped[str] = mapped_column(String(24), nullable=False, default="low")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FacilityAssessment(Base):
    """Structured multi-dimensional Phase 5 facility condition & readiness assessment."""

    __tablename__ = "facility_assessments"
    __table_args__ = (
        CheckConstraint(
            "workflow_status IN ('draft','submitted','approved','rejected','superseded')",
            name="ck_facility_assess_workflow",
        ),
        CheckConstraint(
            "verification_status IN ('verified','pending_verification','unverified','rejected')",
            name="ck_facility_assess_verif",
        ),
        CheckConstraint(
            "structural_condition IN ('excellent','good','fair','poor','critical','not_assessed')",
            name="ck_facility_assess_struct",
        ),
        CheckConstraint(
            "functional_condition IN ("
            "'fully_functional','partially_functional','non_functional','not_assessed'"
            ")",
            name="ck_facility_assess_func",
        ),
        CheckConstraint(
            "operational_readiness IN ('ready','partially_ready','not_ready','not_assessed')",
            name="ck_facility_assess_ready",
        ),
        Index("ix_facility_assessments_facility", "facility_id"),
        Index("ix_facility_assessments_geo", "geographic_entity_id"),
        Index("ix_facility_assessments_workflow", "workflow_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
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
    geographic_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_templates.id", ondelete="RESTRICT"),
        nullable=False,
    )
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_methodology_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    assessor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assessment_date: Mapped[date] = mapped_column(Date, nullable=False)
    workflow_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="draft"
    )
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unverified"
    )

    structural_condition: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_assessed"
    )
    functional_condition: Mapped[str] = mapped_column(
        String(32), nullable=False, default="not_assessed"
    )
    operational_readiness: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_assessed"
    )
    maintenance_requirement: Mapped[str] = mapped_column(
        String(32), nullable=False, default="not_assessed"
    )

    deficiencies_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    critical_defects_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    observations_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    evidence_refs_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    field_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    condition_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    readiness_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_breakdown_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    score_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="insufficient_data"
    )
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="insufficient")
    confidence_breakdown_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AssessmentRun(Base):
    """Audit record of a village or regional assessment & profile generation run."""

    __tablename__ = "assessment_runs"
    __table_args__ = (Index("ix_assessment_runs_geo", "geographic_entity_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_methodology_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    scope_level: Mapped[str] = mapped_column(String(32), nullable=False, default="village")
    geographic_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AssessmentMetricCalculation(Base):
    """Traceable capacity-vs-demand & coverage metric record preserving inputs and limitations."""

    __tablename__ = "assessment_metric_calculations"
    __table_args__ = (
        CheckConstraint(
            "state IN ("
            "'calculated','insufficient_data','outdated_input',"
            "'pending_verification','not_applicable'"
            ")",
            name="ck_assess_metric_state",
        ),
        Index("ix_assessment_metric_calc_geo", "geographic_entity_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    assessment_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_runs.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    geographic_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    facility_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True
    )
    category_code: Mapped[str] = mapped_column(String(64), nullable=False)
    metric_code: Mapped[str] = mapped_column(String(80), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(160), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    numeric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    formula: Mapped[str] = mapped_column(Text, nullable=False)
    inputs_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    input_sources_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    reference_dates_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    methodology_version_code: Mapped[str] = mapped_column(String(48), nullable=False)
    confidence_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="insufficient")
    limitations_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class VillageProfileSnapshot(Base):
    """Persistent versioned 7-section Village Infrastructure & Development Profile snapshot."""

    __tablename__ = "village_profile_snapshots"
    __table_args__ = (
        Index("ix_village_profile_snapshots_geo", "geographic_entity_id"),
        Index("ix_village_profile_snapshots_generated", "generated_at"),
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
    )
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_methodology_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assessment_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assessment_runs.id", ondelete="SET NULL"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    profile_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unassessed"
    )

    geographic_identity_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    infrastructure_inventory_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    service_capacity_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    infrastructure_assessment_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    population_profile_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    data_reliability_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="insufficient")
    data_completeness_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    assessed_categories_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_facilities_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verified_facilities_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    generated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RegionalProfileSnapshot(Base):
    """Aggregated GP, Block, or District profile rollup from child villages."""

    __tablename__ = "regional_profile_snapshots"
    __table_args__ = (Index("ix_regional_profile_snapshots_geo", "geographic_entity_id"),)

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
    )
    admin_level: Mapped[str] = mapped_column(String(32), nullable=False)
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assessment_methodology_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assessment_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("assessment_runs.id", ondelete="SET NULL"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    total_villages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assessed_villages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    partially_assessed_villages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unassessed_villages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    aggregation_method_note: Mapped[str] = mapped_column(Text, nullable=False, default="")

    inventory_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    condition_distribution_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    operational_distribution_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    capacity_demand_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    population_coverage_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    data_completeness_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_distribution_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )

    generated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
