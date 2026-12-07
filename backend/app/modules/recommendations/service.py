"""Phase 8 Development Recommendations & Impact Simulation service layer."""

import uuid
from typing import Any

from fastapi import status
from geoalchemy2.shape import to_shape
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.auth import User
from app.models.gaps import GapAnalysisRun, VillageInfrastructureGap
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility, InfrastructureCategory
from app.models.recommendations import (
    DevelopmentRecommendation,
    ImpactSimulationScenario,
    RecommendationMethodologyVersion,
    RecommendationRun,
    SimulationScenarioIntervention,
    SimulationVillageOutcome,
)
from app.modules.auth.service import record_audit_log
from app.modules.gaps.service import _entity_xy
from app.modules.infrastructure.service import is_platform_global_actor
from app.modules.recommendations.engine import (
    GapCandidateInput,
    generate_recommendations_for_gaps,
)
from app.modules.recommendations.schemas import (
    DevelopmentRecommendationItem,
    ImpactSimulationCreateRequest,
    PaginatedRecommendationsResponse,
    RecommendationDashboardSummaryResponse,
    RecommendationMethodologyCreateRequest,
    RecommendationMethodologyItem,
    RecommendationRunDetailResponse,
    RecommendationRunRequest,
    RecommendationRunSummaryResponse,
    ScenarioComparisonResponse,
    ScenarioComparisonVillageDiff,
    SimulationScenarioDetailResponse,
    SimulationScenarioSummaryResponse,
    SimulationVillageOutcomeItem,
)
from app.modules.recommendations.simulation_engine import (
    BaselineGapOutcomeInput,
    SelectedSimulationItem,
    simulate_counterfactual_scenario,
)


def _apply_rec_run_scope(stmt: Any, actor: User) -> Any:
    if is_platform_global_actor(actor):
        return stmt
    conds = [RecommendationRun.organization_id.is_(None)]
    if actor.organization_id is not None:
        conds.append(RecommendationRun.organization_id == actor.organization_id)
    return stmt.where(or_(*conds))


def _apply_scenario_scope(stmt: Any, actor: User) -> Any:
    if is_platform_global_actor(actor):
        return stmt
    conds = [ImpactSimulationScenario.organization_id.is_(None)]
    if actor.organization_id is not None:
        conds.append(ImpactSimulationScenario.organization_id == actor.organization_id)
    return stmt.where(or_(*conds))


def _ensure_org_accessible(actor: User, org_id: uuid.UUID | None, label: str) -> None:
    if is_platform_global_actor(actor):
        return
    if org_id is not None and org_id != actor.organization_id:
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message=f"{label} belongs to a different organization.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def _to_meth_item(m: RecommendationMethodologyVersion) -> RecommendationMethodologyItem:
    return RecommendationMethodologyItem(
        id=m.id,
        version_code=m.version_code,
        name=m.name,
        description=m.description,
        priority_weights_json=dict(m.priority_weights_json or {}),
        intervention_rules_json=dict(m.intervention_rules_json or {}),
        cost_norms_json=dict(m.cost_norms_json or {}),
        is_active=m.is_active,
        is_default=m.is_default,
        created_at=m.created_at,
    )


def _resolve_methodology(
    session: Session, version_code: str | None
) -> RecommendationMethodologyVersion:
    if version_code:
        m = session.scalar(
            select(RecommendationMethodologyVersion).where(
                RecommendationMethodologyVersion.version_code == version_code.strip()
            )
        )
        if m is None:
            raise AppError(
                code="REC_METHODOLOGY_NOT_FOUND",
                message=f"Recommendation methodology '{version_code}' does not exist.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return m
    m = session.scalar(
        select(RecommendationMethodologyVersion)
        .where(
            RecommendationMethodologyVersion.is_default.is_(True),
            RecommendationMethodologyVersion.is_active.is_(True),
        )
        .order_by(desc(RecommendationMethodologyVersion.created_at))
    )
    if m is None:
        m = session.scalar(
            select(RecommendationMethodologyVersion).order_by(
                desc(RecommendationMethodologyVersion.created_at)
            )
        )
    if m is None:
        raise AppError(
            code="REC_METHODOLOGY_MISSING",
            message="No recommendation methodology found. Run Alembic upgrade head.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return m


def list_recommendation_methodologies(session: Session) -> list[RecommendationMethodologyItem]:
    rows = session.scalars(
        select(RecommendationMethodologyVersion).order_by(
            desc(RecommendationMethodologyVersion.is_default),
            desc(RecommendationMethodologyVersion.created_at),
        )
    ).all()
    return [_to_meth_item(r) for r in rows]


def create_recommendation_methodology(
    session: Session,
    *,
    actor: User,
    payload: RecommendationMethodologyCreateRequest,
    ip_address: str | None = None,
) -> RecommendationMethodologyItem:
    existing = session.scalar(
        select(RecommendationMethodologyVersion).where(
            RecommendationMethodologyVersion.version_code == payload.version_code.strip()
        )
    )
    if existing is not None:
        raise AppError(
            code="REC_METHODOLOGY_DUPLICATE",
            message=f"Recommendation methodology '{payload.version_code}' already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    base = (
        session.scalar(
            select(RecommendationMethodologyVersion).where(
                RecommendationMethodologyVersion.version_code == payload.base_version_code.strip()
            )
        )
        if payload.base_version_code
        else None
    )
    weights = (
        dict(payload.priority_weights_json)
        if payload.priority_weights_json is not None
        else dict(base.priority_weights_json if base else {})
    )
    rules = (
        dict(payload.intervention_rules_json)
        if payload.intervention_rules_json is not None
        else dict(base.intervention_rules_json if base else {})
    )
    cost_norms = (
        dict(payload.cost_norms_json)
        if payload.cost_norms_json is not None
        else dict(base.cost_norms_json if base else {})
    )

    if payload.set_as_default:
        for other in session.scalars(
            select(RecommendationMethodologyVersion).where(
                RecommendationMethodologyVersion.is_default.is_(True)
            )
        ).all():
            other.is_default = False

    meth = RecommendationMethodologyVersion(
        version_code=payload.version_code.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        priority_weights_json=weights,
        intervention_rules_json=rules,
        cost_norms_json=cost_norms,
        is_active=True,
        is_default=payload.set_as_default,
        created_by=actor.id,
    )
    session.add(meth)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="recommendation.methodology.create",
        resource_type="recommendation_methodology_version",
        resource_id=str(meth.id),
        details={"version_code": meth.version_code, "cost_norms_configured": len(cost_norms)},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(meth)
    return _to_meth_item(meth)


def _to_run_summary(
    session: Session, run: RecommendationRun, meth_code: str | None = None
) -> RecommendationRunSummaryResponse:
    region_name = (
        session.scalar(
            select(GeographicEntity.official_name).where(
                GeographicEntity.id == run.region_entity_id
            )
        )
        if run.region_entity_id
        else None
    )
    if meth_code is None:
        meth_code = (
            session.scalar(
                select(RecommendationMethodologyVersion.version_code).where(
                    RecommendationMethodologyVersion.id == run.methodology_version_id
                )
            )
            or "unknown"
        )
    return RecommendationRunSummaryResponse(
        id=run.id,
        organization_id=run.organization_id,
        region_entity_id=run.region_entity_id,
        region_name=region_name,
        gap_run_id=run.gap_run_id,
        methodology_version_code=meth_code,
        facility_category_code=run.facility_category_code,
        status=run.status,
        summary_json=dict(run.summary_json or {}),
        is_synthetic=run.is_synthetic,
        created_at=run.created_at,
    )


def _serialize_recommendations(
    session: Session, recs: list[DevelopmentRecommendation]
) -> list[DevelopmentRecommendationItem]:
    if not recs:
        return []
    village_ids = {r.village_id for r in recs}
    cat_ids = {r.category_id for r in recs}
    fac_ids = {r.target_facility_id for r in recs if r.target_facility_id is not None}

    villages = {
        v.id: v
        for v in session.scalars(
            select(GeographicEntity).where(GeographicEntity.id.in_(village_ids))
        ).all()
    }
    cats = {
        c.id: c
        for c in session.scalars(
            select(InfrastructureCategory).where(InfrastructureCategory.id.in_(cat_ids))
        ).all()
    }
    facs = (
        {f.id: f for f in session.scalars(select(Facility).where(Facility.id.in_(fac_ids))).all()}
        if fac_ids
        else {}
    )

    items: list[DevelopmentRecommendationItem] = []
    for r in recs:
        v = villages.get(r.village_id)
        c = cats.get(r.category_id)
        f = facs.get(r.target_facility_id) if r.target_facility_id else None
        prop_lon, prop_lat = None, None
        if r.proposed_location_geom is not None:
            pt = to_shape(r.proposed_location_geom)
            prop_lon, prop_lat = float(pt.x), float(pt.y)
        items.append(
            DevelopmentRecommendationItem(
                id=r.id,
                run_id=r.run_id,
                source_gap_id=r.source_gap_id,
                village_id=r.village_id,
                village_name=v.official_name if v else "Unknown Village",
                village_lgd_code=v.lgd_code if v else None,
                category_id=r.category_id,
                facility_category_code=r.facility_category_code,
                facility_category_name=c.name if c else r.facility_category_code,
                target_facility_id=r.target_facility_id,
                target_facility_name=f.facility_name if f else None,
                eligibility_status=r.eligibility_status,
                intervention_category=r.intervention_category,
                intervention_title=r.intervention_title,
                mutual_exclusion_group_key=r.mutual_exclusion_group_key,
                priority_score=r.priority_score,
                priority_rank=r.priority_rank,
                priority_band=r.priority_band,
                expected_beneficiaries=r.expected_beneficiaries,
                target_capacity_delta=r.target_capacity_delta,
                capacity_unit=r.capacity_unit,
                estimated_travel_time_gain_min=r.estimated_travel_time_gain_min,
                indicative_cost_inr=r.indicative_cost_inr,
                cost_status=r.cost_status,
                cost_breakdown_json=dict(r.cost_breakdown_json or {}),
                proposed_lon=prop_lon,
                proposed_lat=prop_lat,
                is_proposed_simulated=r.is_proposed_simulated,
                confidence_score=r.confidence_score,
                confidence_tier=r.confidence_tier,
                rationale_summary=r.rationale_summary,
                traceability_json=dict(r.traceability_json or {}),
                is_synthetic=r.is_synthetic,
                created_at=r.created_at,
            )
        )
    return items


def generate_recommendation_run(
    session: Session,
    *,
    actor: User,
    payload: RecommendationRunRequest,
    ip_address: str | None = None,
) -> RecommendationRunDetailResponse:
    gap_run = session.scalar(select(GapAnalysisRun).where(GapAnalysisRun.id == payload.gap_run_id))
    if gap_run is None:
        raise AppError(
            code="GAP_RUN_NOT_FOUND",
            message=f"Gap analysis run '{payload.gap_run_id}' does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_accessible(actor, gap_run.organization_id, "Gap analysis run")

    meth = _resolve_methodology(session, payload.methodology_version_code)

    gap_stmt = select(VillageInfrastructureGap).where(VillageInfrastructureGap.run_id == gap_run.id)
    if payload.facility_category_code:
        gap_stmt = gap_stmt.where(
            VillageInfrastructureGap.facility_category_code
            == payload.facility_category_code.strip()
        )
    gap_rows = list(session.scalars(gap_stmt).all())

    village_ids = {g.village_id for g in gap_rows}
    cat_ids = {g.category_id for g in gap_rows}
    fac_ids = {g.primary_facility_id for g in gap_rows if g.primary_facility_id is not None}

    villages = (
        {
            v.id: v
            for v in session.scalars(
                select(GeographicEntity).where(GeographicEntity.id.in_(village_ids))
            ).all()
        }
        if village_ids
        else {}
    )
    cats = (
        {
            c.id: c
            for c in session.scalars(
                select(InfrastructureCategory).where(InfrastructureCategory.id.in_(cat_ids))
            ).all()
        }
        if cat_ids
        else {}
    )
    facs = (
        {f.id: f for f in session.scalars(select(Facility).where(Facility.id.in_(fac_ids))).all()}
        if fac_ids
        else {}
    )

    candidate_inputs: list[GapCandidateInput] = []
    for g in gap_rows:
        v = villages.get(g.village_id)
        c = cats.get(g.category_id)
        f = facs.get(g.primary_facility_id) if g.primary_facility_id else None
        v_xy = _entity_xy(v) if v is not None else None
        f_xy = None
        if f is not None and f.location_geom is not None:
            pt = to_shape(f.location_geom)
            f_xy = (float(pt.x), float(pt.y))
        norm_dict = dict(g.norm_used_json or {})
        cap_unit = norm_dict.get("capacity_metric_key")
        candidate_inputs.append(
            GapCandidateInput(
                source_gap_id=g.id,
                village_id=g.village_id,
                village_name=v.official_name if v else "Unknown Village",
                category_id=g.category_id,
                facility_category_code=g.facility_category_code,
                facility_category_name=c.name if c else g.facility_category_code,
                primary_facility_id=g.primary_facility_id,
                primary_facility_name=f.facility_name if f else None,
                finding_status=g.finding_status,
                gap_type=g.gap_type,
                triggered_dimensions=list(g.triggered_dimensions_json or []),
                severity_score=g.severity_score,
                severity_band=g.severity_band,
                population_total=g.population_total,
                demand_value=g.demand_value,
                supply_value=g.supply_value,
                deficit_value=g.deficit_value,
                travel_time_minutes=g.travel_time_minutes,
                network_distance_m=g.network_distance_m,
                e2sfca_score=g.e2sfca_score,
                facility_condition_score=g.facility_condition_score,
                confidence_score=g.confidence_score,
                confidence_tier=g.confidence_tier,
                missing_or_outdated_inputs=list(g.missing_or_outdated_inputs_json or []),
                norm_used=norm_dict,
                village_lon=v_xy[0] if v_xy else None,
                village_lat=v_xy[1] if v_xy else None,
                facility_lon=f_xy[0] if f_xy else None,
                facility_lat=f_xy[1] if f_xy else None,
                capacity_unit=str(cap_unit) if cap_unit else None,
                is_synthetic=g.is_synthetic,
            )
        )

    generated = generate_recommendations_for_gaps(
        gaps=candidate_inputs,
        priority_weights=dict(meth.priority_weights_json or {}),
        intervention_rules=dict(meth.intervention_rules_json or {}),
        cost_norms=dict(meth.cost_norms_json or {}),
        override_cost_norms=payload.override_cost_norms,
        include_alternatives=payload.include_alternatives,
    )

    elig_counts: dict[str, int] = {}
    int_counts: dict[str, int] = {}
    cost_counts: dict[str, int] = {}
    for item in generated:
        elig_counts[item.eligibility_status] = elig_counts.get(item.eligibility_status, 0) + 1
        int_counts[item.intervention_category] = int_counts.get(item.intervention_category, 0) + 1
        cost_counts[item.cost_status] = cost_counts.get(item.cost_status, 0) + 1

    limitations: list[str] = []
    if cost_counts.get("insufficient_data", 0) > 0:
        limitations.append(
            f"{cost_counts['insufficient_data']} intervention(s) have cost_status "
            "'insufficient_data' because verified unit cost norms are not attached."
        )
    if elig_counts.get("insufficient_evidence", 0) > 0:
        limitations.append(
            f"{elig_counts['insufficient_evidence']} evaluation(s) require verification "
            "before capital recommendation due to insufficient baseline evidence."
        )

    rec_run = RecommendationRun(
        organization_id=gap_run.organization_id or actor.organization_id,
        region_entity_id=gap_run.region_entity_id,
        gap_run_id=gap_run.id,
        methodology_version_id=meth.id,
        facility_category_code=payload.facility_category_code,
        status="completed",
        summary_json={
            "total_gap_inputs": len(gap_rows),
            "total_candidates": len(generated),
            "eligibility_counts": elig_counts,
            "intervention_category_counts": int_counts,
            "cost_status_counts": cost_counts,
            "limitations": limitations,
        },
        is_synthetic=gap_run.is_synthetic,
        run_by=actor.id,
    )
    session.add(rec_run)
    session.flush()

    persisted_recs: list[DevelopmentRecommendation] = []
    for gen in generated:
        geom_wkt = (
            f"SRID=4326;POINT({gen.proposed_lon} {gen.proposed_lat})"
            if gen.proposed_lon is not None and gen.proposed_lat is not None
            else None
        )
        rec = DevelopmentRecommendation(
            run_id=rec_run.id,
            source_gap_id=gen.source_gap_id,
            organization_id=rec_run.organization_id,
            village_id=gen.village_id,
            category_id=gen.category_id,
            facility_category_code=gen.facility_category_code,
            target_facility_id=gen.target_facility_id,
            eligibility_status=gen.eligibility_status,
            intervention_category=gen.intervention_category,
            intervention_title=gen.intervention_title,
            mutual_exclusion_group_key=gen.mutual_exclusion_group_key,
            priority_score=gen.priority_score,
            priority_rank=gen.priority_rank,
            priority_band=gen.priority_band,
            expected_beneficiaries=gen.expected_beneficiaries,
            target_capacity_delta=gen.target_capacity_delta,
            capacity_unit=gen.capacity_unit,
            estimated_travel_time_gain_min=gen.estimated_travel_time_gain_min,
            indicative_cost_inr=gen.indicative_cost_inr,
            cost_status=gen.cost_status,
            cost_breakdown_json=gen.cost_breakdown_json,
            proposed_location_geom=geom_wkt,
            is_proposed_simulated=gen.is_proposed_simulated,
            confidence_score=gen.confidence_score,
            confidence_tier=gen.confidence_tier,
            rationale_summary=gen.rationale_summary,
            traceability_json=gen.traceability_json,
            is_synthetic=gen.is_synthetic,
        )
        session.add(rec)
        persisted_recs.append(rec)

    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="recommendation.run.generate",
        resource_type="recommendation_run",
        resource_id=str(rec_run.id),
        details={
            "gap_run_id": str(gap_run.id),
            "methodology": meth.version_code,
            "candidates": len(persisted_recs),
        },
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(rec_run)

    # Order serialized items deterministically (ranked first, then insufficient/no-gap)
    sorted_recs = sorted(
        persisted_recs,
        key=lambda r: (
            r.priority_rank if r.priority_rank is not None else 999999,
            r.facility_category_code,
        ),
    )
    return RecommendationRunDetailResponse(
        run=_to_run_summary(session, rec_run, meth.version_code),
        recommendations=_serialize_recommendations(session, sorted_recs[:100]),
    )


def list_recommendation_runs(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> list[RecommendationRunSummaryResponse]:
    stmt = _apply_rec_run_scope(
        select(RecommendationRun).order_by(desc(RecommendationRun.created_at)), actor
    )
    if not include_synthetic:
        stmt = stmt.where(RecommendationRun.is_synthetic.is_(False))
    runs = list(session.scalars(stmt.limit(50)).all())
    return [_to_run_summary(session, r) for r in runs]


def get_recommendation_run_detail(
    session: Session, actor: User, run_id: uuid.UUID
) -> RecommendationRunDetailResponse:
    run = session.scalar(select(RecommendationRun).where(RecommendationRun.id == run_id))
    if run is None:
        raise AppError(
            code="RECOMMENDATION_RUN_NOT_FOUND",
            message=f"Recommendation run '{run_id}' does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_accessible(actor, run.organization_id, "Recommendation run")
    recs = list(
        session.scalars(
            select(DevelopmentRecommendation)
            .where(DevelopmentRecommendation.run_id == run.id)
            .order_by(
                DevelopmentRecommendation.priority_rank.asc().nullslast(),
                DevelopmentRecommendation.created_at.asc(),
            )
            .limit(100)
        ).all()
    )
    return RecommendationRunDetailResponse(
        run=_to_run_summary(session, run),
        recommendations=_serialize_recommendations(session, recs),
    )


def list_recommendations_paginated(
    session: Session,
    actor: User,
    *,
    run_id: uuid.UUID,
    eligibility_status: str | None = None,
    intervention_category: str | None = None,
    cost_status: str | None = None,
    priority_band: str | None = None,
    facility_category_code: str | None = None,
    only_primary: bool = False,
    page: int = 1,
    page_size: int = 25,
) -> PaginatedRecommendationsResponse:
    run = session.scalar(select(RecommendationRun).where(RecommendationRun.id == run_id))
    if run is None:
        raise AppError(
            code="RECOMMENDATION_RUN_NOT_FOUND",
            message=f"Recommendation run '{run_id}' does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_accessible(actor, run.organization_id, "Recommendation run")

    stmt = select(DevelopmentRecommendation).where(DevelopmentRecommendation.run_id == run.id)
    if eligibility_status:
        stmt = stmt.where(DevelopmentRecommendation.eligibility_status == eligibility_status)
    if intervention_category:
        stmt = stmt.where(DevelopmentRecommendation.intervention_category == intervention_category)
    if cost_status:
        stmt = stmt.where(DevelopmentRecommendation.cost_status == cost_status)
    if priority_band:
        stmt = stmt.where(DevelopmentRecommendation.priority_band == priority_band)
    if facility_category_code:
        stmt = stmt.where(
            DevelopmentRecommendation.facility_category_code == facility_category_code
        )
    all_matching = list(
        session.scalars(
            stmt.order_by(
                DevelopmentRecommendation.priority_rank.asc().nullslast(),
                DevelopmentRecommendation.facility_category_code.asc(),
            )
        ).all()
    )
    if only_primary:
        all_matching = [
            r for r in all_matching if (r.traceability_json or {}).get("is_primary_option", True)
        ]

    total = len(all_matching)
    start = (page - 1) * page_size
    page_rows = all_matching[start : start + page_size]
    return PaginatedRecommendationsResponse(
        items=_serialize_recommendations(session, page_rows),
        total=total,
        page=page,
        page_size=page_size,
        has_next=(start + len(page_rows)) < total,
    )


def get_recommendation_item_detail(
    session: Session, actor: User, recommendation_id: uuid.UUID
) -> DevelopmentRecommendationItem:
    rec = session.scalar(
        select(DevelopmentRecommendation).where(DevelopmentRecommendation.id == recommendation_id)
    )
    if rec is None:
        raise AppError(
            code="RECOMMENDATION_NOT_FOUND",
            message=f"Recommendation '{recommendation_id}' does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_accessible(actor, rec.organization_id, "Recommendation")
    return _serialize_recommendations(session, [rec])[0]


def get_recommendations_geojson(
    session: Session,
    actor: User,
    *,
    run_id: uuid.UUID,
    include_alternatives: bool = False,
) -> dict[str, Any]:
    run = session.scalar(select(RecommendationRun).where(RecommendationRun.id == run_id))
    if run is None:
        raise AppError(
            code="RECOMMENDATION_RUN_NOT_FOUND",
            message=f"Recommendation run '{run_id}' does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_accessible(actor, run.organization_id, "Recommendation run")

    recs = list(
        session.scalars(
            select(DevelopmentRecommendation).where(
                DevelopmentRecommendation.run_id == run.id,
                DevelopmentRecommendation.proposed_location_geom.is_not(None),
            )
        ).all()
    )
    if not include_alternatives:
        recs = [r for r in recs if (r.traceability_json or {}).get("is_primary_option", True)]

    serialized = _serialize_recommendations(session, recs)
    features = []
    for item in serialized:
        if item.proposed_lon is None or item.proposed_lat is None:
            continue
        features.append(
            {
                "type": "Feature",
                "id": str(item.id),
                "geometry": {
                    "type": "Point",
                    "coordinates": [item.proposed_lon, item.proposed_lat],
                },
                "properties": {
                    "id": str(item.id),
                    "village_id": str(item.village_id),
                    "village_name": item.village_name,
                    "facility_category_code": item.facility_category_code,
                    "facility_category_name": item.facility_category_name,
                    "intervention_category": item.intervention_category,
                    "intervention_title": item.intervention_title,
                    "eligibility_status": item.eligibility_status,
                    "priority_score": item.priority_score,
                    "priority_rank": item.priority_rank,
                    "priority_band": item.priority_band,
                    "cost_status": item.cost_status,
                    "indicative_cost_inr": item.indicative_cost_inr,
                    "is_proposed_simulated": True,
                    "map_layer_label": "Proposed / Simulated Intervention (Not Existing Asset)",
                    "is_synthetic": item.is_synthetic,
                },
            }
        )
    return {
        "type": "FeatureCollection",
        "is_proposed_simulated": True,
        "features": features,
    }


def _to_scenario_summary(s: ImpactSimulationScenario) -> SimulationScenarioSummaryResponse:
    return SimulationScenarioSummaryResponse(
        id=s.id,
        organization_id=s.organization_id,
        recommendation_run_id=s.recommendation_run_id,
        baseline_gap_run_id=s.baseline_gap_run_id,
        name=s.name,
        description=s.description,
        assumptions_json=dict(s.assumptions_json or {}),
        is_simulated=s.is_simulated,
        status=s.status,
        summary_json=dict(s.summary_json or {}),
        is_synthetic=s.is_synthetic,
        created_at=s.created_at,
    )


def create_impact_simulation_scenario(
    session: Session,
    *,
    actor: User,
    payload: ImpactSimulationCreateRequest,
    ip_address: str | None = None,
) -> SimulationScenarioDetailResponse:
    rec_run = session.scalar(
        select(RecommendationRun).where(RecommendationRun.id == payload.recommendation_run_id)
    )
    if rec_run is None:
        raise AppError(
            code="RECOMMENDATION_RUN_NOT_FOUND",
            message=f"Recommendation run '{payload.recommendation_run_id}' does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_accessible(actor, rec_run.organization_id, "Recommendation run")

    rec_ids = [item.recommendation_id for item in payload.items]
    recs_by_id = {
        r.id: r
        for r in session.scalars(
            select(DevelopmentRecommendation).where(
                DevelopmentRecommendation.run_id == rec_run.id,
                DevelopmentRecommendation.id.in_(rec_ids),
            )
        ).all()
    }
    if len(recs_by_id) != len(set(rec_ids)):
        raise AppError(
            code="RECOMMENDATION_SELECTION_INVALID",
            message="One or more selected recommendation IDs do not belong to this run.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # Check mutual exclusion groups cleanly
    seen_mutex: dict[str, DevelopmentRecommendation] = {}
    conflicts: list[str] = []
    chosen_inputs: list[tuple[DevelopmentRecommendation, Any]] = []
    for item_in in payload.items:
        rec = recs_by_id[item_in.recommendation_id]
        if rec.eligibility_status not in ("confirmed_need", "suspected_need"):
            raise AppError(
                code="INELIGIBLE_RECOMMENDATION_SELECTED",
                message=(
                    f"Intervention '{rec.intervention_title}' has eligibility_status="
                    f"'{rec.eligibility_status}' and cannot be simulated as an active intervention."
                ),
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        mkey = rec.mutual_exclusion_group_key
        if mkey in seen_mutex:
            if not payload.resolve_mutual_exclusion:
                raise AppError(
                    code="MUTUAL_EXCLUSION_CONFLICT",
                    message=(
                        f"Mutually exclusive interventions selected for '{mkey}': "
                        f"'{seen_mutex[mkey].intervention_title}' and '{rec.intervention_title}'. "
                        "Select only one option per village-sector alternative group."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            conflicts.append(mkey)
            continue
        seen_mutex[mkey] = rec
        chosen_inputs.append((rec, item_in))

    gap_run = session.scalar(select(GapAnalysisRun).where(GapAnalysisRun.id == rec_run.gap_run_id))
    if gap_run is None:
        raise AppError(
            code="GAP_RUN_NOT_FOUND",
            message="Baseline gap detection run missing.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    baseline_gaps = list(
        session.scalars(
            select(VillageInfrastructureGap).where(VillageInfrastructureGap.run_id == gap_run.id)
        ).all()
    )
    village_ids = {g.village_id for g in baseline_gaps}
    villages = (
        {
            v.id: v
            for v in session.scalars(
                select(GeographicEntity).where(GeographicEntity.id.in_(village_ids))
            ).all()
        }
        if village_ids
        else {}
    )

    base_inputs = [
        BaselineGapOutcomeInput(
            village_id=g.village_id,
            village_name=(
                villages[g.village_id].official_name if g.village_id in villages else "Unknown"
            ),
            facility_category_code=g.facility_category_code,
            finding_status=g.finding_status,
            severity_score=g.severity_score,
            travel_time_minutes=g.travel_time_minutes,
            population_total=g.population_total,
            demand_value=g.demand_value,
            supply_value=g.supply_value,
            deficit_value=g.deficit_value,
            is_synthetic=g.is_synthetic,
        )
        for g in baseline_gaps
    ]

    selected_sim_items = [
        SelectedSimulationItem(
            recommendation_id=rec.id,
            village_id=rec.village_id,
            village_name=(
                villages[rec.village_id].official_name
                if rec.village_id in villages
                else "Unknown"
            ),
            facility_category_code=rec.facility_category_code,
            intervention_category=rec.intervention_category,
            intervention_title=rec.intervention_title,
            mutual_exclusion_group_key=rec.mutual_exclusion_group_key,
            eligibility_status=rec.eligibility_status,
            target_capacity_delta=rec.target_capacity_delta,
            expected_beneficiaries=rec.expected_beneficiaries,
            estimated_travel_time_gain_min=rec.estimated_travel_time_gain_min,
            indicative_cost_inr=rec.indicative_cost_inr,
            cost_status=rec.cost_status,
            custom_scale_factor=item_in.custom_scale_factor,
            custom_cost_override_inr=item_in.custom_cost_override_inr,
        )
        for rec, item_in in chosen_inputs
    ]

    assumptions_dict = payload.assumptions.model_dump()
    outcomes_data, summary_dict = simulate_counterfactual_scenario(
        baseline_rows=base_inputs,
        selected_items=selected_sim_items,
        assumptions=assumptions_dict,
    )
    summary_dict["mutual_exclusion_conflicts_resolved"] = len(conflicts)

    scenario = ImpactSimulationScenario(
        organization_id=rec_run.organization_id or actor.organization_id,
        recommendation_run_id=rec_run.id,
        baseline_gap_run_id=gap_run.id,
        baseline_accessibility_run_id=gap_run.accessibility_run_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        assumptions_json=assumptions_dict,
        is_simulated=True,
        status="completed",
        summary_json=summary_dict,
        is_synthetic=rec_run.is_synthetic,
        created_by=actor.id,
    )
    session.add(scenario)
    session.flush()

    for rec, item_in in chosen_inputs:
        session.add(
            SimulationScenarioIntervention(
                scenario_id=scenario.id,
                recommendation_id=rec.id,
                custom_scale_factor=item_in.custom_scale_factor,
                custom_cost_override_inr=item_in.custom_cost_override_inr,
                notes=item_in.notes,
            )
        )

    persisted_outcomes: list[SimulationVillageOutcome] = []
    for o in outcomes_data:
        row = SimulationVillageOutcome(
            scenario_id=scenario.id,
            village_id=o["village_id"],
            facility_category_code=o["facility_category_code"],
            baseline_gap_status=o["baseline_gap_status"],
            simulated_gap_status=o["simulated_gap_status"],
            baseline_severity_score=o["baseline_severity_score"],
            simulated_severity_score=o["simulated_severity_score"],
            severity_delta=o["severity_delta"],
            baseline_travel_time_min=o["baseline_travel_time_min"],
            simulated_travel_time_min=o["simulated_travel_time_min"],
            travel_time_delta_min=o["travel_time_delta_min"],
            baseline_capacity=o["baseline_capacity"],
            simulated_capacity=o["simulated_capacity"],
            capacity_delta=o["capacity_delta"],
            baseline_unmet_demand=o["baseline_unmet_demand"],
            simulated_unmet_demand=o["simulated_unmet_demand"],
            unmet_demand_delta=o["unmet_demand_delta"],
            population_newly_served=o["population_newly_served"],
            coverage_delta_pct=o["coverage_delta_pct"],
            sensitivity_low_pct=o["sensitivity_low_pct"],
            sensitivity_high_pct=o["sensitivity_high_pct"],
            explainability_json=o["explainability_json"],
            is_simulated=True,
            is_synthetic=o["is_synthetic"],
        )
        session.add(row)
        persisted_outcomes.append(row)

    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="simulation.scenario.create",
        resource_type="impact_simulation_scenario",
        resource_id=str(scenario.id),
        details={
            "name": scenario.name,
            "interventions_count": len(chosen_inputs),
            "is_simulated": True,
        },
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(scenario)
    return get_impact_simulation_detail(session, actor, scenario.id)


def list_impact_simulations(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> list[SimulationScenarioSummaryResponse]:
    stmt = _apply_scenario_scope(
        select(ImpactSimulationScenario).order_by(desc(ImpactSimulationScenario.created_at)),
        actor,
    )
    if not include_synthetic:
        stmt = stmt.where(ImpactSimulationScenario.is_synthetic.is_(False))
    rows = list(session.scalars(stmt.limit(50)).all())
    return [_to_scenario_summary(s) for s in rows]


def _serialize_outcomes(
    session: Session, rows: list[SimulationVillageOutcome]
) -> list[SimulationVillageOutcomeItem]:
    if not rows:
        return []
    vids = {r.village_id for r in rows}
    vmap = {
        v.id: v.official_name
        for v in session.scalars(
            select(GeographicEntity).where(GeographicEntity.id.in_(vids))
        ).all()
    }
    return [
        SimulationVillageOutcomeItem(
            id=r.id,
            village_id=r.village_id,
            village_name=vmap.get(r.village_id, "Unknown Village"),
            facility_category_code=r.facility_category_code,
            baseline_gap_status=r.baseline_gap_status,
            simulated_gap_status=r.simulated_gap_status,
            baseline_severity_score=r.baseline_severity_score,
            simulated_severity_score=r.simulated_severity_score,
            severity_delta=r.severity_delta,
            baseline_travel_time_min=r.baseline_travel_time_min,
            simulated_travel_time_min=r.simulated_travel_time_min,
            travel_time_delta_min=r.travel_time_delta_min,
            baseline_capacity=r.baseline_capacity,
            simulated_capacity=r.simulated_capacity,
            capacity_delta=r.capacity_delta,
            baseline_unmet_demand=r.baseline_unmet_demand,
            simulated_unmet_demand=r.simulated_unmet_demand,
            unmet_demand_delta=r.unmet_demand_delta,
            population_newly_served=r.population_newly_served,
            coverage_delta_pct=r.coverage_delta_pct,
            sensitivity_low_pct=r.sensitivity_low_pct,
            sensitivity_high_pct=r.sensitivity_high_pct,
            explainability_json=dict(r.explainability_json or {}),
            is_simulated=r.is_simulated,
            is_synthetic=r.is_synthetic,
        )
        for r in rows
    ]


def get_impact_simulation_detail(
    session: Session, actor: User, scenario_id: uuid.UUID
) -> SimulationScenarioDetailResponse:
    scenario = session.scalar(
        select(ImpactSimulationScenario)
        .options(
            selectinload(ImpactSimulationScenario.items),
            selectinload(ImpactSimulationScenario.village_outcomes),
        )
        .where(ImpactSimulationScenario.id == scenario_id)
    )
    if scenario is None:
        raise AppError(
            code="SCENARIO_NOT_FOUND",
            message=f"Simulation scenario '{scenario_id}' does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_accessible(actor, scenario.organization_id, "Simulation scenario")

    rec_ids = [item.recommendation_id for item in scenario.items]
    recs = (
        list(
            session.scalars(
                select(DevelopmentRecommendation).where(DevelopmentRecommendation.id.in_(rec_ids))
            ).all()
        )
        if rec_ids
        else []
    )
    return SimulationScenarioDetailResponse(
        scenario=_to_scenario_summary(scenario),
        selected_recommendations=_serialize_recommendations(session, recs),
        village_outcomes=_serialize_outcomes(session, list(scenario.village_outcomes)),
    )


def compare_impact_scenarios(
    session: Session,
    actor: User,
    *,
    scenario_a_id: uuid.UUID,
    scenario_b_id: uuid.UUID,
) -> ScenarioComparisonResponse:
    detail_a = get_impact_simulation_detail(session, actor, scenario_a_id)
    detail_b = get_impact_simulation_detail(session, actor, scenario_b_id)

    sum_a = detail_a.scenario.summary_json
    sum_b = detail_b.scenario.summary_json

    out_a = {(o.village_id, o.facility_category_code): o for o in detail_a.village_outcomes}
    out_b = {(o.village_id, o.facility_category_code): o for o in detail_b.village_outcomes}
    all_keys = sorted(
        set(out_a.keys()) | set(out_b.keys()),
        key=lambda k: ((out_a.get(k) or out_b[k]).village_name, k[1]),
    )

    diffs: list[ScenarioComparisonVillageDiff] = []
    for k in all_keys:
        oa = out_a.get(k)
        ob = out_b.get(k)
        ref = oa or ob
        assert ref is not None
        diffs.append(
            ScenarioComparisonVillageDiff(
                village_id=k[0],
                village_name=ref.village_name,
                facility_category_code=k[1],
                scenario_a_status=oa.simulated_gap_status if oa else None,
                scenario_b_status=ob.simulated_gap_status if ob else None,
                scenario_a_pop_served=oa.population_newly_served if oa else None,
                scenario_b_pop_served=ob.population_newly_served if ob else None,
                scenario_a_severity_delta=oa.severity_delta if oa else None,
                scenario_b_severity_delta=ob.severity_delta if ob else None,
                scenario_a_travel_time_delta_min=oa.travel_time_delta_min if oa else None,
                scenario_b_travel_time_delta_min=ob.travel_time_delta_min if ob else None,
            )
        )

    pop_a = int(sum_a.get("total_population_newly_served") or 0)
    pop_b = int(sum_b.get("total_population_newly_served") or 0)
    cost_a = sum_a.get("total_indicative_cost_inr")
    cost_b = sum_b.get("total_indicative_cost_inr")

    return ScenarioComparisonResponse(
        scenario_a=detail_a.scenario,
        scenario_b=detail_b.scenario,
        comparison_metrics={
            "population_newly_served_diff_b_minus_a": pop_b - pop_a,
            "resolved_gaps_diff_b_minus_a": int(sum_b.get("simulated_resolved_count") or 0)
            - int(sum_a.get("simulated_resolved_count") or 0),
            "indicative_cost_diff_b_minus_a_inr": (
                round(float(cost_b) - float(cost_a), 2)
                if cost_a is not None and cost_b is not None
                else None
            ),
            "scenario_a_missing_cost_items": int(sum_a.get("items_missing_cost_count") or 0),
            "scenario_b_missing_cost_items": int(sum_b.get("items_missing_cost_count") or 0),
        },
        village_diffs=diffs,
        is_simulated=True,
        explicit_disclaimer=(
            "SIMULATED COMPARISON ONLY: Side-by-side differences reflect counterfactual "
            "projections and do not authorize expenditure (Portfolio MILP is Phase 9)."
        ),
    )


def get_recommendation_dashboard_summary(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> RecommendationDashboardSummaryResponse:
    runs = list_recommendation_runs(session, actor, include_synthetic=include_synthetic)
    scenarios = list_impact_simulations(session, actor, include_synthetic=include_synthetic)
    meths = list_recommendation_methodologies(session)
    latest_run = runs[0] if runs else None

    elig_counts = (
        dict(latest_run.summary_json.get("eligibility_counts") or {}) if latest_run else {}
    )
    int_counts = (
        dict(latest_run.summary_json.get("intervention_category_counts") or {})
        if latest_run
        else {}
    )
    cost_counts = (
        dict(latest_run.summary_json.get("cost_status_counts") or {}) if latest_run else {}
    )

    # Check real non-synthetic Khordha entities
    khordha_real_villages = session.scalars(
        select(GeographicEntity.id).where(
            GeographicEntity.is_active.is_(True),
            GeographicEntity.is_synthetic.is_(False),
            GeographicEntity.admin_level == "village",
        )
    ).all()
    khordha_ready = len(khordha_real_villages) > 0
    khordha_note = (
        f"{len(khordha_real_villages)} non-synthetic village record(s) onboarded for real planning."
        if khordha_ready
        else (
            "Khordha district (Odisha, LGD 386) real village/facility/SOR unit-cost datasets are "
            "pending official ingestion. Synthetic fixtures remain isolated and clearly badged."
        )
    )

    return RecommendationDashboardSummaryResponse(
        total_recommendation_runs=len(runs),
        total_simulation_scenarios=len(scenarios),
        latest_run=latest_run,
        eligibility_counts=elig_counts,
        intervention_category_counts=int_counts,
        cost_status_counts=cost_counts,
        latest_scenarios=scenarios[:10],
        methodologies=meths,
        khordha_pilot_ready=khordha_ready,
        khordha_status_note=khordha_note,
    )
