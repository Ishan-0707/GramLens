"""Phase 6: road networks, topology, accessibility analysis, service areas & dev local OIDC.

Revision ID: 0006_phase6_accessibility
Revises: 0005_phase5_assessment
Create Date: 2026-12-04
"""

import uuid
from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.modules.accessibility.methodology_seed import DEFAULT_ACCESSIBILITY_METHODOLOGY

revision: str = "0006_phase6_accessibility"
down_revision: str | Sequence[str] | None = "0005_phase5_assessment"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PHASE6_PERMISSIONS = [
    (
        "accessibility:read",
        "View road networks, topology reports, routes, service areas, and accessibility runs",
        "accessibility",
    ),
    (
        "accessibility:analyze",
        "Calculate routes, travel times, service areas, and village accessibility runs",
        "accessibility",
    ),
    (
        "accessibility:network:manage",
        "Upload, validate, and manage road network datasets and topology",
        "accessibility",
    ),
    (
        "accessibility:methodology:manage",
        "Create and manage accessibility methodology versions, speed assumptions, and thresholds",
        "accessibility",
    ),
]

PHASE6_ROLE_PERMS: dict[str, list[str]] = {
    "viewer": ["accessibility:read"],
    "field_surveyor": ["accessibility:read", "accessibility:analyze"],
    "block_planner": ["accessibility:read", "accessibility:analyze"],
    "district_planner": [
        "accessibility:read",
        "accessibility:analyze",
        "accessibility:network:manage",
    ],
    "state_admin": [
        "accessibility:read",
        "accessibility:analyze",
        "accessibility:network:manage",
        "accessibility:methodology:manage",
    ],
    "super_admin": [
        "accessibility:read",
        "accessibility:analyze",
        "accessibility:network:manage",
        "accessibility:methodology:manage",
    ],
}


def upgrade() -> None:
    # 1. Local dev-only identity table (unused in staging/prod; preserves Supabase Auth boundary)
    op.create_table(
        "dev_local_identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("supabase_sub", sa.String(length=128), nullable=False),
        sa.Column("password_salt", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=256), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("supabase_sub"),
    )
    op.create_index("ix_dev_local_identities_email", "dev_local_identities", ["email"])

    # 2. Road Network Datasets
    op.create_table(
        "road_network_datasets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("region_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("dataset_code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("version_label", sa.String(length=64), nullable=False, server_default="v1"),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=48), nullable=False, server_default="osm"),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column(
            "license_info",
            sa.String(length=200),
            nullable=False,
            server_default="Attribution required",
        ),
        sa.Column("source_crs", sa.String(length=64), nullable=False, server_default="EPSG:4326"),
        sa.Column("snap_tolerance_meters", sa.Float(), nullable=False, server_default="25.0"),
        sa.Column(
            "epistemic_classification",
            sa.String(length=40),
            nullable=False,
            server_default="field_surveyed",
        ),
        sa.Column(
            "topology_status", sa.String(length=32), nullable=False, server_default="pending"
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_type IN ("
            "'pmgsy_geosadak','osm','state_pwd','merged','synthetic_test_fixture'"
            ")",
            name="ck_road_dataset_source_type",
        ),
        sa.CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_outdated','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_road_dataset_epistemic",
        ),
        sa.CheckConstraint(
            "topology_status IN ('pending','validated','issues_detected','failed')",
            name="ck_road_dataset_topology",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["region_entity_id"], ["geographic_entities.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_road_network_datasets_org", "road_network_datasets", ["organization_id"])
    op.create_index("ix_road_network_datasets_code", "road_network_datasets", ["dataset_code"])
    op.create_index("ix_road_network_datasets_synth", "road_network_datasets", ["is_synthetic"])

    # 3. Road Junctions
    op.create_table(
        "road_junctions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("junction_key", sa.String(length=64), nullable=False),
        sa.Column(
            "geom",
            geoalchemy2.types.Geometry(
                geometry_type="POINT", srid=4326, from_text="ST_GeomFromEWKT", name="geometry"
            ),
            nullable=False,
        ),
        sa.Column("component_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("degree", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_isolated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("snap_count", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["road_network_datasets.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_id", "junction_key", name="uq_road_junction_dataset_key"),
    )
    op.create_index("ix_road_junctions_dataset", "road_junctions", ["dataset_id"])
    op.create_index("ix_road_junctions_comp", "road_junctions", ["component_id"])
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_road_junctions_geom ON road_junctions USING gist (geom)"
    )

    # 4. Road Segments
    op.create_table(
        "road_segments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("external_segment_id", sa.String(length=120), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=True),
        sa.Column("road_class", sa.String(length=24), nullable=False, server_default="vr"),
        sa.Column("surface_type", sa.String(length=24), nullable=False, server_default="unknown"),
        sa.Column(
            "physical_condition",
            sa.String(length=24),
            nullable=False,
            server_default="not_assessed",
        ),
        sa.Column("width_m", sa.Float(), nullable=True),
        sa.Column("length_m", sa.Float(), nullable=False),
        sa.Column("one_way", sa.String(length=16), nullable=False, server_default="bidirectional"),
        sa.Column(
            "has_bridge_or_culvert", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "seasonal_restricted", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("monsoon_passable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "allowed_modes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "restrictions_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("source_junction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_junction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("component_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("source_license", sa.String(length=200), nullable=False, server_default=""),
        sa.Column(
            "epistemic_classification",
            sa.String(length=40),
            nullable=False,
            server_default="field_surveyed",
        ),
        sa.Column(
            "is_valid_topology", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("validation_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "geom",
            geoalchemy2.types.Geometry(
                geometry_type="LINESTRING", srid=4326, from_text="ST_GeomFromEWKT", name="geometry"
            ),
            nullable=False,
        ),
        sa.Column(
            "raw_properties_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.CheckConstraint(
            "road_class IN ('nh','sh','mdr','odr','vr','track','footpath','unknown')",
            name="ck_road_seg_class",
        ),
        sa.CheckConstraint(
            "surface_type IN ('paved','gravel','unpaved','earthen','unknown')",
            name="ck_road_seg_surface",
        ),
        sa.CheckConstraint(
            "physical_condition IN ('good','fair','poor','critical','not_assessed')",
            name="ck_road_seg_condition",
        ),
        sa.CheckConstraint(
            "one_way IN ('bidirectional','forward','reverse')",
            name="ck_road_seg_one_way",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["road_network_datasets.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_junction_id"], ["road_junctions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_junction_id"], ["road_junctions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_road_segments_dataset", "road_segments", ["dataset_id"])
    op.create_index("ix_road_segments_src", "road_segments", ["source_junction_id"])
    op.create_index("ix_road_segments_tgt", "road_segments", ["target_junction_id"])
    op.create_index("ix_road_segments_comp", "road_segments", ["component_id"])
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_road_segments_geom ON road_segments USING gist (geom)"
    )

    # 5. Network Topology Reports
    op.create_table(
        "network_topology_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("total_segments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_segments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_segments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_segments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapped_endpoints", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("junction_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("connected_components_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("largest_component_segments", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("isolated_segments_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("connectivity_ratio_pct", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column(
            "rejections_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "notes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("generated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["road_network_datasets.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["generated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_network_topology_reports_dataset", "network_topology_reports", ["dataset_id"]
    )

    # 6. Accessibility Methodology Versions
    op.create_table(
        "accessibility_methodology_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_code", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("travel_modes_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "category_thresholds_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("e2sfca_config_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id",], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_code"),
    )
    op.create_index(
        "ix_acc_methodology_version_code",
        "accessibility_methodology_versions",
        ["version_code"],
    )

    # 7. Accessibility Analysis Runs
    op.create_table(
        "accessibility_analysis_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("region_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("methodology_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("travel_mode", sa.String(length=24), nullable=False, server_default="motorized"),
        sa.Column("season_mode", sa.String(length=24), nullable=False, server_default="dry"),
        sa.Column("facility_category_code", sa.String(length=64), nullable=True),
        sa.Column("threshold_minutes", sa.Float(), nullable=True),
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
        sa.CheckConstraint(
            "travel_mode IN ('walking','cycling','motorized')",
            name="ck_acc_run_mode",
        ),
        sa.CheckConstraint("season_mode IN ('dry','monsoon')", name="ck_acc_run_season"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["region_entity_id"], ["geographic_entities.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["road_network_datasets.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["methodology_version_id"],
            ["accessibility_methodology_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["run_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_acc_runs_org", "accessibility_analysis_runs", ["organization_id"])
    op.create_index("ix_acc_runs_created", "accessibility_analysis_runs", ["created_at"])

    # 8. Village Accessibility Results
    op.create_table(
        "village_accessibility_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("village_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_category_code", sa.String(length=64), nullable=False),
        sa.Column("nearest_facility_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("straight_line_distance_m", sa.Float(), nullable=True),
        sa.Column("network_distance_m", sa.Float(), nullable=True),
        sa.Column("estimated_travel_time_min", sa.Float(), nullable=True),
        sa.Column("assumed_speed_kmh", sa.Float(), nullable=True),
        sa.Column("origin_snap_distance_m", sa.Float(), nullable=True),
        sa.Column("dest_snap_distance_m", sa.Float(), nullable=True),
        sa.Column("route_available", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "route_geom",
            geoalchemy2.types.Geometry(
                geometry_type="LINESTRING", srid=4326, from_text="ST_GeomFromEWKT", name="geometry"
            ),
            nullable=True,
        ),
        sa.Column("e2sfca_score", sa.Float(), nullable=True),
        sa.Column(
            "e2sfca_state", sa.String(length=32), nullable=False, server_default="insufficient_data"
        ),
        sa.Column("population_total", sa.Integer(), nullable=True),
        sa.Column("population_reference_year", sa.Integer(), nullable=True),
        sa.Column(
            "facility_capacity_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("confidence_tier", sa.String(length=24), nullable=False, server_default="low"),
        sa.Column(
            "limitations_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "explainability_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "calculated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ("
            "'calculated','insufficient_data','outdated_input',"
            "'unverified_network','disconnected','not_applicable'"
            ")",
            name="ck_village_acc_state",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["accessibility_analysis_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["village_id"], ["geographic_entities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["nearest_facility_id"], ["facilities.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_village_acc_run", "village_accessibility_results", ["run_id"])
    op.create_index("ix_village_acc_village", "village_accessibility_results", ["village_id"])
    op.create_index(
        "ix_village_acc_cat", "village_accessibility_results", ["facility_category_code"]
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_village_acc_route_geom "
        "ON village_accessibility_results USING gist (route_geom)"
    )

    # 9. Facility Service Areas
    op.create_table(
        "facility_service_areas",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("facility_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_category_code", sa.String(length=64), nullable=False),
        sa.Column("travel_mode", sa.String(length=24), nullable=False),
        sa.Column("season_mode", sa.String(length=24), nullable=False),
        sa.Column("threshold_minutes", sa.Float(), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("covered_villages_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("uncovered_villages_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("disconnected_villages_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("covered_population", sa.Integer(), nullable=True),
        sa.Column("area_sq_km", sa.Float(), nullable=True),
        sa.Column(
            "covered_village_ids_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "service_area_geom",
            geoalchemy2.types.Geometry(
                geometry_type="MULTIPOLYGON",
                srid=4326,
                from_text="ST_GeomFromEWKT",
                name="geometry",
            ),
            nullable=True,
        ),
        sa.Column(
            "limitations_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "explainability_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "state IN ("
            "'calculated','insufficient_data','outdated_input',"
            "'unverified_network','disconnected','not_applicable'"
            ")",
            name="ck_service_area_state",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["accessibility_analysis_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_service_area_run", "facility_service_areas", ["run_id"])
    op.create_index("ix_service_area_fac", "facility_service_areas", ["facility_id"])
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_service_area_geom "
        "ON facility_service_areas USING gist (service_area_geom)"
    )

    # Seed v1.0-phase6 methodology
    meth_table = sa.table(
        "accessibility_methodology_versions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("version_code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("travel_modes_json", postgresql.JSONB),
        sa.column("category_thresholds_json", postgresql.JSONB),
        sa.column("e2sfca_config_json", postgresql.JSONB),
        sa.column("is_active", sa.Boolean),
        sa.column("is_default", sa.Boolean),
    )
    op.bulk_insert(
        meth_table,
        [
            {
                "id": uuid.uuid4(),
                "version_code": DEFAULT_ACCESSIBILITY_METHODOLOGY["version_code"],
                "name": DEFAULT_ACCESSIBILITY_METHODOLOGY["name"],
                "description": DEFAULT_ACCESSIBILITY_METHODOLOGY["description"],
                "travel_modes_json": DEFAULT_ACCESSIBILITY_METHODOLOGY["travel_modes_json"],
                "category_thresholds_json": DEFAULT_ACCESSIBILITY_METHODOLOGY[
                    "category_thresholds_json"
                ],
                "e2sfca_config_json": DEFAULT_ACCESSIBILITY_METHODOLOGY["e2sfca_config_json"],
                "is_active": True,
                "is_default": True,
            }
        ],
    )

    # Seed Phase 6 permissions
    conn = op.get_bind()
    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
        sa.column("module", sa.String),
    )
    perm_ids: dict[str, uuid.UUID] = {}
    for code, desc, module in PHASE6_PERMISSIONS:
        existing_id = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if existing_id is None:
            pid = uuid.uuid4()
            op.bulk_insert(
                perms_table, [{"id": pid, "code": code, "description": desc, "module": module}]
            )
            perm_ids[code] = pid
        else:
            perm_ids[code] = existing_id

    rp_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )
    rp_rows = []
    for role_name, perm_codes in PHASE6_ROLE_PERMS.items():
        role_id = conn.execute(
            sa.text("SELECT id FROM roles WHERE name = :name"), {"name": role_name}
        ).scalar_one_or_none()
        if role_id is not None:
            for pcode in perm_codes:
                rp_rows.append({"role_id": role_id, "permission_id": perm_ids[pcode]})
    if rp_rows:
        op.bulk_insert(rp_table, rp_rows)


def downgrade() -> None:
    conn = op.get_bind()
    for code, _, _ in PHASE6_PERMISSIONS:
        pid = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if pid is not None:
            conn.execute(
                sa.text("DELETE FROM role_permissions WHERE permission_id = :pid"), {"pid": pid}
            )
            conn.execute(sa.text("DELETE FROM permissions WHERE id = :pid"), {"pid": pid})

    op.drop_table("facility_service_areas")
    op.drop_table("village_accessibility_results")
    op.drop_table("accessibility_analysis_runs")
    op.drop_table("accessibility_methodology_versions")
    op.drop_table("network_topology_reports")
    op.drop_table("road_segments")
    op.drop_table("road_junctions")
    op.drop_table("road_network_datasets")
    op.drop_table("dev_local_identities")
