"""Drop a redundant template version index covered by a unique prefix.

Revision ID: 0014_drop_template_version_index
Revises: 0013_query_indexes
Create Date: 2026-12-06
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0014_drop_template_version_index"
down_revision: str | Sequence[str] | None = "0013_query_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(
            "ix_assessment_templates_methodology_version_id",
            table_name="assessment_templates",
            schema="public",
            if_exists=True,
            postgresql_concurrently=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_assessment_templates_methodology_version_id",
            "assessment_templates",
            ["methodology_version_id"],
            schema="public",
            if_not_exists=True,
            postgresql_concurrently=True,
        )
