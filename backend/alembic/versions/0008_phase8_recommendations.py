"""Phase 8: development recommendations, counterfactual impact simulations & permissions.

Revision ID: 0008_phase8_recommendations
Revises: 0007_phase7_gaps
Create Date: 2026-12-04
"""

import uuid
from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.modules.recommendations.methodology_seed import DEFAULT_RECOMMENDATION_METHODOLOGIES

revision: str = "0008_phase8_recommendations"
down_revision: str | Sequence[str] | None = "0007_phase7_gaps"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PHASE8_PERMISSIONS = [
    (
        "recommendation:read",
        "View development recommendations, methodologies, cost breakdowns, and simulations",
        "recommendations",
    ),
    (
        "recommendation:generate",
        "Generate traceable development recommendation runs from gap detection runs",
        "recommendations",
    ),
    (
        "recommendation:methodology:manage",
        "Create and configure recommendation scoring weights and unit cost norm catalogs",
        "recommendations",
    ),
    (
        "simulation:run",
        "Create and compare counterfactual development impact simulation scenarios",
        "recommendations",
    ),
]

PHASE8_ROLE_PERMS: dict[str, list[str]] = {
    "viewer": ["recommendation:read"],
    "field_surveyor": ["recommendation:read"],
    "block_planner": ["recommendation:read", "recommendation:generate", "simulation:run"],
    "district_planner": [
        "recommendation:read",
        "recommendation:generate",
        "recommendation:methodology:manage",
        "simulation:run",
    ],
    "state_admin": [
        "recommendation:read",
        "recommendation:generate",
        "recommendation:methodology:manage",
        "simulation:run",
    ],
    "super_admin": [
        "recommendation:read",
        "recommendation:generate",
        "recommendation:methodology:manage",
        "simulation:run",
    ],
}


def upgrade() -> None:
    # 1. Recommendation Methodology Versions
    op.create_table(
        "recommendation_methodology_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "priority_weights_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "intervention_rules_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "cost_norms_json",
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
        sa.UniqueConstraint("version_code"),
    )
    op.create_index(
        "ix_rec_methodology_versions_code",
        "recommendation_methodology_versions",
        ["version_code"],
        unique=True,
    )

    # 2. Recommendation Runs
    op.create_table(
        "recommendation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("region_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("gap_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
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
        sa.ForeignKeyConstraint(["gap_run_id"], ["gap_analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"],
            ["recommendation_methodology_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["run_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rec_runs_org", "recommendation_runs", ["organization_id"])
    op.create_index("ix_rec_runs_reg", "recommendation_runs", ["region_entity_id"])
    op.create_index("ix_rec_runs_gap", "recommendation_runs", ["gap_run_id"])
    op.create_index("ix_rec_runs_syn", "recommendation_runs", ["is_synthetic"])
    op.create_index("ix_rec_runs_created", "recommendation_runs", ["created_at"])

    # 3. Development Recommendations
    op.create_table(
        "development_recommendations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_gap_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("village_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_category_code", sa.String(length=64), nullable=False),
        sa.Column("target_facility_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("eligibility_status", sa.String(length=32), nullable=False),
        sa.Column("intervention_category", sa.String(length=40), nullable=False),
        sa.Column("intervention_title", sa.String(length=220), nullable=False),
        sa.Column("mutual_exclusion_group_key", sa.String(length=140), nullable=False),
        sa.Column("priority_score", sa.Float(), nullable=True),
        sa.Column("priority_rank", sa.Integer(), nullable=True),
        sa.Column("priority_band", sa.String(length=24), nullable=False),
        sa.Column("expected_beneficiaries", sa.Integer(), nullable=True),
        sa.Column("target_capacity_delta", sa.Float(), nullable=True),
        sa.Column("capacity_unit", sa.String(length=64), nullable=True),
        sa.Column("estimated_travel_time_gain_min", sa.Float(), nullable=True),
        sa.Column("indicative_cost_inr", sa.Float(), nullable=True),
        sa.Column(
            "cost_status",
            sa.String(length=24),
            nullable=False,
            server_default="insufficient_data",
        ),
        sa.Column(
            "cost_breakdown_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "proposed_location_geom",
            geoalchemy2.types.Geometry(
                geometry_type="POINT",
                srid=4326,
                from_text="ST_GeomFromEWKT",
                name="geometry",
                spatial_index=False,
            ),
            nullable=True,
        ),
        sa.Column(
            "is_proposed_simulated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column(
            "confidence_tier", sa.String(length=24), nullable=False, server_default="insufficient"
        ),
        sa.Column("rationale_summary", sa.Text(), nullable=False),
        sa.Column(
            "traceability_json",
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
        sa.CheckConstraint(
            "eligibility_status IN ("
            "'confirmed_need','suspected_need','insufficient_evidence',"
            "'not_eligible','no_intervention_identified'"
            ")",
            name="ck_dev_rec_eligibility_status",
        ),
        sa.CheckConstraint(
            "intervention_category IN ("
            "'new_construction','facility_expansion','facility_rehabilitation',"
            "'operational_restoration','capacity_enhancement','coverage_improvement',"
            "'accessibility_improvement','other_intervention'"
            ")",
            name="ck_dev_rec_intervention_category",
        ),
        sa.CheckConstraint(
            "cost_status IN ('estimated','user_configured','insufficient_data')",
            name="ck_dev_rec_cost_status",
        ),
        sa.CheckConstraint(
            "priority_band IN ("
            "'critical_priority','high_priority','medium_priority',"
            "'low_priority','deferred_evidence','none'"
            ")",
            name="ck_dev_rec_priority_band",
        ),
        sa.CheckConstraint(
            "priority_score IS NULL OR (priority_score >= 0.0 AND priority_score <= 100.0)",
            name="ck_dev_rec_priority_bounds",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["recommendation_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_gap_id"], ["village_infrastructure_gaps.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["village_id"], ["geographic_entities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["category_id"], ["infrastructure_categories.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["target_facility_id"], ["facilities.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dev_recs_run", "development_recommendations", ["run_id"])
    op.create_index("ix_dev_recs_gap", "development_recommendations", ["source_gap_id"])
    op.create_index("ix_dev_recs_org", "development_recommendations", ["organization_id"])
    op.create_index("ix_dev_recs_village", "development_recommendations", ["village_id"])
    op.create_index("ix_dev_recs_category", "development_recommendations", ["category_id"])
    op.create_index(
        "ix_dev_recs_cat_code", "development_recommendations", ["facility_category_code"]
    )
    op.create_index("ix_dev_recs_elig", "development_recommendations", ["eligibility_status"])
    op.create_index("ix_dev_recs_int_cat", "development_recommendations", ["intervention_category"])
    op.create_index(
        "ix_dev_recs_mutex", "development_recommendations", ["mutual_exclusion_group_key"]
    )
    op.create_index("ix_dev_recs_prio", "development_recommendations", ["priority_score"])
    op.create_index("ix_dev_recs_cost_status", "development_recommendations", ["cost_status"])
    op.create_index("ix_dev_recs_syn", "development_recommendations", ["is_synthetic"])
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_dev_recs_proposed_geom "
        "ON development_recommendations USING gist (proposed_location_geom)"
    )

    # 4. Impact Simulation Scenarios
    op.create_table(
        "impact_simulation_scenarios",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recommendation_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("baseline_gap_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("baseline_accessibility_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "assumptions_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column(
            "summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["recommendation_run_id"], ["recommendation_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["baseline_gap_run_id"], ["gap_analysis_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["baseline_accessibility_run_id"],
            ["accessibility_analysis_runs.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sim_scenarios_org", "impact_simulation_scenarios", ["organization_id"])
    op.create_index(
        "ix_sim_scenarios_rec_run", "impact_simulation_scenarios", ["recommendation_run_id"]
    )
    op.create_index("ix_sim_scenarios_syn", "impact_simulation_scenarios", ["is_synthetic"])
    op.create_index("ix_sim_scenarios_created", "impact_simulation_scenarios", ["created_at"])

    # 5. Simulation Scenario Interventions
    op.create_table(
        "simulation_scenario_interventions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scenario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("recommendation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("custom_scale_factor", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("custom_cost_override_inr", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(
            ["scenario_id"], ["impact_simulation_scenarios.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["recommendation_id"], ["development_recommendations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sim_items_scenario", "simulation_scenario_interventions", ["scenario_id"])
    op.create_index("ix_sim_items_rec", "simulation_scenario_interventions", ["recommendation_id"])

    # 6. Simulation Village Outcomes
    op.create_table(
        "simulation_village_outcomes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scenario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("village_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_category_code", sa.String(length=64), nullable=False),
        sa.Column("baseline_gap_status", sa.String(length=32), nullable=False),
        sa.Column("simulated_gap_status", sa.String(length=32), nullable=False),
        sa.Column("baseline_severity_score", sa.Float(), nullable=True),
        sa.Column("simulated_severity_score", sa.Float(), nullable=True),
        sa.Column("severity_delta", sa.Float(), nullable=True),
        sa.Column("baseline_travel_time_min", sa.Float(), nullable=True),
        sa.Column("simulated_travel_time_min", sa.Float(), nullable=True),
        sa.Column("travel_time_delta_min", sa.Float(), nullable=True),
        sa.Column("baseline_capacity", sa.Float(), nullable=True),
        sa.Column("simulated_capacity", sa.Float(), nullable=True),
        sa.Column("capacity_delta", sa.Float(), nullable=True),
        sa.Column("baseline_unmet_demand", sa.Float(), nullable=True),
        sa.Column("simulated_unmet_demand", sa.Float(), nullable=True),
        sa.Column("unmet_demand_delta", sa.Float(), nullable=True),
        sa.Column("population_newly_served", sa.Integer(), nullable=True),
        sa.Column("coverage_delta_pct", sa.Float(), nullable=True),
        sa.Column("sensitivity_low_pct", sa.Float(), nullable=True),
        sa.Column("sensitivity_high_pct", sa.Float(), nullable=True),
        sa.Column(
            "explainability_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.ForeignKeyConstraint(
            ["scenario_id"], ["impact_simulation_scenarios.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["village_id"], ["geographic_entities.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sim_outcomes_scenario", "simulation_village_outcomes", ["scenario_id"])
    op.create_index("ix_sim_outcomes_village", "simulation_village_outcomes", ["village_id"])
    op.create_index(
        "ix_sim_outcomes_cat", "simulation_village_outcomes", ["facility_category_code"]
    )
    op.create_index("ix_sim_outcomes_syn", "simulation_village_outcomes", ["is_synthetic"])

    # Seed baseline methodology version
    meth_table = sa.table(
        "recommendation_methodology_versions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("version_code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("priority_weights_json", postgresql.JSONB),
        sa.column("intervention_rules_json", postgresql.JSONB),
        sa.column("cost_norms_json", postgresql.JSONB),
        sa.column("is_active", sa.Boolean),
        sa.column("is_default", sa.Boolean),
    )
    op.bulk_insert(
        meth_table,
        [{"id": uuid.uuid4(), **m} for m in DEFAULT_RECOMMENDATION_METHODOLOGIES],
    )

    # Seed Phase 8 RBAC permissions & role mappings
    conn = op.get_bind()
    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
        sa.column("module", sa.String),
    )
    perm_ids: dict[str, uuid.UUID] = {}
    for code, desc, module in PHASE8_PERMISSIONS:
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

    for role_name, perm_codes in PHASE8_ROLE_PERMS.items():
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
    for code, _, _ in PHASE8_PERMISSIONS:
        pid = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :c"), {"c": code}
        ).scalar_one_or_none()
        if pid is not None:
            conn.execute(
                sa.text("DELETE FROM role_permissions WHERE permission_id = :pid"), {"pid": pid}
            )
            conn.execute(sa.text("DELETE FROM permissions WHERE id = :pid"), {"pid": pid})

    op.drop_table("simulation_village_outcomes")
    op.drop_table("simulation_scenario_interventions")
    op.drop_table("impact_simulation_scenarios")
    op.drop_table("development_recommendations")
    op.drop_table("recommendation_runs")
    op.drop_table("recommendation_methodology_versions")
