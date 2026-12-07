"""Persist scoped budget plans, allocation snapshots, schedules, and reviews.

Revision ID: 0011_development_plans
Revises: 0010_platform_owner
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0011_development_plans"
down_revision: str | Sequence[str] | None = "0010_platform_owner"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "development_budget_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("region_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recommendation_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("budget_inr", sa.Float(), nullable=True),
        sa.Column(
            "constraints_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "schedule_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "result_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('draft','pending_review','approved','rejected')",
            name="ck_development_budget_plan_status",
        ),
        sa.CheckConstraint(
            "budget_inr IS NULL OR budget_inr >= 0",
            name="ck_development_budget_plan_budget_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["region_entity_id"],
            ["geographic_entities.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["recommendation_run_id"],
            ["recommendation_runs.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_development_budget_plans_organization_id",
        "development_budget_plans",
        ["organization_id"],
    )
    op.create_index(
        "ix_development_budget_plans_region_entity_id",
        "development_budget_plans",
        ["region_entity_id"],
    )
    op.create_index(
        "ix_development_budget_plans_recommendation_run_id",
        "development_budget_plans",
        ["recommendation_run_id"],
    )
    op.create_index(
        "ix_development_budget_plans_status",
        "development_budget_plans",
        ["status"],
    )
    op.create_index(
        "ix_development_budget_plans_is_synthetic",
        "development_budget_plans",
        ["is_synthetic"],
    )
    op.create_index(
        "ix_development_budget_plans_created_at",
        "development_budget_plans",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_development_budget_plans_created_at",
        table_name="development_budget_plans",
    )
    op.drop_index(
        "ix_development_budget_plans_is_synthetic",
        table_name="development_budget_plans",
    )
    op.drop_index(
        "ix_development_budget_plans_status",
        table_name="development_budget_plans",
    )
    op.drop_index(
        "ix_development_budget_plans_recommendation_run_id",
        table_name="development_budget_plans",
    )
    op.drop_index(
        "ix_development_budget_plans_region_entity_id",
        table_name="development_budget_plans",
    )
    op.drop_index(
        "ix_development_budget_plans_organization_id",
        table_name="development_budget_plans",
    )
    op.drop_table("development_budget_plans")
