"""Phase 10: public demo role and monitoring/report permissions.

Revision ID: 0009_phase10_demo
Revises: 0008_phase8_recommendations
Create Date: 2026-12-05
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_phase10_demo"
down_revision: str | Sequence[str] | None = "0008_phase8_recommendations"
branch_labels: str | Sequence[str] = None
depends_on: str | Sequence[str] = None

PHASE10_PERMISSIONS = [
    (
        "monitoring:read",
        "View development progress monitoring and historical comparisons",
        "monitoring",
    ),
    ("reports:read", "View and export permitted development reports", "reporting"),
]

DEMO_READ_PERMISSIONS = [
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
]


def upgrade() -> None:
    conn = op.get_bind()

    role_row = conn.execute(
        sa.text("SELECT id FROM roles WHERE name = :name"), {"name": "public_demo"}
    ).first()
    demo_role_id = role_row[0] if role_row else uuid.uuid4()
    if role_row is None:
        op.execute(
            sa.text(
                """
                INSERT INTO roles (id, name, display_name, description, hierarchy_level, is_system)
                VALUES (:id, 'public_demo', 'Public Demo (Read Only)', :description, 5, true)
                """
            ).bindparams(
                description=(
                    "Restricted public demonstration role for read-only exploration of the "
                    "Khordha pilot and reporting outputs."
                ),
                id=demo_role_id,
            )
        )

    for code, description, module in PHASE10_PERMISSIONS:
        permission_row = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).first()
        permission_id = permission_row[0] if permission_row else uuid.uuid4()
        if permission_row is None:
            op.execute(
                sa.text(
                    """
                    INSERT INTO permissions (id, code, description, module)
                    VALUES (:id, :code, :description, :module)
                    """
                ).bindparams(
                    id=permission_id,
                    code=code,
                    description=description,
                    module=module,
                )
            )

    for code in DEMO_READ_PERMISSIONS:
        permission_row = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).first()
        if permission_row:
            op.execute(
                sa.text(
                    """
                    INSERT INTO role_permissions (role_id, permission_id)
                    VALUES (:role_id, :permission_id)
                    ON CONFLICT DO NOTHING
                    """
                ).bindparams(role_id=demo_role_id, permission_id=permission_row[0])
            )

    # Existing viewers can use monitoring and reports without gaining write permissions.
    for code in ("monitoring:read", "reports:read"):
        op.execute(
            sa.text(
                """
                INSERT INTO role_permissions (role_id, permission_id)
                SELECT r.id, p.id
                FROM roles r
                CROSS JOIN permissions p
                WHERE r.name = 'viewer' AND p.code = :code
                ON CONFLICT DO NOTHING
                """
            ).bindparams(code=code)
        )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            DELETE FROM role_permissions
            WHERE role_id IN (SELECT id FROM roles WHERE name = 'public_demo')
               OR permission_id IN (
                   SELECT id FROM permissions WHERE code IN ('monitoring:read', 'reports:read')
               )
            """
        )
    )
    op.execute(sa.text("DELETE FROM roles WHERE name = 'public_demo'"))
    op.execute(sa.text("DELETE FROM permissions WHERE code IN ('monitoring:read', 'reports:read')"))
