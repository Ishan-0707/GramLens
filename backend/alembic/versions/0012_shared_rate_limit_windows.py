"""Add shared PostgreSQL-backed API rate-limit counters.

Revision ID: 0012_shared_rate_limits
Revises: 0011_development_plans
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012_shared_rate_limits"
down_revision: str | Sequence[str] | None = "0011_development_plans"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "api_rate_limit_windows",
        sa.Column("client_key_hash", sa.String(length=64), nullable=False),
        sa.Column("window_number", sa.BigInteger(), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "window_number >= 0",
            name="ck_api_rate_limit_windows_window_nonnegative",
        ),
        sa.CheckConstraint(
            "request_count >= 1",
            name="ck_api_rate_limit_windows_count_positive",
        ),
        sa.PrimaryKeyConstraint("client_key_hash"),
    )
    op.create_index(
        "ix_api_rate_limit_windows_updated_at",
        "api_rate_limit_windows",
        ["updated_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_api_rate_limit_windows_updated_at",
        table_name="api_rate_limit_windows",
    )
    op.drop_table("api_rate_limit_windows")
