"""Phase 2: authentication users, organizations, roles, permissions, and audit logs.

Revision ID: 0002_phase2_auth_rbac
Revises: 0001_phase1_foundation
Create Date: 2026-12-03
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_phase2_auth_rbac"
down_revision: str | Sequence[str] | None = "0001_phase1_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYSTEM_ROLES = [
    ("viewer", "Viewer", "Read-only access to approved workspace views.", 10),
    ("field_surveyor", "Field Surveyor", "Submit local field verification and condition reports.", 20),
    ("block_planner", "Block Planner", "Verify block data, run simulations, and propose projects.", 40),
    ("district_planner", "District Planner", "Manage district users, overrides, and project approvals.", 60),
    ("state_admin", "State Policy Admin", "Manage state organizations, norms, and regional governance.", 80),
    ("super_admin", "Platform Super Admin", "Full platform administration across all tenants.", 100),
]

SYSTEM_PERMISSIONS = [
    ("workspace:read", "Access authenticated GramLens workspace", "workspace"),
    ("profile:read", "View own user profile", "auth"),
    ("profile:update", "Update own editable profile fields", "auth"),
    ("users:read", "View administrative user directory", "admin"),
    ("users:manage", "Update user status and administrative metadata", "admin"),
    ("roles:assign", "Assign or revoke RBAC roles for other users", "admin"),
    ("orgs:read", "View administrative organizations", "admin"),
    ("orgs:manage", "Create and manage administrative organizations", "admin"),
    ("audit:read", "View security and administrative audit logs", "admin"),
    ("data:read", "View rural infrastructure and assessment data (Phase 3+)", "planning"),
    ("assessments:submit", "Submit field condition and capacity updates (Phase 5+)", "assessment"),
    ("assessments:verify", "Verify field submissions (Phase 5+)", "assessment"),
    ("planning:simulate", "Run accessibility, gap, and scenario simulations (Phase 6+)", "planning"),
    ("norms:manage", "Configure regional policy norm profiles (Phase 7+)", "planning"),
    ("projects:approve", "Approve development projects and budgets (Phase 9+)", "investment"),
]

ROLE_PERMISSION_MAP: dict[str, list[str]] = {
    "viewer": ["workspace:read", "profile:read", "profile:update", "data:read"],
    "field_surveyor": [
        "workspace:read",
        "profile:read",
        "profile:update",
        "data:read",
        "assessments:submit",
    ],
    "block_planner": [
        "workspace:read",
        "profile:read",
        "profile:update",
        "data:read",
        "assessments:submit",
        "assessments:verify",
        "planning:simulate",
    ],
    "district_planner": [
        "workspace:read",
        "profile:read",
        "profile:update",
        "users:read",
        "users:manage",
        "roles:assign",
        "orgs:read",
        "data:read",
        "assessments:submit",
        "assessments:verify",
        "planning:simulate",
        "norms:manage",
        "projects:approve",
    ],
    "state_admin": [
        "workspace:read",
        "profile:read",
        "profile:update",
        "users:read",
        "users:manage",
        "roles:assign",
        "orgs:read",
        "orgs:manage",
        "audit:read",
        "data:read",
        "assessments:verify",
        "planning:simulate",
        "norms:manage",
        "projects:approve",
    ],
    "super_admin": [code for code, _, _ in SYSTEM_PERMISSIONS],
}


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("org_type", sa.String(length=40), nullable=False),
        sa.Column("region_code", sa.String(length=64), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"])

    op.create_table(
        "roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("hierarchy_level", sa.Integer(), nullable=False),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_roles_name"),
    )
    op.create_index("ix_roles_name", "roles", ["name"])

    op.create_table(
        "permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("module", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )
    op.create_index("ix_permissions_code", "permissions", ["code"])

    op.create_table(
        "role_permissions",
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("permission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("role_id", "permission_id"),
    )

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supabase_user_id", sa.String(length=128), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("designation", sa.String(length=120), nullable=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("assigned_region_code", sa.String(length=64), nullable=True),
        sa.Column("account_status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("supabase_user_id", name="uq_users_supabase_user_id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_supabase_user_id", "users", ["supabase_user_id"])
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_organization_id", "users", ["organization_id"])
    op.create_index("ix_users_account_status", "users", ["account_status"])

    op.create_table(
        "user_roles",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("user_id", "role_id"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_actor_user_id", "audit_logs", ["actor_user_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    # Seed baseline RBAC roles & permissions
    roles_table = sa.table(
        "roles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String),
        sa.column("display_name", sa.String),
        sa.column("description", sa.Text),
        sa.column("hierarchy_level", sa.Integer),
        sa.column("is_system", sa.Boolean),
    )
    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
        sa.column("module", sa.String),
    )
    rp_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )

    role_ids = {name: uuid.uuid4() for name, _, _, _ in SYSTEM_ROLES}
    perm_ids = {code: uuid.uuid4() for code, _, _ in SYSTEM_PERMISSIONS}

    op.bulk_insert(
        roles_table,
        [
            {
                "id": role_ids[name],
                "name": name,
                "display_name": display_name,
                "description": description,
                "hierarchy_level": level,
                "is_system": True,
            }
            for name, display_name, description, level in SYSTEM_ROLES
        ],
    )
    op.bulk_insert(
        perms_table,
        [
            {
                "id": perm_ids[code],
                "code": code,
                "description": description,
                "module": module,
            }
            for code, description, module in SYSTEM_PERMISSIONS
        ],
    )
    op.bulk_insert(
        rp_table,
        [
            {"role_id": role_ids[role_name], "permission_id": perm_ids[perm_code]}
            for role_name, perm_codes in ROLE_PERMISSION_MAP.items()
            for perm_code in perm_codes
        ],
    )
    op.execute(
        """
        INSERT INTO system_metadata (key, value)
        VALUES ('foundation_phase', 'phase_2')
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """
    )


def downgrade() -> None:
    op.execute(
        """
        INSERT INTO system_metadata (key, value)
        VALUES ('foundation_phase', 'phase_1')
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """
    )
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_user_id", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_table("user_roles")
    op.drop_index("ix_users_account_status", table_name="users")
    op.drop_index("ix_users_organization_id", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_index("ix_users_supabase_user_id", table_name="users")
    op.drop_table("users")
    op.drop_table("role_permissions")
    op.drop_index("ix_permissions_code", table_name="permissions")
    op.drop_table("permissions")
    op.drop_index("ix_roles_name", table_name="roles")
    op.drop_table("roles")
    op.drop_index("ix_organizations_slug", table_name="organizations")
    op.drop_table("organizations")
