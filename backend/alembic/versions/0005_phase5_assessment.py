"""Phase 5: assessment methodology, facility condition/readiness, population, and profiles.

Revision ID: 0005_phase5_assessment
Revises: 0004_phase4_infra
Create Date: 2026-12-03
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.modules.assessment.methodology_seed import (
    DEFAULT_METHODOLOGY_SEED,
    TEMPLATE_SEEDS,
)

revision: str = "0005_phase5_assessment"
down_revision: str | Sequence[str] | None = "0004_phase4_infra"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PHASE5_PERMISSIONS = [
    (
        "assessment:read",
        "View assessment templates, facility assessments, demographics, profiles & Khordha status",
        "assessment",
    ),
    (
        "assessment:create",
        "Create and submit draft facility condition and readiness assessments",
        "assessment",
    ),
    (
        "assessment:approve",
        "Maker-checker review to approve or reject submitted facility assessments",
        "assessment",
    ),
    (
        "assessment:methodology:manage",
        "Create and manage assessment methodology versions, templates, and criteria",
        "assessment",
    ),
    (
        "population:manage",
        "Record and verify demographic and service-demand observations",
        "assessment",
    ),
    (
        "profile:generate",
        "Generate persisted village and hierarchical regional profile snapshots",
        "assessment",
    ),
]

PHASE5_ROLE_PERMS: dict[str, list[str]] = {
    "viewer": ["assessment:read"],
    "field_surveyor": ["assessment:read", "assessment:create"],
    "block_planner": [
        "assessment:read",
        "assessment:create",
        "assessment:approve",
        "population:manage",
        "profile:generate",
    ],
    "district_planner": [
        "assessment:read",
        "assessment:create",
        "assessment:approve",
        "population:manage",
        "profile:generate",
    ],
    "state_admin": [code for code, _, _ in PHASE5_PERMISSIONS],
    "super_admin": [code for code, _, _ in PHASE5_PERMISSIONS],
}


def upgrade() -> None:
    op.create_table(
        "assessment_methodology_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_code", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "scoring_policy_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_code", name="uq_assessment_methodology_version_code"),
    )
    op.create_index(
        "ix_assessment_methodology_versions_code",
        "assessment_methodology_versions",
        ["version_code"],
    )

    op.create_table(
        "assessment_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("category_code", sa.String(length=64), nullable=False),
        sa.Column("code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "checklist_schema_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"],
            ["assessment_methodology_versions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["infrastructure_categories.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "methodology_version_id", "code", name="uq_assessment_tpl_version_code"
        ),
    )
    op.create_index(
        "ix_assessment_templates_category_code", "assessment_templates", ["category_code"]
    )

    op.create_table(
        "assessment_criteria",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("criterion_code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "applicable_facility_type_codes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("measurement_definition", sa.Text(), nullable=False, server_default=""),
        sa.Column("data_type", sa.String(length=24), nullable=False),
        sa.Column("unit", sa.String(length=48), nullable=True),
        sa.Column("assessment_method", sa.String(length=64), nullable=False),
        sa.Column(
            "acceptable_values_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "threshold_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("threshold_authority_type", sa.String(length=32), nullable=False),
        sa.Column("threshold_source", sa.String(length=240), nullable=True),
        sa.Column("threshold_publication_date", sa.Date(), nullable=True),
        sa.Column("threshold_applicability", sa.Text(), nullable=True),
        sa.Column("required_evidence", sa.Text(), nullable=False, server_default=""),
        sa.Column("freshness_max_days", sa.Integer(), nullable=False, server_default="365"),
        sa.Column("confidence_requirement", sa.String(length=24), nullable=False),
        sa.Column("weight", sa.Float(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="100"),
        sa.CheckConstraint(
            "threshold_authority_type IN ('official_standard','gramlens_assessment_rule')",
            name="ck_criterion_threshold_authority",
        ),
        sa.CheckConstraint(
            "data_type IN ('boolean','integer','number','categorical','rating_1_5','text')",
            name="ck_criterion_data_type",
        ),
        sa.ForeignKeyConstraint(["template_id"], ["assessment_templates.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template_id", "criterion_code", name="uq_assessment_criterion_code"),
    )
    op.create_index("ix_assessment_criteria_template_id", "assessment_criteria", ["template_id"])

    op.create_table(
        "population_observations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("geographic_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reference_year", sa.Integer(), nullable=False),
        sa.Column("observation_period", sa.String(length=64), nullable=False),
        sa.Column("measurement_definition", sa.Text(), nullable=False),
        sa.Column("total_population", sa.Integer(), nullable=True),
        sa.Column("household_count", sa.Integer(), nullable=True),
        sa.Column("school_age_population", sa.Integer(), nullable=True),
        sa.Column("healthcare_target_population", sa.Integer(), nullable=True),
        sa.Column("drinking_water_households", sa.Integer(), nullable=True),
        sa.Column("agricultural_households", sa.Integer(), nullable=True),
        sa.Column(
            "age_distribution_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "demand_indicators_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("collection_date", sa.Date(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("epistemic_classification", sa.String(length=40), nullable=False),
        sa.Column("confidence_level", sa.String(length=24), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reference_year >= 1950 AND reference_year <= 2100",
            name="ck_pop_obs_ref_year",
        ),
        sa.CheckConstraint(
            "total_population IS NULL OR total_population >= 0",
            name="ck_pop_obs_total_nonneg",
        ),
        sa.CheckConstraint(
            "household_count IS NULL OR household_count >= 0",
            name="ck_pop_obs_hh_nonneg",
        ),
        sa.CheckConstraint(
            "verification_status IN ("
            "'verified','pending_verification','unverified','rejected','outdated'"
            ")",
            name="ck_pop_obs_verification_status",
        ),
        sa.CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_outdated','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_pop_obs_epistemic",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["geographic_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["verified_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_population_observations_geo",
        "population_observations",
        ["geographic_entity_id"],
    )
    op.create_index(
        "ix_population_observations_year",
        "population_observations",
        ["reference_year"],
    )

    op.create_table(
        "facility_assessments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("facility_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("geographic_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("assessor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("assessment_date", sa.Date(), nullable=False),
        sa.Column("workflow_status", sa.String(length=24), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("structural_condition", sa.String(length=24), nullable=False),
        sa.Column("functional_condition", sa.String(length=32), nullable=False),
        sa.Column("operational_readiness", sa.String(length=24), nullable=False),
        sa.Column("maintenance_requirement", sa.String(length=32), nullable=False),
        sa.Column(
            "deficiencies_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "critical_defects_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "observations_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "evidence_refs_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("field_remarks", sa.Text(), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("condition_score", sa.Float(), nullable=True),
        sa.Column("readiness_score", sa.Float(), nullable=True),
        sa.Column(
            "score_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("score_status", sa.String(length=32), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("confidence_tier", sa.String(length=24), nullable=False),
        sa.Column(
            "confidence_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "workflow_status IN ('draft','submitted','approved','rejected','superseded')",
            name="ck_facility_assess_workflow",
        ),
        sa.CheckConstraint(
            "verification_status IN ('verified','pending_verification','unverified','rejected')",
            name="ck_facility_assess_verif",
        ),
        sa.CheckConstraint(
            "structural_condition IN ('excellent','good','fair','poor','critical','not_assessed')",
            name="ck_facility_assess_struct",
        ),
        sa.CheckConstraint(
            "functional_condition IN ("
            "'fully_functional','partially_functional','non_functional','not_assessed'"
            ")",
            name="ck_facility_assess_func",
        ),
        sa.CheckConstraint(
            "operational_readiness IN ('ready','partially_ready','not_ready','not_assessed')",
            name="ck_facility_assess_ready",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["geographic_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["template_id"], ["assessment_templates.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"],
            ["assessment_methodology_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["assessor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_facility_assessments_facility", "facility_assessments", ["facility_id"])
    op.create_index("ix_facility_assessments_geo", "facility_assessments", ["geographic_entity_id"])
    op.create_index("ix_facility_assessments_workflow", "facility_assessments", ["workflow_status"])

    op.create_table(
        "assessment_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope_level", sa.String(length=32), nullable=False),
        sa.Column("geographic_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("triggered_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"],
            ["assessment_methodology_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["geographic_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["triggered_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessment_runs_geo", "assessment_runs", ["geographic_entity_id"])

    op.create_table(
        "assessment_metric_calculations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("assessment_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("geographic_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("category_code", sa.String(length=64), nullable=False),
        sa.Column("metric_code", sa.String(length=80), nullable=False),
        sa.Column("metric_name", sa.String(length=160), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("numeric_value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=48), nullable=False, server_default=""),
        sa.Column("formula", sa.Text(), nullable=False),
        sa.Column(
            "inputs_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "input_sources_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "reference_dates_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("methodology_version_code", sa.String(length=48), nullable=False),
        sa.Column("confidence_tier", sa.String(length=24), nullable=False),
        sa.Column(
            "limitations_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "calculated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ("
            "'calculated','insufficient_data','outdated_input',"
            "'pending_verification','not_applicable'"
            ")",
            name="ck_assess_metric_state",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assessment_run_id"], ["assessment_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["geographic_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assessment_metric_calc_geo",
        "assessment_metric_calculations",
        ["geographic_entity_id"],
    )

    op.create_table(
        "village_profile_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("geographic_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assessment_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("profile_status", sa.String(length=32), nullable=False),
        sa.Column(
            "geographic_identity_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "infrastructure_inventory_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "service_capacity_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "infrastructure_assessment_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "population_profile_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "data_reliability_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("confidence_tier", sa.String(length=24), nullable=False),
        sa.Column("data_completeness_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("assessed_categories_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_facilities_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("verified_facilities_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["geographic_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"],
            ["assessment_methodology_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["assessment_run_id"], ["assessment_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["generated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_village_profile_snapshots_geo", "village_profile_snapshots", ["geographic_entity_id"]
    )
    op.create_index(
        "ix_village_profile_snapshots_generated", "village_profile_snapshots", ["generated_at"]
    )

    op.create_table(
        "regional_profile_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("geographic_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("admin_level", sa.String(length=32), nullable=False),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assessment_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total_villages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("assessed_villages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("partially_assessed_villages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unassessed_villages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("aggregation_method_note", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "inventory_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "condition_distribution_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "operational_distribution_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "capacity_demand_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "population_coverage_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("data_completeness_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "confidence_distribution_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("generated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["geographic_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"],
            ["assessment_methodology_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["assessment_run_id"], ["assessment_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["generated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_regional_profile_snapshots_geo", "regional_profile_snapshots", ["geographic_entity_id"]
    )

    # Seed methodology v1.0-phase5, 10 category templates, criteria, and Phase 5 RBAC permissions
    conn = op.get_bind()
    meth_table = sa.table(
        "assessment_methodology_versions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("version_code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("scoring_policy_json", postgresql.JSONB),
        sa.column("is_active", sa.Boolean),
        sa.column("is_default", sa.Boolean),
    )
    tpl_table = sa.table(
        "assessment_templates",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("methodology_version_id", postgresql.UUID(as_uuid=True)),
        sa.column("category_id", postgresql.UUID(as_uuid=True)),
        sa.column("category_code", sa.String),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("checklist_schema_json", postgresql.JSONB),
        sa.column("is_system", sa.Boolean),
        sa.column("is_active", sa.Boolean),
    )
    crit_table = sa.table(
        "assessment_criteria",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("template_id", postgresql.UUID(as_uuid=True)),
        sa.column("criterion_code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("applicable_facility_type_codes", postgresql.JSONB),
        sa.column("measurement_definition", sa.Text),
        sa.column("data_type", sa.String),
        sa.column("unit", sa.String),
        sa.column("assessment_method", sa.String),
        sa.column("acceptable_values_json", postgresql.JSONB),
        sa.column("threshold_json", postgresql.JSONB),
        sa.column("threshold_authority_type", sa.String),
        sa.column("threshold_source", sa.String),
        sa.column("threshold_publication_date", sa.Date),
        sa.column("threshold_applicability", sa.Text),
        sa.column("required_evidence", sa.Text),
        sa.column("freshness_max_days", sa.Integer),
        sa.column("confidence_requirement", sa.String),
        sa.column("weight", sa.Float),
        sa.column("display_order", sa.Integer),
    )

    meth_id = uuid.uuid4()
    op.bulk_insert(
        meth_table,
        [
            {
                "id": meth_id,
                "version_code": DEFAULT_METHODOLOGY_SEED["version_code"],
                "name": DEFAULT_METHODOLOGY_SEED["name"],
                "description": DEFAULT_METHODOLOGY_SEED["description"],
                "scoring_policy_json": DEFAULT_METHODOLOGY_SEED["scoring_policy_json"],
                "is_active": True,
                "is_default": True,
            }
        ],
    )

    cat_rows = conn.execute(sa.text("SELECT id, code FROM infrastructure_categories")).all()
    cat_map = {code: cid for cid, code in cat_rows}

    tpl_inserts: list[dict] = []
    crit_inserts: list[dict] = []
    for tpl in TEMPLATE_SEEDS:
        tpl_id = uuid.uuid4()
        tpl_inserts.append(
            {
                "id": tpl_id,
                "methodology_version_id": meth_id,
                "category_id": cat_map.get(tpl["category_code"]),
                "category_code": tpl["category_code"],
                "code": tpl["code"],
                "name": tpl["name"],
                "description": tpl["description"],
                "checklist_schema_json": tpl["checklist_schema_json"],
                "is_system": True,
                "is_active": True,
            }
        )
        for c in tpl["criteria"]:
            crit_inserts.append({"id": uuid.uuid4(), "template_id": tpl_id, **c})

    if tpl_inserts:
        op.bulk_insert(tpl_table, tpl_inserts)
    if crit_inserts:
        op.bulk_insert(crit_table, crit_inserts)

    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
        sa.column("module", sa.String),
    )
    perm_ids: dict[str, uuid.UUID] = {}
    for code, desc, module in PHASE5_PERMISSIONS:
        existing_id = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if existing_id is None:
            pid = uuid.uuid4()
            op.bulk_insert(
                perms_table, [{"id": pid, "code": code, "description": desc, "module": module}]
            )
            perm_ids[code] = pid
        else:
            perm_ids[code] = existing_id

    rp_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )
    rp_rows = []
    for role_name, perm_codes in PHASE5_ROLE_PERMS.items():
        role_id = conn.execute(
            sa.text("SELECT id FROM roles WHERE name = :name"), {"name": role_name}
        ).scalar_one_or_none()
        if role_id is not None:
            for pcode in perm_codes:
                rp_rows.append({"role_id": role_id, "permission_id": perm_ids[pcode]})
    if rp_rows:
        op.bulk_insert(rp_table, rp_rows)


def downgrade() -> None:
    conn = op.get_bind()
    for code, _, _ in PHASE5_PERMISSIONS:
        pid = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if pid is not None:
            conn.execute(
                sa.text("DELETE FROM role_permissions WHERE permission_id = :pid"), {"pid": pid}
            )
            conn.execute(sa.text("DELETE FROM permissions WHERE id = :pid"), {"pid": pid})

    op.drop_table("regional_profile_snapshots")
    op.drop_table("village_profile_snapshots")
    op.drop_table("assessment_metric_calculations")
    op.drop_table("assessment_runs")
    op.drop_table("facility_assessments")
    op.drop_table("population_observations")
    op.drop_table("assessment_criteria")
    op.drop_table("assessment_templates")
    op.drop_table("assessment_methodology_versions")
