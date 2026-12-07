"""Separate Platform Owner permissions from scoped government and demo roles.

Revision ID: 0010_platform_owner
Revises: 0009_phase10_demo
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_platform_owner"
down_revision: str | Sequence[str] | None = "0009_phase10_demo"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEMO_READ_PERMISSIONS = (
    "workspace:read",
    "profile:read",
    "data:read",
    "geo:read",
    "infra:read",
    "assessment:read",
    "accessibility:read",
    "gap:read",
    "recommendation:read",
    "monitoring:read",
    "reports:read",
)


def upgrade() -> None:
    # The Platform Owner is the only role with cross-tenant scope and all known permissions.
    op.execute(
        sa.text(
            """
            INSERT INTO role_permissions (role_id, permission_id)
            SELECT owner.id, permission.id
            FROM roles AS owner
            CROSS JOIN permissions AS permission
            WHERE owner.name = 'super_admin'
            ON CONFLICT DO NOTHING
            """
        )
    )

    # Keep demo identities exclusive and remove any accidental write permissions.
    op.execute(
        sa.text(
            """
            DELETE FROM user_roles
            WHERE role_id <> (SELECT id FROM roles WHERE name = 'public_demo')
              AND user_id IN (
                  SELECT assigned.user_id
                  FROM user_roles AS assigned
                  JOIN roles AS demo ON demo.id = assigned.role_id
                  WHERE demo.name = 'public_demo'
              )
            """
        )
    )
    demo_permissions = ", ".join(f"'{code}'" for code in DEMO_READ_PERMISSIONS)
    op.execute(
        f"""
            DELETE FROM role_permissions
            WHERE role_id IN (SELECT id FROM roles WHERE name = 'public_demo')
              AND permission_id NOT IN (
                  SELECT id FROM permissions WHERE code IN ({demo_permissions})
              )
            """
    )
    op.execute(
        f"""
            INSERT INTO role_permissions (role_id, permission_id)
            SELECT demo.id, permission.id
            FROM roles AS demo
            CROSS JOIN permissions AS permission
            WHERE demo.name = 'public_demo'
              AND permission.code IN ({demo_permissions})
            ON CONFLICT DO NOTHING
            """
    )


def downgrade() -> None:
    # This reconciliation migration intentionally preserves role grants and assignments.
    pass
