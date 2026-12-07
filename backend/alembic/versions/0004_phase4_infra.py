"""Phase 4: infrastructure taxonomy, facilities, capacity, coverage, provenance, history, ingestion, and RBAC.

Revision ID: 0004_phase4_infra
Revises: 0003_phase3_geo_intel
Create Date: 2026-12-03
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

from app.modules.infrastructure.taxonomy_seed import TAXONOMY_SEED

revision: str = "0004_phase4_infra"
down_revision: str | Sequence[str] | None = "0003_phase3_geo_intel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PHASE4_PERMISSIONS = [
    ("infra:read", "View infrastructure taxonomy, facilities, provenance, and summaries", "infra"),
    ("infra:create", "Manually create public-service facility records", "infra"),
    ("infra:update", "Update facility status, physical condition, capacity, and coverage", "infra"),
    ("infra:verify", "Verify, reject, or resolve conflicting facility observations", "infra"),
    ("infra:taxonomy:manage", "Create and manage custom infrastructure categories and types", "infra"),
    ("infra:ingest:upload", "Upload and validate infrastructure datasets (CSV, XLSX, GeoJSON)", "infra"),
    ("infra:ingest:commit", "Commit validated infrastructure dataset imports", "infra"),
]

PHASE4_ROLE_PERMS: dict[str, list[str]] = {
    "viewer": ["infra:read"],
    "field_surveyor": ["infra:read", "infra:create", "infra:update"],
    "block_planner": ["infra:read", "infra:create", "infra:update", "infra:verify"],
    "district_planner": [
        "infra:read",
        "infra:create",
        "infra:update",
        "infra:verify",
        "infra:ingest:upload",
        "infra:ingest:commit",
    ],
    "state_admin": [code for code, _, _ in PHASE4_PERMISSIONS],
    "super_admin": [code for code, _, _ in PHASE4_PERMISSIONS],
}


def upgrade() -> None:
    op.create_table(
        "infrastructure_categories",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("icon_key", sa.String(length=48), nullable=False, server_default="layers"),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column(
            "attribute_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "capacity_metrics_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_infrastructure_categories_code"),
    )
    op.create_index("ix_infrastructure_categories_code", "infrastructure_categories", ["code"])
    op.create_index("ix_infrastructure_categories_is_active", "infrastructure_categories", ["is_active"])

    op.create_table(
        "infrastructure_facility_types",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("extra_attribute_schema", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["category_id"], ["infrastructure_categories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("category_id", "code", name="uq_infra_type_category_code"),
    )
    op.create_index("ix_infrastructure_facility_types_category_id", "infrastructure_facility_types", ["category_id"])
    op.create_index("ix_infrastructure_facility_types_code", "infrastructure_facility_types", ["code"])
    op.create_index("ix_infrastructure_facility_types_is_active", "infrastructure_facility_types", ["is_active"])

    op.create_table(
        "infra_ingestion_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("uploaded_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("committed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=24), nullable=False),
        sa.Column("file_checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("source_organization", sa.String(length=200), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("collection_date", sa.Date(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("epistemic_classification", sa.String(length=40), nullable=False, server_default="user_submitted"),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="validated"),
        sa.Column("column_mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("total_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invalid_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("conflict_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("imported_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_protected_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("preview_rows_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("staged_records_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["committed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_infra_ingestion_batches_organization_id", "infra_ingestion_batches", ["organization_id"])
    op.create_index("ix_infra_ingestion_batches_uploaded_by_user_id", "infra_ingestion_batches", ["uploaded_by_user_id"])
    op.create_index("ix_infra_ingestion_batches_file_checksum_sha256", "infra_ingestion_batches", ["file_checksum_sha256"])
    op.create_index("ix_infra_ingestion_batches_idempotency_key", "infra_ingestion_batches", ["idempotency_key"])
    op.create_index("ix_infra_ingestion_batches_created_at", "infra_ingestion_batches", ["created_at"])

    op.create_table(
        "infra_ingestion_rejections",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("external_identifier", sa.String(length=128), nullable=True),
        sa.Column("facility_name", sa.String(length=240), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=False),
        sa.Column("error_reason", sa.Text(), nullable=False),
        sa.Column("raw_row_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["infra_ingestion_batches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_infra_ingestion_rejections_batch_id", "infra_ingestion_rejections", ["batch_id"])

    op.create_table(
        "facilities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("geographic_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_type_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_name", sa.String(length=240), nullable=False),
        sa.Column("normalized_name", sa.String(length=240), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column(
            "location_geom",
            Geometry(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=True,
        ),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("ownership_type", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("managing_authority", sa.String(length=160), nullable=True),
        sa.Column("establishment_year", sa.Integer(), nullable=True),
        sa.Column("external_identifier", sa.String(length=128), nullable=True),
        sa.Column("facility_reference_code", sa.String(length=128), nullable=True),
        sa.Column("operational_status", sa.String(length=40), nullable=False, server_default="unknown"),
        sa.Column("operational_notes", sa.Text(), nullable=True),
        sa.Column("operational_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("physical_condition", sa.String(length=24), nullable=False, server_default="not_assessed"),
        sa.Column("condition_notes", sa.Text(), nullable=True),
        sa.Column("condition_assessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attributes_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="unverified"),
        sa.Column("epistemic_classification", sa.String(length=40), nullable=False, server_default="user_submitted"),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("data_quality_status", sa.String(length=24), nullable=False, server_default="partial"),
        sa.Column("data_quality_issues", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("deactivation_reason", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "ownership_type IN ('government','private','community','ppp','ngo','unknown')",
            name="ck_facilities_ownership_type",
        ),
        sa.CheckConstraint(
            "operational_status IN ("
            "'operational','partially_operational','temporarily_non_operational',"
            "'permanently_closed','under_construction','unknown'"
            ")",
            name="ck_facilities_operational_status",
        ),
        sa.CheckConstraint(
            "physical_condition IN ('good','fair','poor','critical','not_assessed')",
            name="ck_facilities_physical_condition",
        ),
        sa.CheckConstraint(
            "verification_status IN ('verified','pending_verification','unverified','rejected','outdated')",
            name="ck_facilities_verification_status",
        ),
        sa.CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_unverified_recent','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_facilities_epistemic_classification",
        ),
        sa.CheckConstraint(
            "establishment_year IS NULL OR (establishment_year >= 1800 AND establishment_year <= 2100)",
            name="ck_facilities_establishment_year",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["geographic_entity_id"], ["geographic_entities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["category_id"], ["infrastructure_categories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["facility_type_id"], ["infrastructure_facility_types.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["last_verified_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_facilities_organization_id", "facilities", ["organization_id"])
    op.create_index("ix_facilities_geographic_entity_id", "facilities", ["geographic_entity_id"])
    op.create_index("ix_facilities_category_id", "facilities", ["category_id"])
    op.create_index("ix_facilities_facility_type_id", "facilities", ["facility_type_id"])
    op.create_index("ix_facilities_normalized_name", "facilities", ["normalized_name"])
    op.create_index("ix_facilities_external_identifier", "facilities", ["external_identifier"])
    op.create_index("ix_facilities_operational_status", "facilities", ["operational_status"])
    op.create_index("ix_facilities_physical_condition", "facilities", ["physical_condition"])
    op.create_index("ix_facilities_verification_status", "facilities", ["verification_status"])
    op.create_index("ix_facilities_epistemic_classification", "facilities", ["epistemic_classification"])
    op.create_index("ix_facilities_data_quality_status", "facilities", ["data_quality_status"])
    op.create_index("ix_facilities_is_synthetic", "facilities", ["is_synthetic"])
    op.create_index("ix_facilities_is_active", "facilities", ["is_active"])
    op.create_index("ix_facilities_location_gist", "facilities", ["location_geom"], postgresql_using="gist")

    op.execute(
        """
        CREATE UNIQUE INDEX uq_facilities_scope_ext_id
        ON facilities (
            COALESCE(organization_id, '00000000-0000-0000-0000-000000000000'::uuid),
            is_synthetic,
            external_identifier
        )
        WHERE external_identifier IS NOT NULL AND is_active = true;
        """
    )

    op.create_table(
        "facility_provenance_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("source_name", sa.String(length=200), nullable=False),
        sa.Column("source_organization", sa.String(length=200), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("collection_date", sa.Date(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("last_verification_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingestion_method", sa.String(length=32), nullable=False, server_default="manual_entry"),
        sa.Column("external_identifier", sa.String(length=128), nullable=True),
        sa.Column("supporting_document_ref", sa.String(length=255), nullable=True),
        sa.Column("source_checksum", sa.String(length=128), nullable=True),
        sa.Column("import_batch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("epistemic_classification", sa.String(length=40), nullable=False, server_default="user_submitted"),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="pending_verification"),
        sa.Column("is_conflicting", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("conflict_notes", sa.Text(), nullable=True),
        sa.Column("observed_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "source_type IN ("
            "'government_dataset','government_report','official_registry',"
            "'census_dataset','field_survey','authorized_submission','other_documented'"
            ")",
            name="ck_facility_provenance_source_type",
        ),
        sa.CheckConstraint(
            "epistemic_classification IN ("
            "'official_verified','official_unverified_recent','field_surveyed',"
            "'user_submitted','estimated','unavailable'"
            ")",
            name="ck_facility_provenance_epistemic",
        ),
        sa.CheckConstraint(
            "verification_status IN ('verified','pending_verification','unverified','rejected','outdated')",
            name="ck_facility_provenance_verification",
        ),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["import_batch_id"], ["infra_ingestion_batches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_facility_provenance_records_facility_id", "facility_provenance_records", ["facility_id"])
    op.create_index("ix_facility_provenance_records_organization_id", "facility_provenance_records", ["organization_id"])
    op.create_index("ix_facility_provenance_records_import_batch_id", "facility_provenance_records", ["import_batch_id"])
    op.create_index("ix_facility_provenance_records_verification_status", "facility_provenance_records", ["verification_status"])
    op.create_index("ix_facility_provenance_records_is_conflicting", "facility_provenance_records", ["is_conflicting"])
    op.create_index("ix_facility_provenance_records_created_at", "facility_provenance_records", ["created_at"])

    op.create_table(
        "facility_capacity_metrics",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("metric_key", sa.String(length=64), nullable=False),
        sa.Column("metric_label", sa.String(length=120), nullable=False),
        sa.Column("numeric_value", sa.Float(), nullable=True),
        sa.Column("text_value", sa.String(length=200), nullable=True),
        sa.Column("unit", sa.String(length=48), nullable=True),
        sa.Column("measurement_date", sa.Date(), nullable=True),
        sa.Column("provenance_record_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["provenance_record_id"], ["facility_provenance_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("facility_id", "metric_key", name="uq_facility_capacity_metric_key"),
    )
    op.create_index("ix_facility_capacity_metrics_facility_id", "facility_capacity_metrics", ["facility_id"])

    op.create_table(
        "facility_service_coverages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("households_served", sa.Integer(), nullable=True),
        sa.Column("population_served", sa.Integer(), nullable=True),
        sa.Column("villages_served_count", sa.Integer(), nullable=True),
        sa.Column("served_geographic_entity_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("coverage_description", sa.Text(), nullable=True),
        sa.Column("service_area_sq_km", sa.Float(), nullable=True),
        sa.Column("coverage_basis", sa.String(length=24), nullable=False, server_default="reported"),
        sa.Column("source_name", sa.String(length=160), nullable=True),
        sa.Column("measurement_date", sa.Date(), nullable=True),
        sa.Column("provenance_record_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["provenance_record_id"], ["facility_provenance_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_facility_service_coverages_facility_id", "facility_service_coverages", ["facility_id"])

    op.create_table(
        "facility_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("facility_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("change_type", sa.String(length=40), nullable=False),
        sa.Column("previous_values", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("new_values", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("provenance_record_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["provenance_record_id"], ["facility_provenance_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_facility_history_facility_id", "facility_history", ["facility_id"])
    op.create_index("ix_facility_history_change_type", "facility_history", ["change_type"])
    op.create_index("ix_facility_history_changed_at", "facility_history", ["changed_at"])

    # Seed 10 core infrastructure categories & facility types
    cat_table = sa.table(
        "infrastructure_categories",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("icon_key", sa.String),
        sa.column("display_order", sa.Integer),
        sa.column("attribute_schema", postgresql.JSONB),
        sa.column("capacity_metrics_schema", postgresql.JSONB),
        sa.column("is_system", sa.Boolean),
        sa.column("is_active", sa.Boolean),
    )
    type_table = sa.table(
        "infrastructure_facility_types",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("category_id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_system", sa.Boolean),
        sa.column("is_active", sa.Boolean),
    )

    cat_rows = []
    type_rows = []
    for cat in TAXONOMY_SEED:
        cat_id = uuid.uuid4()
        cat_rows.append(
            {
                "id": cat_id,
                "code": cat["code"],
                "name": cat["name"],
                "description": cat["description"],
                "icon_key": cat["icon_key"],
                "display_order": cat["display_order"],
                "attribute_schema": cat["attribute_schema"],
                "capacity_metrics_schema": cat["capacity_metrics_schema"],
                "is_system": True,
                "is_active": True,
            }
        )
        for type_code, type_name in cat["types"]:
            type_rows.append(
                {
                    "id": uuid.uuid4(),
                    "category_id": cat_id,
                    "code": type_code,
                    "name": type_name,
                    "description": f"{type_name} under {cat['name']}.",
                    "is_system": True,
                    "is_active": True,
                }
            )
    op.bulk_insert(cat_table, cat_rows)
    op.bulk_insert(type_table, type_rows)

    # Seed Phase 4 granular RBAC permissions
    conn = op.get_bind()
    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
        sa.column("module", sa.String),
    )
    perm_ids: dict[str, uuid.UUID] = {}
    for code, desc, module in PHASE4_PERMISSIONS:
        existing_id = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if existing_id is None:
            pid = uuid.uuid4()
            op.bulk_insert(perms_table, [{"id": pid, "code": code, "description": desc, "module": module}])
            perm_ids[code] = pid
        else:
            perm_ids[code] = existing_id

    rp_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )
    rp_rows = []
    for role_name, perm_codes in PHASE4_ROLE_PERMS.items():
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
    for code, _, _ in PHASE4_PERMISSIONS:
        pid = conn.execute(
            sa.text("SELECT id FROM permissions WHERE code = :code"), {"code": code}
        ).scalar_one_or_none()
        if pid is not None:
            conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id = :pid"), {"pid": pid})
            conn.execute(sa.text("DELETE FROM permissions WHERE id = :pid"), {"pid": pid})

    op.drop_table("facility_history")
    op.drop_table("facility_service_coverages")
    op.drop_table("facility_capacity_metrics")
    op.drop_table("facility_provenance_records")
    op.execute("DROP INDEX IF EXISTS uq_facilities_scope_ext_id;")
    op.drop_table("facilities")
    op.drop_table("infra_ingestion_rejections")
    op.drop_table("infra_ingestion_batches")
    op.drop_table("infrastructure_facility_types")
    op.drop_table("infrastructure_categories")
