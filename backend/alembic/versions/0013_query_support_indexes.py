"""Add indexes justified by current query and foreign-key access patterns.

Revision ID: 0013_query_indexes
Revises: 0012_shared_rate_limits
Create Date: 2026-12-06
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013_query_indexes"
down_revision: str | Sequence[str] | None = "0012_shared_rate_limits"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES: tuple[tuple[str, str, str], ...] = (
    (
        "ix_accessibility_analysis_runs_is_synthetic",
        "accessibility_analysis_runs",
        "is_synthetic",
    ),
    (
        "ix_accessibility_analysis_runs_dataset_id",
        "accessibility_analysis_runs",
        "dataset_id",
    ),
    (
        "ix_accessibility_analysis_runs_region_entity_id",
        "accessibility_analysis_runs",
        "region_entity_id",
    ),
    (
        "ix_assessment_metric_calculations_assessment_run_id",
        "assessment_metric_calculations",
        "assessment_run_id",
    ),
    ("ix_assessment_templates_category_id", "assessment_templates", "category_id"),
    (
        "ix_assessment_templates_methodology_version_id",
        "assessment_templates",
        "methodology_version_id",
    ),
    ("ix_assessment_templates_is_active", "assessment_templates", "is_active"),
    (
        "ix_development_recommendations_priority_band",
        "development_recommendations",
        "priority_band",
    ),
    (
        "ix_development_recommendations_target_facility_id",
        "development_recommendations",
        "target_facility_id",
    ),
    ("ix_facility_assessments_organization_id", "facility_assessments", "organization_id"),
    ("ix_facility_assessments_is_synthetic", "facility_assessments", "is_synthetic"),
    ("ix_facility_service_areas_organization_id", "facility_service_areas", "organization_id"),
    (
        "ix_impact_simulation_scenarios_baseline_gap_run_id",
        "impact_simulation_scenarios",
        "baseline_gap_run_id",
    ),
    ("ix_network_topology_reports_organization_id", "network_topology_reports", "organization_id"),
    ("ix_population_observations_is_synthetic", "population_observations", "is_synthetic"),
    ("ix_population_observations_is_active", "population_observations", "is_active"),
    (
        "ix_regional_profile_snapshots_organization_id",
        "regional_profile_snapshots",
        "organization_id",
    ),
    ("ix_road_junctions_organization_id", "road_junctions", "organization_id"),
    ("ix_road_network_datasets_is_active", "road_network_datasets", "is_active"),
    ("ix_road_network_datasets_region_entity_id", "road_network_datasets", "region_entity_id"),
    ("ix_road_segments_is_synthetic", "road_segments", "is_synthetic"),
    ("ix_road_segments_organization_id", "road_segments", "organization_id"),
    (
        "ix_village_accessibility_results_nearest_facility_id",
        "village_accessibility_results",
        "nearest_facility_id",
    ),
    (
        "ix_village_accessibility_results_organization_id",
        "village_accessibility_results",
        "organization_id",
    ),
    (
        "ix_village_infrastructure_gaps_primary_facility_id",
        "village_infrastructure_gaps",
        "primary_facility_id",
    ),
    (
        "ix_village_profile_snapshots_organization_id",
        "village_profile_snapshots",
        "organization_id",
    ),
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for index_name, table_name, column_name in INDEXES:
            op.create_index(
                index_name,
                table_name,
                [column_name],
                schema="public",
                if_not_exists=True,
                postgresql_concurrently=True,
            )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for index_name, table_name, _ in reversed(INDEXES):
            op.drop_index(
                index_name,
                table_name=table_name,
                schema="public",
                if_exists=True,
                postgresql_concurrently=True,
            )
