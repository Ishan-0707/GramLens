"""Read-only, evidence-grounded analyst and ML suitability assessment."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.assessment import PopulationObservation, VillageProfileSnapshot
from app.models.auth import User
from app.models.gaps import GapAnalysisRun, VillageInfrastructureGap
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility
from app.models.recommendations import DevelopmentRecommendation
from app.modules.auth.scoping import apply_actor_scope, entity_in_actor_scope


def ml_suitability_audit(session: Session, actor: User) -> dict[str, object]:
    population_stmt = apply_actor_scope(
        session,
        select(func.count()).select_from(PopulationObservation),
        PopulationObservation,
        actor,
    )
    population_count = int(session.scalar(population_stmt) or 0)
    gap_stmt = apply_actor_scope(
        session,
        select(func.count()).select_from(VillageInfrastructureGap),
        VillageInfrastructureGap,
        actor,
    )
    gap_count = int(session.scalar(gap_stmt) or 0)
    recommendation_stmt = apply_actor_scope(
        session,
        select(func.count()).select_from(DevelopmentRecommendation),
        DevelopmentRecommendation,
        actor,
    )
    recommendation_count = int(session.scalar(recommendation_stmt) or 0)

    result = {
        "status": "not_recommended",
        "model_status": "not_trained",
        "population_observations": population_count,
        "gap_labels": gap_count,
        "recommendation_records": recommendation_count,
        "targets_evaluated": [
            "Village-level infrastructure demand",
            "Village clustering",
            "Population/service-demand forecasting",
            "Accessibility or service-gap prediction",
        ],
        "conclusion": (
            "Machine learning is not defensible for the current pilot without a much larger "
            "verified longitudinal dataset and independent labels."
        ),
        "missing_requirements": [
            "Repeated verified observations over time",
            "Independent field-verified gap labels",
            "Verified facility operational and condition outcomes",
            "Tracked intervention completion and measured outcomes",
            "Independent train/test or geographic holdout validation",
        ],
        "current_authority": (
            "GIS, PostgreSQL/PostGIS calculations and transparent rule-based engines "
            "remain authoritative."
        ),
    }
    return result


def grounded_analyst_answer(
    session: Session,
    actor: User,
    village_id: uuid.UUID,
    question: str,
) -> dict[str, object]:
    village = session.get(GeographicEntity, village_id)
    if village is None:
        return {
            "status": "insufficient_data",
            "answer": "The requested village record is not available.",
            "facts": [],
            "assumptions": [],
            "sources": [],
            "limitations": ["Village ID does not resolve to an accessible geographic entity."],
            "is_llm_generated": False,
        }
    if not entity_in_actor_scope(session, actor, village):
        return {
            "status": "insufficient_data",
            "answer": "The village is outside the current authorization scope.",
            "facts": [],
            "assumptions": [],
            "sources": [],
            "limitations": ["Cross-organization village evidence is not accessible."],
            "is_llm_generated": False,
        }

    facts: list[dict[str, object]] = []
    sources: list[dict[str, object]] = []

    population = session.scalar(
        apply_actor_scope(
            session,
            select(PopulationObservation).where(
                PopulationObservation.geographic_entity_id == village.id,
                PopulationObservation.is_active.is_(True),
            ),
            PopulationObservation,
            actor,
        ).order_by(PopulationObservation.reference_year.desc())
    )
    if population is not None:
        facts.append(
            {
                "type": "observed_population",
                "reference_year": population.reference_year,
                "population": population.total_population,
                "households": population.household_count,
                "epistemic_classification": population.epistemic_classification,
                "verification_status": population.verification_status,
                "is_outdated": population.reference_year < 2021,
            }
        )
        sources.append(
            {
                "record_type": "population_observation",
                "record_id": str(population.id),
                "source_name": population.source_name,
            }
        )

    facilities = list(
        session.scalars(
            apply_actor_scope(
                session,
                select(Facility).where(
                    Facility.geographic_entity_id == village.id,
                    Facility.is_active.is_(True),
                ),
                Facility,
                actor,
            )
        ).all()
    )
    facts.append(
        {
            "type": "facility_inventory",
            "count": len(facilities),
            "verified_count": sum(
                facility.verification_status == "verified" for facility in facilities
            ),
            "unverified_count": sum(
                facility.verification_status != "verified" for facility in facilities
            ),
        }
    )
    for facility in facilities:
        sources.append(
            {
                "record_type": "facility",
                "record_id": str(facility.id),
                "source_name": facility.facility_name,
                "verification_status": facility.verification_status,
            }
        )

    latest_gap_run = session.scalar(
        apply_actor_scope(
            session,
            select(GapAnalysisRun).where(
                GapAnalysisRun.organization_id == village.organization_id,
            ),
            GapAnalysisRun,
            actor,
            geography_attribute="region_entity_id",
        ).order_by(GapAnalysisRun.created_at.desc())
    )
    gap_items: list[VillageInfrastructureGap] = []
    if latest_gap_run is not None:
        gap_items = list(
            session.scalars(
                apply_actor_scope(
                    session,
                    select(VillageInfrastructureGap).where(
                        VillageInfrastructureGap.run_id == latest_gap_run.id,
                        VillageInfrastructureGap.village_id == village.id,
                    ),
                    VillageInfrastructureGap,
                    actor,
                )
            ).all()
        )
    for gap in gap_items:
        facts.append(
            {
                "type": "gap_evaluation",
                "record_id": str(gap.id),
                "category": gap.facility_category_code,
                "finding_status": gap.finding_status,
                "gap_type": gap.gap_type,
                "confidence_tier": gap.confidence_tier,
                "severity_score": gap.severity_score,
                "classification_reason": gap.classification_reason,
            }
        )
        sources.append(
            {
                "record_type": "gap_evaluation",
                "record_id": str(gap.id),
                "rule_or_methodology": str(latest_gap_run.summary_json)[:500]
                if latest_gap_run is not None
                else "v1.0-phase7",
            }
        )

    recommendation_items: list[DevelopmentRecommendation] = []
    if gap_items:
        gap_ids = {gap.id for gap in gap_items}
        recommendation_items = list(
            session.scalars(
                apply_actor_scope(
                    session,
                    select(DevelopmentRecommendation).where(
                        DevelopmentRecommendation.source_gap_id.in_(gap_ids)
                    ),
                    DevelopmentRecommendation,
                    actor,
                )
            ).all()
        )
    for recommendation in recommendation_items:
        facts.append(
            {
                "type": "development_recommendation",
                "record_id": str(recommendation.id),
                "eligibility_status": recommendation.eligibility_status,
                "priority_score": recommendation.priority_score,
                "cost_status": recommendation.cost_status,
                "indicative_cost_inr": recommendation.indicative_cost_inr,
                "expected_beneficiaries": recommendation.expected_beneficiaries,
            }
        )
        sources.append(
            {
                "record_type": "development_recommendation",
                "record_id": str(recommendation.id),
                "cost_status": recommendation.cost_status,
            }
        )

    profile = session.scalar(
        apply_actor_scope(
            session,
            select(VillageProfileSnapshot).where(
                VillageProfileSnapshot.geographic_entity_id == village.id
            ),
            VillageProfileSnapshot,
            actor,
        ).order_by(VillageProfileSnapshot.version_number.desc())
    )
    if profile is not None:
        facts.append(
            {
                "type": "village_profile",
                "record_id": str(profile.id),
                "profile_status": profile.profile_status,
                "confidence_tier": profile.confidence_tier,
                "data_completeness_pct": profile.data_completeness_pct,
            }
        )
        sources.append({"record_type": "village_profile", "record_id": str(profile.id)})

    return {
        "status": "answered_from_records",
        "answer": (
            f"{village.official_name} has {len(facilities)} recorded facilities, "
            f"{len(gap_items)} gap evaluations and {len(recommendation_items)} linked "
            "development recommendations. The evidence summary does not replace "
            "the underlying records."
        ),
        "question": question,
        "facts": facts,
        "assumptions": [],
        "sources": sources,
        "limitations": [
            "This interface summarizes authoritative and derived database records.",
            "It does not generate new evidence or approve investments.",
            "Missing records are reported as unavailable rather than inferred.",
        ],
        "is_llm_generated": False,
    }
