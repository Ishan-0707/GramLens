"""Add TOTP MFA enrollment fields to dev_local_identities.

Revision ID: 0015_dev_local_mfa
Revises: 0014_drop_template_version_index
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015_dev_local_mfa"
down_revision: str | Sequence[str] | None = "0014_drop_template_version_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dev_local_identities",
        sa.Column("totp_factor_id", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "dev_local_identities",
        sa.Column("totp_secret", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "dev_local_identities",
        sa.Column(
            "totp_verified",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "dev_local_identities",
        sa.Column("totp_friendly_name", sa.String(length=100), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("dev_local_identities", "totp_friendly_name")
    op.drop_column("dev_local_identities", "totp_verified")
    op.drop_column("dev_local_identities", "totp_secret")
    op.drop_column("dev_local_identities", "totp_factor_id")
