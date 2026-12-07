"""Phase 8 SQLAlchemy ORM models for Development Recommendations & Impact Simulation."""

import uuid
from datetime import datetime
from typing import Any

from geoalchemy2 import Geometry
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


class RecommendationMethodologyVersion(Base):
    """Versioned scoring weights, intervention rules & pluggable cost norm catalog."""

    __tablename__ = "recommendation_methodology_versions"
    __table_args__ = (
        UniqueConstraint(
            "version_code",
            name="recommendation_methodology_versions_version_code_key",
        ),
        Index("ix_rec_methodology_versions_code", "version_code", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    priority_weights_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    intervention_rules_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    cost_norms_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RecommendationRun(Base):
    """Reproducible recommendation generation run derived from a Phase 7 gap run."""

    __tablename__ = "recommendation_runs"
    __table_args__ = (
        Index("ix_rec_runs_org", "organization_id"),
        Index("ix_rec_runs_reg", "region_entity_id"),
        Index("ix_rec_runs_gap", "gap_run_id"),
        Index("ix_rec_runs_syn", "is_synthetic"),
        Index("ix_rec_runs_created", "created_at"),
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
    gap_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gap_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    methodology_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recommendation_methodology_versions.id", ondelete="RESTRICT"),
        nullable=False,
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

    recommendations: Mapped[list["DevelopmentRecommendation"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    scenarios: Mapped[list["ImpactSimulationScenario"]] = relationship(
        back_populates="recommendation_run", cascade="all, delete-orphan"
    )


class DevelopmentRecommendation(Base):
    """Ranked candidate intervention per village/category/gap with 10-point traceability."""

    __tablename__ = "development_recommendations"
    __table_args__ = (
        CheckConstraint(
            "eligibility_status IN ("
            "'confirmed_need','suspected_need','insufficient_evidence',"
            "'not_eligible','no_intervention_identified'"
            ")",
            name="ck_dev_rec_eligibility_status",
        ),
        CheckConstraint(
            "intervention_category IN ("
            "'new_construction','facility_expansion','facility_rehabilitation',"
            "'operational_restoration','capacity_enhancement','coverage_improvement',"
            "'accessibility_improvement','other_intervention'"
            ")",
            name="ck_dev_rec_intervention_category",
        ),
        CheckConstraint(
            "cost_status IN ('estimated','user_configured','insufficient_data')",
            name="ck_dev_rec_cost_status",
        ),
        CheckConstraint(
            "priority_band IN ("
            "'critical_priority','high_priority','medium_priority',"
            "'low_priority','deferred_evidence','none'"
            ")",
            name="ck_dev_rec_priority_band",
        ),
        CheckConstraint(
            "priority_score IS NULL OR (priority_score >= 0.0 AND priority_score <= 100.0)",
            name="ck_dev_rec_priority_bounds",
        ),
        Index("ix_dev_recs_run", "run_id"),
        Index("ix_dev_recs_gap", "source_gap_id"),
        Index("ix_dev_recs_org", "organization_id"),
        Index("ix_dev_recs_village", "village_id"),
        Index("ix_dev_recs_category", "category_id"),
        Index("ix_dev_recs_cat_code", "facility_category_code"),
        Index("ix_dev_recs_elig", "eligibility_status"),
        Index("ix_dev_recs_int_cat", "intervention_category"),
        Index("ix_dev_recs_mutex", "mutual_exclusion_group_key"),
        Index("ix_dev_recs_prio", "priority_score"),
        Index("ix_dev_recs_cost_status", "cost_status"),
        Index("ix_dev_recs_syn", "is_synthetic"),
        Index("ix_dev_recs_proposed_geom", "proposed_location_geom", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recommendation_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_gap_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("village_infrastructure_gaps.id", ondelete="CASCADE"),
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
    target_facility_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    eligibility_status: Mapped[str] = mapped_column(String(32), nullable=False)
    intervention_category: Mapped[str] = mapped_column(String(40), nullable=False)
    intervention_title: Mapped[str] = mapped_column(String(220), nullable=False)
    mutual_exclusion_group_key: Mapped[str] = mapped_column(String(140), nullable=False)

    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority_band: Mapped[str] = mapped_column(String(24), nullable=False, index=True)

    expected_beneficiaries: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_capacity_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    capacity_unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    estimated_travel_time_gain_min: Mapped[float | None] = mapped_column(Float, nullable=True)

    indicative_cost_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="insufficient_data"
    )
    cost_breakdown_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    proposed_location_geom: Mapped[Any | None] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326, spatial_index=False), nullable=True
    )
    is_proposed_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="insufficient")
    rationale_summary: Mapped[str] = mapped_column(Text, nullable=False)
    traceability_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    run: Mapped["RecommendationRun"] = relationship(back_populates="recommendations")


class ImpactSimulationScenario(Base):
    """Non-destructive counterfactual impact simulation scenario over candidate interventions."""

    __tablename__ = "impact_simulation_scenarios"
    __table_args__ = (
        Index("ix_sim_scenarios_org", "organization_id"),
        Index("ix_sim_scenarios_rec_run", "recommendation_run_id"),
        Index("ix_sim_scenarios_syn", "is_synthetic"),
        Index("ix_sim_scenarios_created", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    recommendation_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recommendation_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    baseline_gap_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gap_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    baseline_accessibility_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accessibility_analysis_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    recommendation_run: Mapped["RecommendationRun"] = relationship(back_populates="scenarios")
    items: Mapped[list["SimulationScenarioIntervention"]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )
    village_outcomes: Mapped[list["SimulationVillageOutcome"]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )


class SimulationScenarioIntervention(Base):
    """Selected candidate intervention in an impact simulation scenario."""

    __tablename__ = "simulation_scenario_interventions"
    __table_args__ = (
        Index("ix_sim_items_scenario", "scenario_id"),
        Index("ix_sim_items_rec", "recommendation_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("impact_simulation_scenarios.id", ondelete="CASCADE"),
        nullable=False,
    )
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("development_recommendations.id", ondelete="CASCADE"),
        nullable=False,
    )
    custom_scale_factor: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    custom_cost_override_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    scenario: Mapped["ImpactSimulationScenario"] = relationship(back_populates="items")


class SimulationVillageOutcome(Base):
    """Simulated counterfactual village-level infrastructure outcome & sensitivity bounds."""

    __tablename__ = "simulation_village_outcomes"
    __table_args__ = (
        Index("ix_sim_outcomes_scenario", "scenario_id"),
        Index("ix_sim_outcomes_village", "village_id"),
        Index("ix_sim_outcomes_cat", "facility_category_code"),
        Index("ix_sim_outcomes_syn", "is_synthetic"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("impact_simulation_scenarios.id", ondelete="CASCADE"),
        nullable=False,
    )
    village_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    facility_category_code: Mapped[str] = mapped_column(String(64), nullable=False)
    baseline_gap_status: Mapped[str] = mapped_column(String(32), nullable=False)
    simulated_gap_status: Mapped[str] = mapped_column(String(32), nullable=False)
    baseline_severity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    simulated_severity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    severity_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_travel_time_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    simulated_travel_time_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    travel_time_delta_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_capacity: Mapped[float | None] = mapped_column(Float, nullable=True)
    simulated_capacity: Mapped[float | None] = mapped_column(Float, nullable=True)
    capacity_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_unmet_demand: Mapped[float | None] = mapped_column(Float, nullable=True)
    simulated_unmet_demand: Mapped[float | None] = mapped_column(Float, nullable=True)
    unmet_demand_delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    population_newly_served: Mapped[int | None] = mapped_column(Integer, nullable=True)
    coverage_delta_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    sensitivity_low_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    sensitivity_high_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    explainability_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    scenario: Mapped["ImpactSimulationScenario"] = relationship(back_populates="village_outcomes")


class DevelopmentBudgetPlan(Base):
    """Persisted, reviewable snapshot of a scoped recommendation portfolio."""

    __tablename__ = "development_budget_plans"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','pending_review','approved','rejected')",
            name="ck_development_budget_plan_status",
        ),
        CheckConstraint(
            "budget_inr IS NULL OR budget_inr >= 0",
            name="ck_development_budget_plan_budget_nonnegative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    region_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("geographic_entities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recommendation_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recommendation_runs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft", index=True)
    budget_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    constraints_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    schedule_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    projects: Mapped[list["DevelopmentPlanProject"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )


class DevelopmentPlanProject(Base):
    """Persisted multi-year project schedule and implementation status row for a roadmap plan."""

    __tablename__ = "development_plan_projects"
    __table_args__ = (
        UniqueConstraint("plan_id", "recommendation_id", name="uq_dev_plan_project_rec"),
        CheckConstraint(
            "schedule_status IN ('scheduled','unscheduled','conflict')",
            name="ck_dev_plan_proj_schedule_status",
        ),
        CheckConstraint(
            "implementation_status IN "
            "('not_started','in_progress','delayed','completed','unable_to_verify')",
            name="ck_dev_plan_proj_impl_status",
        ),
        CheckConstraint(
            "progress_pct IS NULL OR (progress_pct >= 0 AND progress_pct <= 100)",
            name="ck_dev_plan_proj_progress_pct",
        ),
        CheckConstraint(
            "scheduled_start_month IS NULL OR "
            "(scheduled_start_month >= 1 AND scheduled_start_month <= 12)",
            name="ck_dev_plan_proj_start_month",
        ),
        CheckConstraint(
            "scheduled_end_month IS NULL OR "
            "(scheduled_end_month >= 1 AND scheduled_end_month <= 12)",
            name="ck_dev_plan_proj_end_month",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("development_budget_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("development_recommendations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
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
        index=True,
    )
    intervention_title: Mapped[str] = mapped_column(String(220), nullable=False)
    facility_category_code: Mapped[str] = mapped_column(String(64), nullable=False)
    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_beneficiaries: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="insufficient_data", server_default="insufficient_data"
    )
    cost_source: Mapped[str | None] = mapped_column(String(240), nullable=True)
    duration_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_source: Mapped[str | None] = mapped_column(String(240), nullable=True)
    depends_on_ids_json: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    scheduled_start_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scheduled_start_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scheduled_end_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scheduled_end_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schedule_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unscheduled", server_default="unscheduled"
    )
    schedule_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    implementation_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_started", server_default="not_started"
    )
    progress_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    progress_source: Mapped[str | None] = mapped_column(String(240), nullable=True)
    progress_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_synthetic: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    plan: Mapped["DevelopmentBudgetPlan"] = relationship(back_populates="projects")
