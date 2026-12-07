"""Phase 3: geographic entities, PostGIS spatial indexes, provenance sources, ingestion batches, and geo RBAC.

Revision ID: 0003_phase3_geographic_intelligence
Revises: 0002_phase2_auth_rbac
Create Date: 2026-12-03
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase3_geo_intel"
down_revision: str | Sequence[str] | None = "0002_phase2_auth_rbac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PHASE3_PERMISSIONS = [
    ("geo:read", "Explore administrative hierarchy, boundaries, and spatial layers", "geo"),
    ("geo:ingest", "Validate and import administrative geography and boundary datasets", "geo"),
]

PHASE3_ROLE_PERMS: dict[str, list[str]] = {
    "viewer": ["geo:read"],
    "field_surveyor": ["geo:read"],
    "block_planner": ["geo:read"],
    "district_planner": ["geo:read", "geo:ingest"],
    "state_admin": ["geo:read", "geo:ingest"],
    "super_admin": ["geo:read", "geo:ingest"],
}

SEED_DATA_SOURCES = [
    (
        "lgd_official",
        "Local Government Directory (LGD)",
        "official_lgd",
        "Ministry of Panchayati Raj, Government of India",
        "https://lgdirectory.gov.in/",
        "Government Open Data License - India (GODL)",
        "verified",
        "Authoritative Indian directory of States, Districts, Sub-Districts, Blocks, Gram Panchayats, and Villages keyed by LGD numeric string identifiers.",
        True,
    ),
    (
        "census_2011_shrug",
        "Census 2011 / SHRUG Harmonized Boundaries",
        "census_baseline",
        "Office of the Registrar General & Census Commissioner / Development Data Lab",
        "https://censusindia.gov.in/",
        "Open Government Data / Academic Research Attribution",
        "official_outdated",
        "Census 2011 administrative codes and harmonized village/sub-district polygon boundaries; requires LGD crosswalk due to post-2011 reorganizations.",
        True,
    ),
    (
        "gov_gis_boundary",
        "Official Government Administrative GIS Portal",
        "official_gis",
        "NIC / Bhuvan / State Remote Sensing Application Centre",
        "https://bhuvan.nrsc.gov.in/",
        "Government Open Data / Institutional License",
        "verified",
        "Authoritative state, district, block, or village vector boundary datasets supplied by national/state GIS portals or district administrations.",
        True,
    ),
    (
        "osm_reference",
        "OpenStreetMap Administrative Boundaries (Reference)",
        "supplementary_osm",
        "OpenStreetMap Contributors",
        "https://www.openstreetmap.org/",
        "ODbL 1.0",
        "estimated",
        "Supplementary community-contributed boundary geometries; never replaces official LGD identifiers.",
        False,
    ),
    (
        "user_upload",
        "Authorized Planner / Organization Dataset Upload",
        "user_upload",
        "Organization Administrator Upload",
        None,
        "Tenant Supplied",
        "user_submitted",
        "Geographic boundary or directory file uploaded through GramLens ingestion pipeline, pending official verification if unverified.",
        False,
    ),
    (
        "synthetic_test_fixture",
        "GramLens Synthetic Test Fixtures",
        "synthetic_fixture",
        "GramLens Automated QA Suite",
        None,
        "Internal Test Fixture",
        "synthetic_fixture",
        "Isolated non-production synthetic geographic shapes strictly for automated testing and verification (never real districts or villages).",
        False,
    ),
]


def upgrade() -> None:
    op.create_table(
        "data_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("authority_name", sa.String(length=160), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("license", sa.String(length=120), nullable=True),
        sa.Column("default_epistemic_tier", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_official", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_data_sources_code"),
    )
    op.create_index("ix_data_sources_code", "data_sources", ["code"])

    op.create_table(
        "geo_ingestion_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("uploaded_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("data_source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=32), nullable=False),
        sa.Column("file_checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_crs", sa.String(length=64), nullable=True),
        sa.Column("source_publication_date", sa.Date(), nullable=True),
        sa.Column("mode", sa.String(length=24), nullable=False, server_default="validate_only"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="validated"),
        sa.Column("epistemic_tier", sa.String(length=32), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("total_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invalid_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("missing_identifiers", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("missing_parents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invalid_geometries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("repaired_geometries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("imported_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_lower_quality", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["data_source_id"], ["data_sources.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_geo_ingestion_batches_organization_id", "geo_ingestion_batches", ["organization_id"])
    op.create_index("ix_geo_ingestion_batches_uploaded_by_user_id", "geo_ingestion_batches", ["uploaded_by_user_id"])
    op.create_index("ix_geo_ingestion_batches_data_source_id", "geo_ingestion_batches", ["data_source_id"])
    op.create_index("ix_geo_ingestion_batches_created_at", "geo_ingestion_batches", ["created_at"])

    op.create_table(
        "geo_ingestion_rejections",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("source_identifier", sa.String(length=128), nullable=True),
        sa.Column("official_name", sa.String(length=200), nullable=True),
        sa.Column("admin_level", sa.String(length=32), nullable=True),
        sa.Column("rejection_code", sa.String(length=64), nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=False),
        sa.Column("raw_properties", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["geo_ingestion_batches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_geo_ingestion_rejections_batch_id", "geo_ingestion_rejections", ["batch_id"])

    op.create_table(
        "geographic_entities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("admin_level", sa.String(length=32), nullable=False),
        sa.Column("local_level_label", sa.String(length=64), nullable=True),
        sa.Column("official_name", sa.String(length=200), nullable=False),
        sa.Column("normalized_name", sa.String(length=200), nullable=False),
        sa.Column("lgd_code", sa.String(length=32), nullable=True),
        sa.Column("lgd_status", sa.String(length=24), nullable=False, server_default="unavailable"),
        sa.Column("census_code", sa.String(length=32), nullable=True),
        sa.Column("external_source_code", sa.String(length=128), nullable=True),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("state_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("district_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("hierarchy_depth", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hierarchy_path", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("aliases_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("source_crs", sa.String(length=64), nullable=True),
        sa.Column(
            "boundary_geom",
            Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column(
            "boundary_simplified_geom",
            Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column(
            "source_raw_geom",
            Geometry(geometry_type="GEOMETRY", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column(
            "centroid_geom",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("area_sq_km", sa.Float(), nullable=True),
        sa.Column("area_source", sa.String(length=32), nullable=False, server_default="unavailable"),
        sa.Column("geometry_status", sa.String(length=24), nullable=False, server_default="missing"),
        sa.Column("geometry_repair_note", sa.Text(), nullable=True),
        sa.Column("data_source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ingestion_batch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_record_ref", sa.String(length=200), nullable=True),
        sa.Column("epistemic_tier", sa.String(length=32), nullable=False, server_default="unavailable"),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="unverified"),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("properties_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "admin_level IN ('country','state','district','sub_district','block','gram_panchayat','village')",
            name="ck_geographic_entities_admin_level",
        ),
        sa.CheckConstraint(
            "geometry_status IN ('valid','repaired','missing','invalid')",
            name="ck_geographic_entities_geometry_status",
        ),
        sa.CheckConstraint(
            "verification_status IN ('verified','unverified','conflicted')",
            name="ck_geographic_entities_verification_status",
        ),
        sa.CheckConstraint(
            "epistemic_tier IN ('verified','official_outdated','estimated','user_submitted','synthetic_fixture','unavailable')",
            name="ck_geographic_entities_epistemic_tier",
        ),
        sa.CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_geographic_entities_confidence_range",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_id"], ["geographic_entities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["state_id"], ["geographic_entities.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["district_id"], ["geographic_entities.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["data_source_id"], ["data_sources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ingestion_batch_id"], ["geo_ingestion_batches.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_geographic_entities_organization_id", "geographic_entities", ["organization_id"])
    op.create_index("ix_geographic_entities_admin_level", "geographic_entities", ["admin_level"])
    op.create_index("ix_geographic_entities_normalized_name", "geographic_entities", ["normalized_name"])
    op.create_index("ix_geographic_entities_lgd_code", "geographic_entities", ["lgd_code"])
    op.create_index("ix_geographic_entities_census_code", "geographic_entities", ["census_code"])
    op.create_index("ix_geographic_entities_parent_id", "geographic_entities", ["parent_id"])
    op.create_index("ix_geographic_entities_state_id", "geographic_entities", ["state_id"])
    op.create_index("ix_geographic_entities_district_id", "geographic_entities", ["district_id"])
    op.create_index("ix_geographic_entities_hierarchy_path", "geographic_entities", ["hierarchy_path"])
    op.create_index("ix_geographic_entities_data_source_id", "geographic_entities", ["data_source_id"])
    op.create_index("ix_geographic_entities_ingestion_batch_id", "geographic_entities", ["ingestion_batch_id"])
    op.create_index("ix_geographic_entities_verification_status", "geographic_entities", ["verification_status"])
    op.create_index("ix_geographic_entities_is_synthetic", "geographic_entities", ["is_synthetic"])
    op.create_index("ix_geographic_entities_is_active", "geographic_entities", ["is_active"])

    op.create_index("ix_geo_entities_boundary_gist", "geographic_entities", ["boundary_geom"], postgresql_using="gist")
    op.create_index("ix_geo_entities_boundary_simplified_gist", "geographic_entities", ["boundary_simplified_geom"], postgresql_using="gist")
    op.create_index("ix_geo_entities_centroid_gist", "geographic_entities", ["centroid_geom"], postgresql_using="gist")

    op.execute(
        """
        CREATE UNIQUE INDEX uq_geo_entities_scope_level_lgd
        ON geographic_entities (
            COALESCE(organization_id, '00000000-0000-0000-0000-000000000000'::uuid),
            is_synthetic,
            admin_level,
            lgd_code
        )
        WHERE lgd_code IS NOT NULL AND is_active = true;
        """
    )

    op.create_table(
        "geographic_aliases",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("alias_name", sa.String(length=200), nullable=False),
        sa.Column("normalized_alias", sa.String(length=200), nullable=False),
        sa.Column("alias_type", sa.String(length=32), nullable=False, server_default="spelling_variant"),
        sa.Column("source_name", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["entity_id"], ["geographic_entities.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entity_id", "normalized_alias", name="uq_geo_aliases_entity_norm"),
    )
    op.create_index("ix_geographic_aliases_entity_id", "geographic_aliases", ["entity_id"])
    op.create_index("ix_geographic_aliases_normalized_alias", "geographic_aliases", ["normalized_alias"])

    # Seed reference data sources
    ds_table = sa.table(
        "data_sources",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("source_type", sa.String),
        sa.column("authority_name", sa.String),
        sa.column("source_url", sa.String),
        sa.column("license", sa.String),
        sa.column("default_epistemic_tier", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_official", sa.Boolean),
    )
    op.bulk_insert(
        ds_table,
        [
            {
                "id": uuid.uuid4(),
                "code": code,
                "name": name,
                "source_type": source_type,
                "authority_name": authority,
                "source_url": url,
                "license": lic,
                "default_epistemic_tier": tier,
                "description": desc,
                "is_official": is_official,
            }
            for code, name, source_type, authority, url, lic, tier, desc, is_official in SEED_DATA_SOURCES
        ],
    )

    # Seed Phase 3 geo permissions into existing RBAC schema
    conn = op.get_bind()
    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
        sa.column("module", sa.String),
    )
    perm_ids: dict[str, uuid.UUID] = {}
    for code, desc, module in PHASE3_PERMISSIONS:
        existing_id = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if existing_id is None:
            pid = uuid.uuid4()
            op.bulk_insert(
                perms_table,
                [{"id": pid, "code": code, "description": desc, "module": module}],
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
    for role_name, perm_codes in PHASE3_ROLE_PERMS.items():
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
    for code, _, _ in PHASE3_PERMISSIONS:
        pid = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if pid is not None:
            conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id = :pid"), {"pid": pid})
            conn.execute(sa.text("DELETE FROM permissions WHERE id = :pid"), {"pid": pid})

    op.drop_table("geographic_aliases")
    op.execute("DROP INDEX IF EXISTS uq_geo_entities_scope_level_lgd;")
    op.drop_table("geographic_entities")
    op.drop_table("geo_ingestion_rejections")
    op.drop_table("geo_ingestion_batches")
    op.drop_table("data_sources")
