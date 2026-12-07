"""Evidence-grounded development monitoring queries."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.assessment import AssessmentRun, PopulationObservation
from app.models.auth import User
from app.models.gaps import GapAnalysisRun, VillageInfrastructureGap
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility
from app.models.recommendations import DevelopmentPlanProject, DevelopmentRecommendation
from app.modules.auth.scoping import apply_actor_scope


def build_monitoring_summary(
    session: Session,
    actor: User,
    include_synthetic: bool = False,
) -> dict[str, Any]:
    district_stmt = apply_actor_scope(
        session,
        select(GeographicEntity).where(GeographicEntity.admin_level == "district"),
        GeographicEntity,
        actor,
        geography_attribute="id",
    )
    if not include_synthetic:
        district_stmt = district_stmt.where(
            GeographicEntity.is_synthetic.is_(False),
            GeographicEntity.epistemic_tier != "synthetic_fixture",
        )
    districts = list(session.scalars(district_stmt.order_by(GeographicEntity.official_name)).all())
    district_label = (
        districts[0].official_name
        if len(districts) == 1
        else "All authorized districts"
        if districts
        else "No district entities in authorized scope"
    )
    district_lgd = districts[0].lgd_code if len(districts) == 1 else None

    entity_counts = {}
    for level in ("district", "block", "gram_panchayat", "village"):
        stmt = (
            select(func.count())
            .select_from(GeographicEntity)
            .where(GeographicEntity.admin_level == level)
        )
        stmt = apply_actor_scope(session, stmt, GeographicEntity, actor, geography_attribute="id")
        if not include_synthetic:
            stmt = stmt.where(
                GeographicEntity.is_synthetic.is_(False),
                GeographicEntity.epistemic_tier != "synthetic_fixture",
            )
        entity_counts[f"{level}_count"] = int(session.scalar(stmt) or 0)

    facility_stmt = apply_actor_scope(
        session, select(func.count()).select_from(Facility), Facility, actor
    )
    unverified_stmt = (
        select(func.count())
        .select_from(Facility)
        .where(Facility.verification_status.in_(["unverified", "pending_verification", "outdated"]))
    )
    unverified_stmt = apply_actor_scope(session, unverified_stmt, Facility, actor)
    if not include_synthetic:
        facility_stmt = facility_stmt.where(Facility.is_synthetic.is_(False))
        unverified_stmt = unverified_stmt.where(Facility.is_synthetic.is_(False))

    population_rows_stmt = select(
        PopulationObservation.id,
        PopulationObservation.total_population,
        PopulationObservation.household_count,
        PopulationObservation.reference_year,
        func.row_number()
        .over(
            partition_by=PopulationObservation.geographic_entity_id,
            order_by=(
                PopulationObservation.reference_year.desc(),
                PopulationObservation.created_at.desc(),
                PopulationObservation.id.desc(),
            ),
        )
        .label("observation_rank"),
    ).where(PopulationObservation.is_active.is_(True))
    if not include_synthetic:
        population_rows_stmt = population_rows_stmt.where(
            PopulationObservation.is_synthetic.is_(False)
        )
    population_rows_stmt = apply_actor_scope(
        session,
        population_rows_stmt,
        PopulationObservation,
        actor,
        geography_attribute="geographic_entity_id",
    )
    latest_populations = population_rows_stmt.subquery()
    population_stmt = select(
        func.count(latest_populations.c.id),
        func.sum(latest_populations.c.total_population),
        func.sum(latest_populations.c.household_count),
        func.min(latest_populations.c.reference_year),
        func.max(latest_populations.c.reference_year),
    ).where(latest_populations.c.observation_rank == 1)
    pop_counts = session.execute(population_stmt).one()

    gap_statuses = {}
    for status_name in ("confirmed_gap", "suspected_gap", "insufficient_data", "no_identified_gap"):
        stmt = (
            select(func.count())
            .select_from(VillageInfrastructureGap)
            .where(VillageInfrastructureGap.finding_status == status_name)
        )
        stmt = apply_actor_scope(
            session, stmt, VillageInfrastructureGap, actor, geography_attribute="village_id"
        )
        if not include_synthetic:
            stmt = stmt.where(VillageInfrastructureGap.is_synthetic.is_(False))
        gap_statuses[status_name] = int(session.scalar(stmt) or 0)

    recommendation_stmt = select(func.count()).select_from(DevelopmentRecommendation)
    insufficient_cost_stmt = (
        select(func.count())
        .select_from(DevelopmentRecommendation)
        .where(DevelopmentRecommendation.cost_status == "insufficient_data")
    )
    recommendation_stmt = apply_actor_scope(
        session,
        recommendation_stmt,
        DevelopmentRecommendation,
        actor,
        geography_attribute="village_id",
    )
    insufficient_cost_stmt = apply_actor_scope(
        session,
        insufficient_cost_stmt,
        DevelopmentRecommendation,
        actor,
        geography_attribute="village_id",
    )
    if not include_synthetic:
        recommendation_stmt = recommendation_stmt.where(
            DevelopmentRecommendation.is_synthetic.is_(False)
        )
        insufficient_cost_stmt = insufficient_cost_stmt.where(
            DevelopmentRecommendation.is_synthetic.is_(False)
        )

    latest_assessment_stmt = apply_actor_scope(
        session,
        select(AssessmentRun.created_at),
        AssessmentRun,
        actor,
        geography_attribute="geographic_entity_id",
    )
    latest_assessment = session.scalar(
        latest_assessment_stmt.order_by(AssessmentRun.created_at.desc()).limit(1)
    )
    latest_gap_stmt = apply_actor_scope(
        session, select(GapAnalysisRun.created_at), GapAnalysisRun, actor
    )
    if not include_synthetic:
        latest_gap_stmt = latest_gap_stmt.where(GapAnalysisRun.is_synthetic.is_(False))
    latest_gap = session.scalar(latest_gap_stmt.order_by(GapAnalysisRun.created_at.desc()).limit(1))

    facility_count = int(session.scalar(facility_stmt) or 0)
    unverified_facilities = int(session.scalar(unverified_stmt) or 0)
    recommendation_count = int(session.scalar(recommendation_stmt) or 0)
    insufficient_cost_count = int(session.scalar(insufficient_cost_stmt) or 0)
    observation_count = int(pop_counts[0] or 0)

    alerts = []
    if unverified_facilities:
        alerts.append(
            {
                "code": "UNVERIFIED_FACILITIES",
                "severity": "warning",
                "message": (
                    f"{unverified_facilities} facility records require verification "
                    "or have incomplete freshness."
                ),
            }
        )
    if pop_counts[3] is not None and int(pop_counts[3]) < datetime.now(UTC).year - 10:
        alerts.append(
            {
                "code": "OUTDATED_POPULATION_INPUT",
                "severity": "warning",
                "message": (
                    f"Population observations include reference year {pop_counts[3]} "
                    "and may be outdated."
                ),
            }
        )
    if insufficient_cost_count:
        alerts.append(
            {
                "code": "INSUFFICIENT_COST_DATA",
                "severity": "info",
                "message": (
                    f"{insufficient_cost_count} recommendations have insufficient cost data."
                ),
            }
        )

    project_stmt = apply_actor_scope(
        session,
        select(
            DevelopmentPlanProject.implementation_status,
            func.count(DevelopmentPlanProject.id),
            func.count(DevelopmentPlanProject.progress_pct),
            func.avg(DevelopmentPlanProject.progress_pct),
        ).group_by(DevelopmentPlanProject.implementation_status),
        DevelopmentPlanProject,
        actor,
        geography_attribute="village_id",
    )
    if not include_synthetic:
        project_stmt = project_stmt.where(DevelopmentPlanProject.is_synthetic.is_(False))
    project_rows = list(session.execute(project_stmt).all())
    project_counts = {str(row[0]): int(row[1] or 0) for row in project_rows}
    verified_progress_total = sum(int(row[2] or 0) for row in project_rows)
    total_tracked_projects = sum(project_counts.values())

    if verified_progress_total > 0:
        impl_block: dict[str, Any] = {
            "status": "tracked_from_roadmap",
            "reason": (
                f"{verified_progress_total} of {total_tracked_projects} roadmap projects "
                "carry verified implementation progress updates."
            ),
            "total_projects": total_tracked_projects,
            "verified_progress_count": verified_progress_total,
            "status_counts": project_counts,
            "allowed_states": [
                "not_started",
                "in_progress",
                "completed",
                "delayed",
                "unable_to_verify",
            ],
        }
    else:
        impl_block = {
            "status": "unable_to_verify",
            "reason": "No authoritative intervention execution records are available.",
            "total_projects": total_tracked_projects,
            "verified_progress_count": 0,
            "status_counts": project_counts,
            "allowed_states": [
                "not_started",
                "planned",
                "in_progress",
                "completed",
                "delayed",
                "unable_to_verify",
            ],
        }

    return {
        "district": district_label,
        "lgd_code": district_lgd,
        "scope_counts": entity_counts,
        "facilities": {
            "total": facility_count,
            "unverified_or_stale": unverified_facilities,
        },
        "population": {
            "observation_count": observation_count,
            "imported_population": int(pop_counts[1]) if pop_counts[1] is not None else None,
            "households": int(pop_counts[2]) if pop_counts[2] is not None else None,
            "reference_year_min": pop_counts[3],
            "reference_year_max": pop_counts[4],
        },
        "gap_status_counts": gap_statuses,
        "recommendations": {
            "total": recommendation_count,
            "insufficient_cost_data": insufficient_cost_count,
        },
        "historical_tracking": {
            "latest_assessment_at": latest_assessment.isoformat() if latest_assessment else None,
            "latest_gap_run_at": latest_gap.isoformat() if latest_gap else None,
        },
        "implementation_status": impl_block,
        "alerts": alerts,
        "limitations": [
            "Population totals use only the latest active observation per geography.",
            "Historical values are absent unless assessment and gap runs are persisted.",
            "Missing values are reported as null or unavailable, never as zero.",
            "This summary does not claim implementation progress.",
        ],
    }


def list_assessment_history(
    session: Session,
    actor: User,
    limit: int = 100,
) -> list[dict[str, Any]]:
    statement = apply_actor_scope(
        session,
        select(AssessmentRun),
        AssessmentRun,
        actor,
        geography_attribute="geographic_entity_id",
    )
    runs = list(
        session.scalars(statement.order_by(AssessmentRun.created_at.desc()).limit(limit)).all()
    )
    return [
        {
            "assessment_run_id": str(run.id),
            "assessment_date": run.created_at.isoformat(),
            "scope_level": run.scope_level,
            "geographic_entity_id": str(run.geographic_entity_id),
            "status": run.status,
            "summary": run.summary_json,
            "synthetic": False,
        }
        for run in runs
    ]
