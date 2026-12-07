"""Phase 7: infrastructure gap detection, methodology norms & regional summaries.

Revision ID: 0007_phase7_gaps
Revises: 0006_phase6_accessibility
Create Date: 2026-12-04
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.modules.gaps.methodology_seed import DEFAULT_GAP_METHODOLOGIES

revision: str = "0007_phase7_gaps"
down_revision: str | Sequence[str] | None = "0006_phase6_accessibility"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PHASE7_PERMISSIONS = [
    (
        "gap:read",
        "View gap methodologies, detection runs, village gaps, regional summaries & explainability",
        "gaps",
    ),
    (
        "gap:analyze",
        "Execute infrastructure gap detection runs across villages and administrative regions",
        "gaps",
    ),
    (
        "gap:methodology:manage",
        "Create and manage versioned gap detection methodology norm profiles and weights",
        "gaps",
    ),
]

PHASE7_ROLE_PERMS: dict[str, list[str]] = {
    "viewer": ["gap:read"],
    "field_surveyor": ["gap:read", "gap:analyze"],
    "block_planner": ["gap:read", "gap:analyze"],
    "district_planner": ["gap:read", "gap:analyze", "gap:methodology:manage"],
    "state_admin": ["gap:read", "gap:analyze", "gap:methodology:manage"],
    "super_admin": ["gap:read", "gap:analyze", "gap:methodology:manage"],
}


def upgrade() -> None:
    # 1. Gap Methodology Versions
    op.create_table(
        "gap_methodology_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("terrain_profile", sa.String(length=32), nullable=False, server_default="plain"),
        sa.Column(
            "category_norms_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "severity_weights_json",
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
        sa.CheckConstraint(
            "terrain_profile IN ('plain','hilly_tribal','coastal','custom')",
            name="ck_gap_meth_terrain",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_code"),
    )
    op.create_index(
        "ix_gap_methodology_versions_code",
        "gap_methodology_versions",
        ["version_code"],
        unique=True,
    )

    # 2. Gap Analysis Runs
    op.create_table(
        "gap_analysis_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("region_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("accessibility_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("facility_category_code", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column(
            "summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("run_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["region_entity_id"], ["geographic_entities.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"], ["gap_methodology_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["accessibility_run_id"], ["accessibility_analysis_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["run_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_gap_analysis_runs_org", "gap_analysis_runs", ["organization_id"])
    op.create_index("ix_gap_analysis_runs_region", "gap_analysis_runs", ["region_entity_id"])
    op.create_index("ix_gap_analysis_runs_acc", "gap_analysis_runs", ["accessibility_run_id"])
    op.create_index("ix_gap_analysis_runs_syn", "gap_analysis_runs", ["is_synthetic"])
    op.create_index("ix_gap_analysis_runs_created", "gap_analysis_runs", ["created_at"])

    # 3. Village Infrastructure Gaps
    op.create_table(
        "village_infrastructure_gaps",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("village_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_category_code", sa.String(length=64), nullable=False),
        sa.Column("primary_facility_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("finding_status", sa.String(length=32), nullable=False),
        sa.Column("gap_type", sa.String(length=40), nullable=False),
        sa.Column(
            "triggered_dimensions_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("severity_score", sa.Float(), nullable=True),
        sa.Column("severity_band", sa.String(length=24), nullable=False),
        sa.Column("population_total", sa.Integer(), nullable=True),
        sa.Column("population_reference_year", sa.Integer(), nullable=True),
        sa.Column("demand_value", sa.Float(), nullable=True),
        sa.Column("supply_value", sa.Float(), nullable=True),
        sa.Column("deficit_value", sa.Float(), nullable=True),
        sa.Column("travel_time_minutes", sa.Float(), nullable=True),
        sa.Column("network_distance_m", sa.Float(), nullable=True),
        sa.Column("e2sfca_score", sa.Float(), nullable=True),
        sa.Column("facility_condition_score", sa.Float(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column(
            "confidence_tier", sa.String(length=24), nullable=False, server_default="insufficient"
        ),
        sa.Column("classification_reason", sa.Text(), nullable=False),
        sa.Column(
            "missing_or_outdated_inputs_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "norm_used_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "explainability_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "finding_status IN ("
            "'confirmed_gap','suspected_gap','insufficient_data',"
            "'not_assessed','no_identified_gap'"
            ")",
            name="ck_village_gap_finding_status",
        ),
        sa.CheckConstraint(
            "gap_type IN ("
            "'missing_facility','non_operational_facility','poor_condition',"
            "'insufficient_capacity','insufficient_coverage','accessibility_deficiency',"
            "'multi_factor_deficit','none'"
            ")",
            name="ck_village_gap_type",
        ),
        sa.CheckConstraint(
            "severity_band IN ('critical','high','moderate','low','none','undetermined')",
            name="ck_village_gap_severity_band",
        ),
        sa.CheckConstraint(
            "severity_score IS NULL OR (severity_score >= 0.0 AND severity_score <= 100.0)",
            name="ck_village_gap_severity_bounds",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["gap_analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["village_id"], ["geographic_entities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["category_id"], ["infrastructure_categories.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["primary_facility_id"], ["facilities.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_village_gaps_run", "village_infrastructure_gaps", ["run_id"])
    op.create_index("ix_village_gaps_org", "village_infrastructure_gaps", ["organization_id"])
    op.create_index("ix_village_gaps_village", "village_infrastructure_gaps", ["village_id"])
    op.create_index("ix_village_gaps_category", "village_infrastructure_gaps", ["category_id"])
    op.create_index(
        "ix_village_gaps_cat_code", "village_infrastructure_gaps", ["facility_category_code"]
    )
    op.create_index(
        "ix_village_gaps_finding", "village_infrastructure_gaps", ["finding_status"]
    )
    op.create_index("ix_village_gaps_type", "village_infrastructure_gaps", ["gap_type"])
    op.create_index("ix_village_gaps_band", "village_infrastructure_gaps", ["severity_band"])
    op.create_index("ix_village_gaps_syn", "village_infrastructure_gaps", ["is_synthetic"])

    # 4. Regional Gap Summaries
    op.create_table(
        "regional_gap_summaries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("region_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("admin_level", sa.String(length=32), nullable=False),
        sa.Column("total_villages_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("confirmed_gap_evaluations", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("suspected_gap_evaluations", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "insufficient_data_evaluations", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("not_assessed_evaluations", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("no_gap_evaluations", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("affected_villages_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "villages_with_incomplete_data_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("avg_severity_score", sa.Float(), nullable=True),
        sa.Column("max_severity_score", sa.Float(), nullable=True),
        sa.Column(
            "affected_population_confirmed_or_suspected", sa.Integer(), nullable=True
        ),
        sa.Column(
            "villages_missing_population_count", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("data_completeness_pct", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column(
            "category_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "limitations_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "admin_level IN ('state','district','sub_district','block','gram_panchayat','village')",
            name="ck_reg_gap_admin_level",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["gap_analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["region_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reg_gap_summaries_run", "regional_gap_summaries", ["run_id"])
    op.create_index("ix_reg_gap_summaries_org", "regional_gap_summaries", ["organization_id"])
    op.create_index("ix_reg_gap_summaries_reg", "regional_gap_summaries", ["region_entity_id"])
    op.create_index("ix_reg_gap_summaries_lvl", "regional_gap_summaries", ["admin_level"])
    op.create_index("ix_reg_gap_summaries_syn", "regional_gap_summaries", ["is_synthetic"])

    # Seed baseline methodology versions
    meth_table = sa.table(
        "gap_methodology_versions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("version_code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("terrain_profile", sa.String),
        sa.column("category_norms_json", postgresql.JSONB),
        sa.column("severity_weights_json", postgresql.JSONB),
        sa.column("is_active", sa.Boolean),
        sa.column("is_default", sa.Boolean),
    )
    op.bulk_insert(
        meth_table,
        [{"id": uuid.uuid4(), **m} for m in DEFAULT_GAP_METHODOLOGIES],
    )

    # Seed Phase 7 RBAC permissions & role mappings
    conn = op.get_bind()
    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
        sa.column("module", sa.String),
    )
    perm_ids: dict[str, uuid.UUID] = {}
    for code, desc, module in PHASE7_PERMISSIONS:
        existing_id = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :c"), {"c": code}
        ).scalar_one_or_none()
        if existing_id is None:
            pid = uuid.uuid4()
            op.bulk_insert(
                perms_table, [{"id": pid, "code": code, "description": desc, "module": module}]
            )
            perm_ids[code] = pid
        else:
            perm_ids[code] = existing_id

    for role_name, perm_codes in PHASE7_ROLE_PERMS.items():
        role_id = conn.execute(
            sa.text("SELECT id FROM roles WHERE name = :r"), {"r": role_name}
        ).scalar_one_or_none()
        if role_id is None:
            continue
        for pcode in perm_codes:
            pid = perm_ids[pcode]
            exists = conn.execute(
                sa.text(
                    "SELECT 1 FROM role_permissions WHERE role_id = :rid AND permission_id = :pid"
                ),
                {"rid": role_id, "pid": pid},
            ).scalar_one_or_none()
            if exists is None:
                conn.execute(
                    sa.text(
                        "INSERT INTO role_permissions (role_id, permission_id) VALUES (:rid, :pid)"
                    ),
                    {"rid": role_id, "pid": pid},
                )


def downgrade() -> None:
    conn = op.get_bind()
    for code, _, _ in PHASE7_PERMISSIONS:
        pid = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :c"), {"c": code}
        ).scalar_one_or_none()
        if pid is not None:
            conn.execute(
                sa.text("DELETE FROM role_permissions WHERE permission_id = :pid"), {"pid": pid}
            )
            conn.execute(sa.text("DELETE FROM permissions WHERE id = :pid"), {"pid": pid})

    op.drop_table("regional_gap_summaries")
    op.drop_table("village_infrastructure_gaps")
    op.drop_table("gap_analysis_runs")
    op.drop_table("gap_methodology_versions")
