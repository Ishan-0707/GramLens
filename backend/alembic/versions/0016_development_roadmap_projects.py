"""Add development_plan_projects table for Phase 9 Development Roadmap tracking.

Revision ID: 0016_dev_roadmap_projects
Revises: 0015_dev_local_mfa
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0016_dev_roadmap_projects"
down_revision: str | Sequence[str] | None = "0015_dev_local_mfa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "development_plan_projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("recommendation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("village_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("intervention_title", sa.String(length=220), nullable=False),
        sa.Column("facility_category_code", sa.String(length=64), nullable=False),
        sa.Column("priority_score", sa.Float(), nullable=True),
        sa.Column("expected_beneficiaries", sa.Integer(), nullable=True),
        sa.Column("cost_inr", sa.Float(), nullable=True),
        sa.Column(
            "cost_status",
            sa.String(length=24),
            server_default=sa.text("'insufficient_data'"),
            nullable=False,
        ),
        sa.Column("cost_source", sa.String(length=240), nullable=True),
        sa.Column("duration_months", sa.Integer(), nullable=True),
        sa.Column("duration_source", sa.String(length=240), nullable=True),
        sa.Column(
            "depends_on_ids_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("scheduled_start_year", sa.Integer(), nullable=True),
        sa.Column("scheduled_start_month", sa.Integer(), nullable=True),
        sa.Column("scheduled_end_year", sa.Integer(), nullable=True),
        sa.Column("scheduled_end_month", sa.Integer(), nullable=True),
        sa.Column(
            "schedule_status",
            sa.String(length=24),
            server_default=sa.text("'unscheduled'"),
            nullable=False,
        ),
        sa.Column("schedule_reason", sa.Text(), nullable=True),
        sa.Column(
            "implementation_status",
            sa.String(length=24),
            server_default=sa.text("'not_started'"),
            nullable=False,
        ),
        sa.Column("progress_pct", sa.Float(), nullable=True),
        sa.Column("progress_source", sa.String(length=240), nullable=True),
        sa.Column("progress_notes", sa.Text(), nullable=True),
        sa.Column("status_updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "is_synthetic",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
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
            "schedule_status IN ('scheduled','unscheduled','conflict')",
            name="ck_dev_plan_proj_schedule_status",
        ),
        sa.CheckConstraint(
            "implementation_status IN "
            "('not_started','in_progress','delayed','completed','unable_to_verify')",
            name="ck_dev_plan_proj_impl_status",
        ),
        sa.CheckConstraint(
            "progress_pct IS NULL OR (progress_pct >= 0 AND progress_pct <= 100)",
            name="ck_dev_plan_proj_progress_pct",
        ),
        sa.CheckConstraint(
            "scheduled_start_month IS NULL OR "
            "(scheduled_start_month >= 1 AND scheduled_start_month <= 12)",
            name="ck_dev_plan_proj_start_month",
        ),
        sa.CheckConstraint(
            "scheduled_end_month IS NULL OR "
            "(scheduled_end_month >= 1 AND scheduled_end_month <= 12)",
            name="ck_dev_plan_proj_end_month",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["plan_id"], ["development_budget_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["recommendation_id"], ["development_recommendations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["status_updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["village_id"], ["geographic_entities.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_id", "recommendation_id", name="uq_dev_plan_project_rec"),
    )
    op.create_index(
        "ix_development_plan_projects_plan_id",
        "development_plan_projects",
        ["plan_id"],
        unique=False,
    )
    op.create_index(
        "ix_development_plan_projects_recommendation_id",
        "development_plan_projects",
        ["recommendation_id"],
        unique=False,
    )
    op.create_index(
        "ix_development_plan_projects_organization_id",
        "development_plan_projects",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_development_plan_projects_village_id",
        "development_plan_projects",
        ["village_id"],
        unique=False,
    )
    op.create_index(
        "ix_development_plan_projects_is_synthetic",
        "development_plan_projects",
        ["is_synthetic"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_development_plan_projects_is_synthetic", table_name="development_plan_projects"
    )
    op.drop_index(
        "ix_development_plan_projects_village_id", table_name="development_plan_projects"
    )
    op.drop_index(
        "ix_development_plan_projects_organization_id", table_name="development_plan_projects"
    )
    op.drop_index(
        "ix_development_plan_projects_recommendation_id", table_name="development_plan_projects"
    )
    op.drop_index("ix_development_plan_projects_plan_id", table_name="development_plan_projects")
    op.drop_table("development_plan_projects")
