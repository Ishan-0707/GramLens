"""Phase 7 Infrastructure Gap Detection & Intelligence Engine service layer."""

import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from geoalchemy2.shape import to_shape
from pyproj import Geod
from shapely.geometry import mapping
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.accessibility import AccessibilityAnalysisRun, VillageAccessibilityResult
from app.models.assessment import FacilityAssessment, PopulationObservation
from app.models.auth import User
from app.models.gaps import (
    GapAnalysisRun,
    GapMethodologyVersion,
    RegionalGapSummary,
    VillageInfrastructureGap,
)
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility, InfrastructureCategory
from app.modules.auth.service import record_audit_log
from app.modules.gaps.engine import evaluate_village_category_gap
from app.modules.gaps.schemas import (
    GapDashboardSummaryResponse,
    GapMethodologyCreateRequest,
    GapMethodologyItem,
    GapRunDetailResponse,
    GapRunRequest,
    GapRunSummaryResponse,
    PaginatedVillageGapsResponse,
    RegionalGapSummaryItem,
    VillageGapItem,
)
from app.modules.infrastructure.service import (
    _get_assigned_region_entity_ids,
    ensure_geo_entity_accessible,
    is_platform_global_actor,
)

_GEOD = Geod(ellps="WGS84")


def _allowed_region_subtree_subquery(session: Session, actor: User):
    if not (actor.assigned_region_code and actor.assigned_region_code.strip()):
        return None
    code = actor.assigned_region_code.strip()
    allowed_root_ids = _get_assigned_region_entity_ids(session, code)
    if not allowed_root_ids:
        return False
    path_clauses = [
        GeographicEntity.hierarchy_path.ilike(f"%{str(rid)}%") for rid in allowed_root_ids
    ]
    return select(GeographicEntity.id).where(
        GeographicEntity.is_active.is_(True),
        or_(GeographicEntity.id.in_(allowed_root_ids), *path_clauses),
    )


def _apply_geo_scope(stmt: Any, session: Session, actor: User) -> Any:
    if is_platform_global_actor(actor):
        return stmt
    conds = [GeographicEntity.organization_id.is_(None)]
    if actor.organization_id is not None:
        conds.append(GeographicEntity.organization_id == actor.organization_id)
    stmt = stmt.where(or_(*conds))
    allowed_subq = _allowed_region_subtree_subquery(session, actor)
    if allowed_subq is False:
        return stmt.where(GeographicEntity.id.is_(None))
    if allowed_subq is not None:
        stmt = stmt.where(GeographicEntity.id.in_(allowed_subq))
    return stmt


def _apply_facility_scope(stmt: Any, session: Session, actor: User) -> Any:
    if is_platform_global_actor(actor):
        return stmt
    conds = [Facility.organization_id.is_(None)]
    if actor.organization_id is not None:
        conds.append(Facility.organization_id == actor.organization_id)
    stmt = stmt.where(or_(*conds))
    allowed_subq = _allowed_region_subtree_subquery(session, actor)
    if allowed_subq is False:
        return stmt.where(Facility.id.is_(None))
    if allowed_subq is not None:
        stmt = stmt.where(Facility.geographic_entity_id.in_(allowed_subq))
    return stmt


def _apply_run_scope(stmt: Any, actor: User) -> Any:
    if is_platform_global_actor(actor):
        return stmt
    conds = [GapAnalysisRun.organization_id.is_(None)]
    if actor.organization_id is not None:
        conds.append(GapAnalysisRun.organization_id == actor.organization_id)
    return stmt.where(or_(*conds))


def _ensure_run_accessible(actor: User, run: GapAnalysisRun) -> None:
    if is_platform_global_actor(actor):
        return
    if run.organization_id is not None and run.organization_id != actor.organization_id:
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message="Gap analysis run belongs to a different organization.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def _entity_xy(entity: GeographicEntity) -> tuple[float, float] | None:
    if entity.centroid_geom is not None:
        pt = to_shape(entity.centroid_geom)
        return float(pt.x), float(pt.y)
    if entity.boundary_geom is not None:
        pt = to_shape(entity.boundary_geom).representative_point()
        return float(pt.x), float(pt.y)
    return None


def _resolve_methodology(
    session: Session, version_code: str | None
) -> GapMethodologyVersion:
    if version_code:
        m = session.scalar(
            select(GapMethodologyVersion).where(
                GapMethodologyVersion.version_code == version_code.strip()
            )
        )
        if m is None:
            raise AppError(
                code="GAP_METHODOLOGY_NOT_FOUND",
                message=f"Gap methodology version '{version_code}' does not exist.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return m
    m = session.scalar(
        select(GapMethodologyVersion)
        .where(
            GapMethodologyVersion.is_default.is_(True),
            GapMethodologyVersion.is_active.is_(True),
        )
        .order_by(desc(GapMethodologyVersion.created_at))
    )
    if m is None:
        m = session.scalar(
            select(GapMethodologyVersion).order_by(desc(GapMethodologyVersion.created_at))
        )
    if m is None:
        raise AppError(
            code="GAP_METHODOLOGY_MISSING",
            message="No seeded gap methodology found. Run Alembic upgrade head.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return m


def _to_meth_item(m: GapMethodologyVersion) -> GapMethodologyItem:
    return GapMethodologyItem(
        id=m.id,
        version_code=m.version_code,
        name=m.name,
        description=m.description,
        terrain_profile=m.terrain_profile,
        category_norms_json=dict(m.category_norms_json or {}),
        severity_weights_json=dict(m.severity_weights_json or {}),
        is_active=m.is_active,
        is_default=m.is_default,
        created_at=m.created_at,
    )


def list_gap_methodologies(session: Session) -> list[GapMethodologyItem]:
    rows = session.scalars(
        select(GapMethodologyVersion).order_by(
            desc(GapMethodologyVersion.is_default), desc(GapMethodologyVersion.created_at)
        )
    ).all()
    return [_to_meth_item(r) for r in rows]


def create_gap_methodology(
    session: Session,
    *,
    actor: User,
    payload: GapMethodologyCreateRequest,
    ip_address: str | None = None,
) -> GapMethodologyItem:
    existing = session.scalar(
        select(GapMethodologyVersion).where(
            GapMethodologyVersion.version_code == payload.version_code.strip()
        )
    )
    if existing is not None:
        raise AppError(
            code="GAP_METHODOLOGY_DUPLICATE",
            message=f"Methodology version '{payload.version_code}' already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    base = _resolve_methodology(session, payload.base_version_code)
    norms = {k: dict(v) for k, v in (base.category_norms_json or {}).items()}
    if payload.category_norms_override:
        for cat_code, override in payload.category_norms_override.items():
            current = dict(norms.get(cat_code, {}))
            current.update(override)
            norms[cat_code] = current

    weights = dict(base.severity_weights_json or {})
    if payload.severity_weights_override:
        weights.update(payload.severity_weights_override)

    if payload.is_default:
        for other in session.scalars(
            select(GapMethodologyVersion).where(GapMethodologyVersion.is_default.is_(True))
        ).all():
            other.is_default = False

    row = GapMethodologyVersion(
        version_code=payload.version_code.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        terrain_profile=payload.terrain_profile,
        category_norms_json=norms,
        severity_weights_json=weights,
        is_active=True,
        is_default=payload.is_default,
        created_by=actor.id,
    )
    session.add(row)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="gaps.methodology_created",
        resource_type="gap_methodology_version",
        resource_id=str(row.id),
        details={"version_code": row.version_code, "terrain_profile": row.terrain_profile},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(row)
    return _to_meth_item(row)


def _to_run_summary(
    run: GapAnalysisRun, meth: GapMethodologyVersion
) -> GapRunSummaryResponse:
    return GapRunSummaryResponse(
        id=run.id,
        organization_id=run.organization_id,
        region_entity_id=run.region_entity_id,
        methodology_version_code=meth.version_code,
        terrain_profile=meth.terrain_profile,
        accessibility_run_id=run.accessibility_run_id,
        facility_category_code=run.facility_category_code,
        status=run.status,
        summary=dict(run.summary_json or {}),
        is_synthetic=run.is_synthetic,
        created_at=run.created_at,
    )


def _to_village_gap_item(
    g: VillageInfrastructureGap,
    *,
    village: GeographicEntity | None,
    cat_name: str,
    fac_name: str | None,
) -> VillageGapItem:
    return VillageGapItem(
        id=g.id,
        run_id=g.run_id,
        village_id=g.village_id,
        village_name=village.official_name if village else "Unknown Village",
        village_lgd_code=village.lgd_code if village else None,
        category_id=g.category_id,
        facility_category_code=g.facility_category_code,
        facility_category_name=cat_name,
        primary_facility_id=g.primary_facility_id,
        primary_facility_name=fac_name,
        finding_status=g.finding_status,  # type: ignore[arg-type]
        gap_type=g.gap_type,  # type: ignore[arg-type]
        triggered_dimensions=list(g.triggered_dimensions_json or []),
        severity_score=g.severity_score,
        severity_band=g.severity_band,  # type: ignore[arg-type]
        population_total=g.population_total,
        population_reference_year=g.population_reference_year,
        demand_value=g.demand_value,
        supply_value=g.supply_value,
        deficit_value=g.deficit_value,
        travel_time_minutes=g.travel_time_minutes,
        network_distance_m=g.network_distance_m,
        e2sfca_score=g.e2sfca_score,
        facility_condition_score=g.facility_condition_score,
        confidence_score=g.confidence_score,
        confidence_tier=g.confidence_tier,
        classification_reason=g.classification_reason,
        missing_or_outdated_inputs=list(g.missing_or_outdated_inputs_json or []),
        norm_used=dict(g.norm_used_json or {}),
        explainability=dict(g.explainability_json or {}),
        is_synthetic=g.is_synthetic,
        detected_at=g.detected_at,
    )


def _to_regional_item(
    r: RegionalGapSummary, entity: GeographicEntity | None
) -> RegionalGapSummaryItem:
    return RegionalGapSummaryItem(
        id=r.id,
        run_id=r.run_id,
        region_entity_id=r.region_entity_id,
        region_name=entity.official_name if entity else "Unknown Region",
        region_lgd_code=entity.lgd_code if entity else None,
        admin_level=r.admin_level,
        total_villages_count=r.total_villages_count,
        confirmed_gap_evaluations=r.confirmed_gap_evaluations,
        suspected_gap_evaluations=r.suspected_gap_evaluations,
        insufficient_data_evaluations=r.insufficient_data_evaluations,
        not_assessed_evaluations=r.not_assessed_evaluations,
        no_gap_evaluations=r.no_gap_evaluations,
        affected_villages_count=r.affected_villages_count,
        villages_with_incomplete_data_count=r.villages_with_incomplete_data_count,
        avg_severity_score=r.avg_severity_score,
        max_severity_score=r.max_severity_score,
        affected_population_confirmed_or_suspected=r.affected_population_confirmed_or_suspected,
        villages_missing_population_count=r.villages_missing_population_count,
        data_completeness_pct=r.data_completeness_pct,
        category_breakdown=dict(r.category_breakdown_json or {}),
        limitations=list(r.limitations_json or []),
        is_synthetic=r.is_synthetic,
        generated_at=r.generated_at,
    )


def run_gap_detection_analysis(
    session: Session,
    *,
    actor: User,
    payload: GapRunRequest,
    ip_address: str | None = None,
) -> GapRunDetailResponse:
    """Execute reproducible Phase 7 gap detection & regional aggregation run."""
    methodology = _resolve_methodology(session, payload.methodology_version_code)

    target_region: GeographicEntity | None = None
    if payload.region_entity_id is not None:
        target_region = session.get(GeographicEntity, payload.region_entity_id)
        if target_region is None or not target_region.is_active:
            raise AppError(
                code="GEO_ENTITY_NOT_FOUND",
                message="Selected geographic entity not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        ensure_geo_entity_accessible(session, actor, target_region)

    acc_run: AccessibilityAnalysisRun | None = None
    if payload.accessibility_run_id is not None:
        acc_run = session.get(AccessibilityAnalysisRun, payload.accessibility_run_id)
        if acc_run is None:
            raise AppError(
                code="ACCESSIBILITY_RUN_NOT_FOUND",
                message="Referenced accessibility run not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if (
            not is_platform_global_actor(actor)
            and acc_run.organization_id is not None
            and acc_run.organization_id != actor.organization_id
        ):
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message="Accessibility run belongs to another organization.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
    else:
        # Automatically link latest matching accessibility run in scope if one exists
        acc_stmt = select(AccessibilityAnalysisRun).where(
            AccessibilityAnalysisRun.is_synthetic.is_(payload.include_synthetic)
        )
        if not is_platform_global_actor(actor):
            conds = [AccessibilityAnalysisRun.organization_id.is_(None)]
            if actor.organization_id is not None:
                conds.append(AccessibilityAnalysisRun.organization_id == actor.organization_id)
            acc_stmt = acc_stmt.where(or_(*conds))
        if payload.facility_category_code:
            acc_stmt = acc_stmt.where(
                AccessibilityAnalysisRun.facility_category_code == payload.facility_category_code
            )
        acc_run = session.scalar(acc_stmt.order_by(desc(AccessibilityAnalysisRun.created_at)))

    target_org_id = (
        target_region.organization_id
        if target_region is not None and target_region.organization_id is not None
        else (
            acc_run.organization_id
            if acc_run is not None and acc_run.organization_id is not None
            else actor.organization_id
        )
    )

    # 1. Load target villages cleanly respecting org, subtree & synthetic gates
    v_stmt = select(GeographicEntity).where(
        GeographicEntity.admin_level == "village",
        GeographicEntity.is_active.is_(True),
    )
    v_stmt = _apply_geo_scope(v_stmt, session, actor)
    if not payload.include_synthetic:
        v_stmt = v_stmt.where(GeographicEntity.is_synthetic.is_(False))
    if target_region is not None:
        v_stmt = v_stmt.where(
            or_(
                GeographicEntity.id == target_region.id,
                GeographicEntity.parent_id == target_region.id,
                GeographicEntity.district_id == target_region.id,
                GeographicEntity.state_id == target_region.id,
                GeographicEntity.hierarchy_path.contains(str(target_region.id)),
            )
        )
    villages = list(session.scalars(v_stmt.order_by(GeographicEntity.official_name)).all())

    # Resolve fallback hierarchy-name descendant matching for blocks/GPs if path holds names
    if target_region is not None and not villages:
        all_v_stmt = select(GeographicEntity).where(
            GeographicEntity.admin_level == "village", GeographicEntity.is_active.is_(True)
        )
        all_v_stmt = _apply_geo_scope(all_v_stmt, session, actor)
        if not payload.include_synthetic:
            all_v_stmt = all_v_stmt.where(GeographicEntity.is_synthetic.is_(False))
        villages = [
            v
            for v in session.scalars(all_v_stmt).all()
            if target_region.official_name in (v.hierarchy_path or "")
        ]

    # 2. Load categories
    c_stmt = select(InfrastructureCategory).where(InfrastructureCategory.is_active.is_(True))
    if payload.facility_category_code:
        c_stmt = c_stmt.where(InfrastructureCategory.code == payload.facility_category_code)
    else:
        # Evaluate core essential service domains tracked in methodology
        c_stmt = c_stmt.where(
            InfrastructureCategory.code.in_(
                list((methodology.category_norms_json or {}).keys())
            )
        )
    categories = list(session.scalars(c_stmt.order_by(InfrastructureCategory.display_order)).all())
    if payload.facility_category_code and not categories:
        raise AppError(
            code="CATEGORY_NOT_FOUND",
            message=f"Active infrastructure category '{payload.facility_category_code}' not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    # 3. Load scoped facilities + capacity + latest assessments
    f_stmt = (
        select(Facility)
        .options(
            selectinload(Facility.category),
            selectinload(Facility.capacity_metrics),
        )
        .where(Facility.is_active.is_(True))
    )
    f_stmt = _apply_facility_scope(f_stmt, session, actor)
    if not payload.include_synthetic:
        f_stmt = f_stmt.where(Facility.is_synthetic.is_(False))
    if payload.facility_category_code:
        f_stmt = f_stmt.where(
            Facility.category.has(code=payload.facility_category_code)
        )
    facilities = list(session.scalars(f_stmt).all())

    fac_ids = [f.id for f in facilities]
    approved_assess_by_fac: dict[uuid.UUID, FacilityAssessment] = {}
    draft_assess_by_fac: dict[uuid.UUID, FacilityAssessment] = {}
    if fac_ids:
        a_rows = session.scalars(
            select(FacilityAssessment)
            .where(
                FacilityAssessment.facility_id.in_(fac_ids),
                FacilityAssessment.workflow_status.in_(["approved", "draft", "submitted"]),
            )
            .order_by(desc(FacilityAssessment.assessment_date), desc(FacilityAssessment.created_at))
        ).all()
        for ar in a_rows:
            if ar.workflow_status == "approved" and ar.facility_id not in approved_assess_by_fac:
                approved_assess_by_fac[ar.facility_id] = ar
            elif (
                ar.workflow_status in {"draft", "submitted"}
                and ar.facility_id not in draft_assess_by_fac
            ):
                draft_assess_by_fac[ar.facility_id] = ar

    def _serialize_assess(ar: FacilityAssessment | None) -> dict[str, Any] | None:
        if ar is None:
            return None
        return {
            "id": str(ar.id),
            "assessment_date": ar.assessment_date.isoformat(),
            "structural_condition": ar.structural_condition,
            "functional_condition": ar.functional_condition,
            "operational_readiness": ar.operational_readiness,
            "condition_score": ar.condition_score,
            "readiness_score": ar.readiness_score,
            "critical_defects": list(ar.critical_defects_json or []),
        }

    fac_dicts_by_vc: dict[tuple[uuid.UUID, str], list[dict[str, Any]]] = defaultdict(list)
    fac_dicts_by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    fac_name_lookup: dict[uuid.UUID, str] = {}
    for f in facilities:
        fac_name_lookup[f.id] = f.facility_name
        cap_map = {
            cm.metric_key: cm.numeric_value
            for cm in f.capacity_metrics
            if cm.numeric_value is not None
        }
        xy = None
        if f.location_geom is not None:
            pt = to_shape(f.location_geom)
            xy = (float(pt.x), float(pt.y))
        fd = {
            "id": f.id,
            "facility_name": f.facility_name,
            "category_code": f.category.code,
            "operational_status": f.operational_status,
            "physical_condition": f.physical_condition,
            "verification_status": f.verification_status,
            "epistemic_classification": f.epistemic_classification,
            "capacity_metrics": cap_map,
            "xy": xy,
            "latest_approved_assessment": _serialize_assess(approved_assess_by_fac.get(f.id)),
            "latest_draft_assessment": _serialize_assess(draft_assess_by_fac.get(f.id)),
        }
        fac_dicts_by_vc[(f.geographic_entity_id, f.category.code)].append(fd)
        fac_dicts_by_cat[f.category.code].append(fd)

    # 4. Load latest PopulationObservation per village
    village_ids = [v.id for v in villages]
    pop_by_village: dict[uuid.UUID, dict[str, Any]] = {}
    current_year = datetime.now(UTC).year
    if village_ids:
        p_rows = session.scalars(
            select(PopulationObservation)
            .where(
                PopulationObservation.geographic_entity_id.in_(village_ids),
                PopulationObservation.is_active.is_(True),
                PopulationObservation.is_synthetic.is_(payload.include_synthetic),
            )
            .order_by(
                desc(PopulationObservation.reference_year),
                desc(PopulationObservation.created_at),
            )
        ).all()
        for po in p_rows:
            if po.geographic_entity_id not in pop_by_village:
                pop_by_village[po.geographic_entity_id] = {
                    "total_population": po.total_population,
                    "household_count": po.household_count,
                    "school_age_population": po.school_age_population,
                    "healthcare_target_population": po.healthcare_target_population,
                    "agricultural_households": po.agricultural_households,
                    "reference_year": po.reference_year,
                    "is_outdated": (current_year - po.reference_year) > 5,
                    "source_name": po.source_name,
                    "verification_status": po.verification_status,
                    "epistemic_classification": po.epistemic_classification,
                }

    # 5. Load VillageAccessibilityResult if accessibility run linked
    acc_by_vc: dict[tuple[uuid.UUID, str], dict[str, Any]] = {}
    if acc_run is not None and village_ids:
        acc_rows = session.scalars(
            select(VillageAccessibilityResult).where(
                VillageAccessibilityResult.run_id == acc_run.id,
                VillageAccessibilityResult.village_id.in_(village_ids),
            )
        ).all()
        for ar in acc_rows:
            acc_by_vc[(ar.village_id, ar.facility_category_code)] = {
                "state": ar.state,
                "straight_line_distance_m": ar.straight_line_distance_m,
                "network_distance_m": ar.network_distance_m,
                "estimated_travel_time_min": ar.estimated_travel_time_min,
                "e2sfca_score": ar.e2sfca_score,
                "e2sfca_state": ar.e2sfca_state,
                "nearest_facility_id": (
                    str(ar.nearest_facility_id) if ar.nearest_facility_id else None
                ),
                "nearest_facility_name": fac_name_lookup.get(ar.nearest_facility_id)
                if ar.nearest_facility_id
                else None,
                "travel_mode": acc_run.travel_mode,
                "season_mode": acc_run.season_mode,
                "methodology_version_code": "v1.0-phase6",
            }

    # 6. Create GapAnalysisRun header
    run = GapAnalysisRun(
        organization_id=target_org_id,
        region_entity_id=payload.region_entity_id,
        methodology_version_id=methodology.id,
        accessibility_run_id=acc_run.id if acc_run else None,
        facility_category_code=payload.facility_category_code,
        status="completed",
        summary_json={},
        is_synthetic=payload.include_synthetic,
        run_by=actor.id,
    )
    session.add(run)
    session.flush()

    norms_cfg = methodology.category_norms_json or {}
    weights_cfg = methodology.severity_weights_json or {}

    village_gap_items: list[VillageGapItem] = []
    gap_rows_by_village: dict[uuid.UUID, list[VillageInfrastructureGap]] = defaultdict(list)

    epistemic_counts: dict[str, int] = defaultdict(int)
    gap_type_counts: dict[str, int] = defaultdict(int)
    severity_band_counts: dict[str, int] = defaultdict(int)
    scored_values: list[float] = []

    for v in villages:
        v_xy = _entity_xy(v)
        v_dict = {
            "id": str(v.id),
            "official_name": v.official_name,
            "lgd_code": v.lgd_code,
            "epistemic_tier": v.epistemic_tier,
            "verification_status": v.verification_status,
        }
        v_pop = pop_by_village.get(v.id)

        for cat in categories:
            norm = dict(norms_cfg.get(cat.code, {}))
            if not norm:
                norm = {
                    "norm_label": f"{cat.name} Service Adequacy Rule",
                    "norm_authority_type": "gramlens_assessment_rule",
                    "norm_source": "GramLens Generic Category Rule",
                    "max_travel_time_minutes": 30.0,
                    "max_distance_meters": 5000.0,
                    "min_condition_score": 60.0,
                }
            local_facs = fac_dicts_by_vc.get((v.id, cat.code), [])
            cat_facs = fac_dicts_by_cat.get(cat.code, [])
            acc_res = acc_by_vc.get((v.id, cat.code))

            straight_fallback: dict[str, Any] | None = None
            if not local_facs and acc_res is None and cat_facs and v_xy is not None:
                op_facs_with_xy = [
                    f
                    for f in cat_facs
                    if f["xy"] is not None
                    and f["operational_status"] in {"operational", "partially_operational"}
                ]
                if op_facs_with_xy:
                    best_d: float | None = None
                    best_f: dict[str, Any] | None = None
                    for rf in op_facs_with_xy:
                        _, _, d_m = _GEOD.inv(v_xy[0], v_xy[1], rf["xy"][0], rf["xy"][1])
                        if best_d is None or d_m < best_d:
                            best_d = float(d_m)
                            best_f = rf
                    straight_fallback = {
                        "distance_m": round(best_d, 2) if best_d is not None else None,
                        "nearest_facility_name": best_f["facility_name"] if best_f else None,
                        "note": "Geodesic straight-line fallback (no road run linked).",
                    }
                else:
                    straight_fallback = {
                        "distance_m": None,
                        "note": (
                            "Regional facilities exist in category but none operational."
                        ),
                    }

            eval_out = evaluate_village_category_gap(
                village=v_dict,
                category={"id": str(cat.id), "code": cat.code, "name": cat.name},
                norm=norm,
                weights={k: float(val) for k, val in weights_cfg.items()},
                methodology_version_code=methodology.version_code,
                terrain_profile=methodology.terrain_profile,
                local_facilities=local_facs,
                regional_facilities_inventoried_count=len(cat_facs),
                population=v_pop,
                accessibility_result=acc_res,
                straight_line_fallback=straight_fallback,
            )

            g_row = VillageInfrastructureGap(
                run_id=run.id,
                organization_id=target_org_id,
                village_id=v.id,
                category_id=cat.id,
                facility_category_code=cat.code,
                primary_facility_id=eval_out["primary_facility_id"],
                finding_status=eval_out["finding_status"],
                gap_type=eval_out["gap_type"],
                triggered_dimensions_json=eval_out["triggered_dimensions"],
                severity_score=eval_out["severity_score"],
                severity_band=eval_out["severity_band"],
                population_total=eval_out["population_total"],
                population_reference_year=eval_out["population_reference_year"],
                demand_value=eval_out["demand_value"],
                supply_value=eval_out["supply_value"],
                deficit_value=eval_out["deficit_value"],
                travel_time_minutes=eval_out["travel_time_minutes"],
                network_distance_m=eval_out["network_distance_m"],
                e2sfca_score=eval_out["e2sfca_score"],
                facility_condition_score=eval_out["facility_condition_score"],
                confidence_score=eval_out["confidence_score"],
                confidence_tier=eval_out["confidence_tier"],
                classification_reason=eval_out["classification_reason"],
                missing_or_outdated_inputs_json=eval_out["missing_or_outdated_inputs"],
                norm_used_json=eval_out["norm_used"],
                explainability_json=eval_out["explainability"],
                is_synthetic=payload.include_synthetic,
            )
            session.add(g_row)
            session.flush()

            gap_rows_by_village[v.id].append(g_row)
            epistemic_counts[g_row.finding_status] += 1
            gap_type_counts[g_row.gap_type] += 1
            severity_band_counts[g_row.severity_band] += 1
            if (
                g_row.finding_status in {"confirmed_gap", "suspected_gap"}
                and g_row.severity_score is not None
            ):
                scored_values.append(float(g_row.severity_score))

            village_gap_items.append(
                _to_village_gap_item(
                    g_row,
                    village=v,
                    cat_name=cat.name,
                    fac_name=eval_out["primary_facility_name"],
                )
            )

    # 7. Compute RegionalGapSummary across ancestor GPs, Blocks, Districts & States
    region_stmt = select(GeographicEntity).where(
        GeographicEntity.admin_level.in_(
            ["state", "district", "sub_district", "block", "gram_panchayat"]
        ),
        GeographicEntity.is_active.is_(True),
        GeographicEntity.is_synthetic.is_(payload.include_synthetic),
    )
    region_stmt = _apply_geo_scope(region_stmt, session, actor)
    candidate_regions = list(session.scalars(region_stmt).all())

    reg_by_id = {r.id: r for r in candidate_regions}
    villages_by_region: dict[uuid.UUID, list[GeographicEntity]] = defaultdict(list)

    for v in villages:
        hpath = v.hierarchy_path or ""
        matched_ancestors: set[uuid.UUID] = set()
        for rid in (v.parent_id, v.district_id, v.state_id):
            if rid and rid in reg_by_id:
                matched_ancestors.add(rid)
        for rid, reg_ent in reg_by_id.items():
            if str(rid) in hpath or reg_ent.official_name in hpath:
                matched_ancestors.add(rid)
        for rid in matched_ancestors:
            villages_by_region[rid].append(v)

    if target_region is not None and target_region.id not in villages_by_region and villages:
        if target_region.admin_level != "village":
            reg_by_id[target_region.id] = target_region
            villages_by_region[target_region.id] = list(villages)

    regional_items: list[RegionalGapSummaryItem] = []
    for rid, reg_villages in villages_by_region.items():
        reg_ent = reg_by_id[rid]
        c_cnt = s_cnt = i_cnt = na_cnt = ok_cnt = 0
        affected_v_cnt = incomplete_v_cnt = missing_pop_v_cnt = 0
        affected_pop = 0
        any_affected_pop = False
        reg_scores: list[float] = []
        cat_bd: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "confirmed_gap": 0,
                "suspected_gap": 0,
                "insufficient_data": 0,
                "not_assessed": 0,
                "no_identified_gap": 0,
            }
        )

        for rv in reg_villages:
            v_gaps = gap_rows_by_village.get(rv.id, [])
            v_has_gap = any(
                gr.finding_status in {"confirmed_gap", "suspected_gap"} for gr in v_gaps
            )
            v_incomplete = any(
                gr.finding_status in {"insufficient_data", "not_assessed"} for gr in v_gaps
            )
            if v_has_gap:
                affected_v_cnt += 1
                v_pop = pop_by_village.get(rv.id)
                if v_pop and v_pop.get("total_population") is not None:
                    affected_pop += int(v_pop["total_population"])
                    any_affected_pop = True
                else:
                    missing_pop_v_cnt += 1
            if v_incomplete:
                incomplete_v_cnt += 1

            for gr in v_gaps:
                cat_bd[gr.facility_category_code][gr.finding_status] += 1
                if gr.finding_status == "confirmed_gap":
                    c_cnt += 1
                elif gr.finding_status == "suspected_gap":
                    s_cnt += 1
                elif gr.finding_status == "insufficient_data":
                    i_cnt += 1
                elif gr.finding_status == "not_assessed":
                    na_cnt += 1
                elif gr.finding_status == "no_identified_gap":
                    ok_cnt += 1
                if (
                    gr.finding_status in {"confirmed_gap", "suspected_gap"}
                    and gr.severity_score is not None
                ):
                    reg_scores.append(float(gr.severity_score))

        total_evals = c_cnt + s_cnt + i_cnt + na_cnt + ok_cnt
        complete_evals = c_cnt + s_cnt + ok_cnt
        completeness_pct = (
            round((complete_evals / total_evals) * 100.0, 2) if total_evals > 0 else 0.0
        )
        lims: list[str] = []
        if incomplete_v_cnt > 0:
            lims.append(
                f"{incomplete_v_cnt} of {len(reg_villages)} village(s) contain insufficient_data "
                "or not_assessed categories (not hidden from summary)."
            )
        if missing_pop_v_cnt > 0:
            lims.append(
                f"{missing_pop_v_cnt} gap-affected village(s) lack population records "
                "(excluded from affected_population sum, never treated as zero)."
            )

        reg_row = RegionalGapSummary(
            run_id=run.id,
            organization_id=target_org_id,
            region_entity_id=reg_ent.id,
            admin_level=reg_ent.admin_level,
            total_villages_count=len(reg_villages),
            confirmed_gap_evaluations=c_cnt,
            suspected_gap_evaluations=s_cnt,
            insufficient_data_evaluations=i_cnt,
            not_assessed_evaluations=na_cnt,
            no_gap_evaluations=ok_cnt,
            affected_villages_count=affected_v_cnt,
            villages_with_incomplete_data_count=incomplete_v_cnt,
            avg_severity_score=(
                round(sum(reg_scores) / len(reg_scores), 2) if reg_scores else None
            ),
            max_severity_score=round(max(reg_scores), 2) if reg_scores else None,
            affected_population_confirmed_or_suspected=(
                affected_pop if any_affected_pop else None
            ),
            villages_missing_population_count=missing_pop_v_cnt,
            data_completeness_pct=completeness_pct,
            category_breakdown_json=dict(cat_bd),
            limitations_json=lims,
            is_synthetic=payload.include_synthetic,
        )
        session.add(reg_row)
        session.flush()
        regional_items.append(_to_regional_item(reg_row, reg_ent))

    run.summary_json = {
        "villages_evaluated": len(villages),
        "categories_evaluated": len(categories),
        "total_evaluations": len(village_gap_items),
        "epistemic_counts": dict(epistemic_counts),
        "gap_type_counts": dict(gap_type_counts),
        "severity_band_counts": dict(severity_band_counts),
        "avg_gap_severity_score": (
            round(sum(scored_values) / len(scored_values), 2) if scored_values else None
        ),
        "regional_summaries_count": len(regional_items),
    }

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="gaps.analysis_run_completed",
        resource_type="gap_analysis_run",
        resource_id=str(run.id),
        details={
            "methodology": methodology.version_code,
            "villages": len(villages),
            "categories": len(categories),
            "confirmed_gaps": epistemic_counts.get("confirmed_gap", 0),
            "suspected_gaps": epistemic_counts.get("suspected_gap", 0),
            "insufficient_data": epistemic_counts.get("insufficient_data", 0),
        },
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(run)

    return GapRunDetailResponse(
        **_to_run_summary(run, methodology).model_dump(),
        village_gaps=village_gap_items,
        regional_summaries=regional_items,
    )


def list_gap_runs(
    session: Session,
    actor: User,
    *,
    include_synthetic: bool = True,
    limit: int = 25,
) -> list[GapRunSummaryResponse]:
    stmt = select(GapAnalysisRun).order_by(desc(GapAnalysisRun.created_at)).limit(limit)
    stmt = _apply_run_scope(stmt, actor)
    if not include_synthetic:
        stmt = stmt.where(GapAnalysisRun.is_synthetic.is_(False))
    runs = list(session.scalars(stmt).all())
    meth_ids = {r.methodology_version_id for r in runs}
    meths = {
        m.id: m
        for m in session.scalars(
            select(GapMethodologyVersion).where(GapMethodologyVersion.id.in_(meth_ids))
        ).all()
    } if meth_ids else {}
    return [
        _to_run_summary(r, meths[r.methodology_version_id])
        for r in runs
        if r.methodology_version_id in meths
    ]


def get_gap_run_detail(
    session: Session, actor: User, run_id: uuid.UUID
) -> GapRunDetailResponse:
    run = session.get(GapAnalysisRun, run_id)
    if run is None:
        raise AppError(
            code="GAP_RUN_NOT_FOUND",
            message="Gap analysis run not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_run_accessible(actor, run)
    meth = session.get(GapMethodologyVersion, run.methodology_version_id)
    assert meth is not None

    gap_rows = list(
        session.scalars(
            select(VillageInfrastructureGap)
            .where(VillageInfrastructureGap.run_id == run.id)
            .order_by(
                desc(func.coalesce(VillageInfrastructureGap.severity_score, -1.0)),
                VillageInfrastructureGap.facility_category_code,
            )
        ).all()
    )
    reg_rows = list(
        session.scalars(
            select(RegionalGapSummary).where(RegionalGapSummary.run_id == run.id)
        ).all()
    )

    entity_ids = {g.village_id for g in gap_rows} | {r.region_entity_id for r in reg_rows}
    entities = {
        e.id: e
        for e in session.scalars(
            select(GeographicEntity).where(GeographicEntity.id.in_(entity_ids))
        ).all()
    } if entity_ids else {}
    cat_ids = {g.category_id for g in gap_rows}
    cats = {
        c.id: c
        for c in session.scalars(
            select(InfrastructureCategory).where(InfrastructureCategory.id.in_(cat_ids))
        ).all()
    } if cat_ids else {}
    fac_ids = {g.primary_facility_id for g in gap_rows if g.primary_facility_id is not None}
    facs = {
        f.id: f.facility_name
        for f in session.scalars(select(Facility).where(Facility.id.in_(fac_ids))).all()
    } if fac_ids else {}

    v_items = [
        _to_village_gap_item(
            g,
            village=entities.get(g.village_id),
            cat_name=(
                cats[g.category_id].name
                if g.category_id in cats
                else g.facility_category_code
            ),
            fac_name=facs.get(g.primary_facility_id) if g.primary_facility_id else None,
        )
        for g in gap_rows
    ]
    r_items = [_to_regional_item(r, entities.get(r.region_entity_id)) for r in reg_rows]

    return GapRunDetailResponse(
        **_to_run_summary(run, meth).model_dump(),
        village_gaps=v_items,
        regional_summaries=r_items,
    )


def list_village_gaps(
    session: Session,
    actor: User,
    *,
    run_id: uuid.UUID | None = None,
    region_entity_id: uuid.UUID | None = None,
    facility_category_code: str | None = None,
    finding_status: str | None = None,
    gap_type: str | None = None,
    severity_band: str | None = None,
    include_synthetic: bool = True,
    page: int = 1,
    page_size: int = 50,
) -> PaginatedVillageGapsResponse:
    target_run_id = run_id
    if target_run_id is None:
        r_stmt = select(GapAnalysisRun).order_by(desc(GapAnalysisRun.created_at))
        r_stmt = _apply_run_scope(r_stmt, actor)
        if not include_synthetic:
            r_stmt = r_stmt.where(GapAnalysisRun.is_synthetic.is_(False))
        latest = session.scalar(r_stmt)
        if latest is None:
            return PaginatedVillageGapsResponse(
                items=[], total=0, page=page, page_size=page_size, has_next=False
            )
        target_run_id = latest.id
    else:
        r_obj = session.get(GapAnalysisRun, target_run_id)
        if r_obj is None:
            raise AppError(
                code="GAP_RUN_NOT_FOUND",
                message="Gap analysis run not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        _ensure_run_accessible(actor, r_obj)

    stmt = (
        select(VillageInfrastructureGap)
        .join(GeographicEntity, GeographicEntity.id == VillageInfrastructureGap.village_id)
        .where(VillageInfrastructureGap.run_id == target_run_id)
    )
    if not include_synthetic:
        stmt = stmt.where(VillageInfrastructureGap.is_synthetic.is_(False))
    if facility_category_code:
        stmt = stmt.where(
            VillageInfrastructureGap.facility_category_code == facility_category_code
        )
    if finding_status:
        stmt = stmt.where(VillageInfrastructureGap.finding_status == finding_status)
    if gap_type:
        stmt = stmt.where(VillageInfrastructureGap.gap_type == gap_type)
    if severity_band:
        stmt = stmt.where(VillageInfrastructureGap.severity_band == severity_band)
    if region_entity_id is not None:
        stmt = stmt.where(
            or_(
                GeographicEntity.id == region_entity_id,
                GeographicEntity.parent_id == region_entity_id,
                GeographicEntity.district_id == region_entity_id,
                GeographicEntity.state_id == region_entity_id,
                GeographicEntity.hierarchy_path.contains(str(region_entity_id)),
            )
        )

    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        session.scalars(
            stmt.order_by(
                desc(func.coalesce(VillageInfrastructureGap.severity_score, -1.0)),
                GeographicEntity.official_name,
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )

    v_ids = {g.village_id for g in rows}
    villages = {
        v.id: v
        for v in session.scalars(
            select(GeographicEntity).where(GeographicEntity.id.in_(v_ids))
        ).all()
    } if v_ids else {}
    cat_ids = {g.category_id for g in rows}
    cats = {
        c.id: c.name
        for c in session.scalars(
            select(InfrastructureCategory).where(InfrastructureCategory.id.in_(cat_ids))
        ).all()
    } if cat_ids else {}
    fac_ids = {g.primary_facility_id for g in rows if g.primary_facility_id is not None}
    facs = {
        f.id: f.facility_name
        for f in session.scalars(select(Facility).where(Facility.id.in_(fac_ids))).all()
    } if fac_ids else {}

    items = [
        _to_village_gap_item(
            g,
            village=villages.get(g.village_id),
            cat_name=cats.get(g.category_id, g.facility_category_code),
            fac_name=facs.get(g.primary_facility_id) if g.primary_facility_id else None,
        )
        for g in rows
    ]
    return PaginatedVillageGapsResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=(page * page_size) < total,
    )


def get_village_gap_history(
    session: Session,
    actor: User,
    village_id: uuid.UUID,
    *,
    include_synthetic: bool = True,
) -> list[VillageGapItem]:
    v = session.get(GeographicEntity, village_id)
    if v is None or not v.is_active:
        raise AppError(
            code="GEO_ENTITY_NOT_FOUND",
            message="Village not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    ensure_geo_entity_accessible(session, actor, v)

    stmt = (
        select(VillageInfrastructureGap)
        .join(GapAnalysisRun, GapAnalysisRun.id == VillageInfrastructureGap.run_id)
        .where(VillageInfrastructureGap.village_id == village_id)
    )
    stmt = _apply_run_scope(stmt, actor)
    if not include_synthetic:
        stmt = stmt.where(VillageInfrastructureGap.is_synthetic.is_(False))
    rows = list(
        session.scalars(
            stmt.order_by(desc(VillageInfrastructureGap.detected_at)).limit(100)
        ).all()
    )
    cat_ids = {g.category_id for g in rows}
    cats = {
        c.id: c.name
        for c in session.scalars(
            select(InfrastructureCategory).where(InfrastructureCategory.id.in_(cat_ids))
        ).all()
    } if cat_ids else {}
    fac_ids = {g.primary_facility_id for g in rows if g.primary_facility_id is not None}
    facs = {
        f.id: f.facility_name
        for f in session.scalars(select(Facility).where(Facility.id.in_(fac_ids))).all()
    } if fac_ids else {}

    return [
        _to_village_gap_item(
            g,
            village=v,
            cat_name=cats.get(g.category_id, g.facility_category_code),
            fac_name=facs.get(g.primary_facility_id) if g.primary_facility_id else None,
        )
        for g in rows
    ]


def list_regional_gap_summaries(
    session: Session,
    actor: User,
    *,
    run_id: uuid.UUID | None = None,
    admin_level: str | None = None,
    include_synthetic: bool = True,
) -> list[RegionalGapSummaryItem]:
    target_run_id = run_id
    if target_run_id is None:
        r_stmt = select(GapAnalysisRun).order_by(desc(GapAnalysisRun.created_at))
        r_stmt = _apply_run_scope(r_stmt, actor)
        if not include_synthetic:
            r_stmt = r_stmt.where(GapAnalysisRun.is_synthetic.is_(False))
        latest = session.scalar(r_stmt)
        if latest is None:
            return []
        target_run_id = latest.id
    else:
        r_obj = session.get(GapAnalysisRun, target_run_id)
        if r_obj is None:
            raise AppError(
                code="GAP_RUN_NOT_FOUND",
                message="Gap analysis run not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        _ensure_run_accessible(actor, r_obj)

    stmt = select(RegionalGapSummary).where(RegionalGapSummary.run_id == target_run_id)
    if admin_level:
        stmt = stmt.where(RegionalGapSummary.admin_level == admin_level)
    if not include_synthetic:
        stmt = stmt.where(RegionalGapSummary.is_synthetic.is_(False))
    rows = list(session.scalars(stmt).all())
    reg_ids = {r.region_entity_id for r in rows}
    regs = {
        e.id: e
        for e in session.scalars(
            select(GeographicEntity).where(GeographicEntity.id.in_(reg_ids))
        ).all()
    } if reg_ids else {}
    return [_to_regional_item(r, regs.get(r.region_entity_id)) for r in rows]


def get_gap_features_geojson(
    session: Session,
    actor: User,
    *,
    run_id: uuid.UUID | None = None,
    facility_category_code: str | None = None,
    include_synthetic: bool = True,
) -> dict[str, Any]:
    target_run_id = run_id
    if target_run_id is None:
        r_stmt = select(GapAnalysisRun).order_by(desc(GapAnalysisRun.created_at))
        r_stmt = _apply_run_scope(r_stmt, actor)
        if not include_synthetic:
            r_stmt = r_stmt.where(GapAnalysisRun.is_synthetic.is_(False))
        latest = session.scalar(r_stmt)
        if latest is None:
            return {"type": "FeatureCollection", "features": []}
        target_run_id = latest.id
    else:
        r_obj = session.get(GapAnalysisRun, target_run_id)
        if r_obj is None:
            raise AppError(
                code="GAP_RUN_NOT_FOUND",
                message="Gap analysis run not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        _ensure_run_accessible(actor, r_obj)

    stmt = select(VillageInfrastructureGap).where(VillageInfrastructureGap.run_id == target_run_id)
    if facility_category_code:
        stmt = stmt.where(
            VillageInfrastructureGap.facility_category_code == facility_category_code
        )
    rows = list(session.scalars(stmt).all())
    if not rows:
        return {"type": "FeatureCollection", "features": []}

    # Aggregate worst finding/severity per village if multiple categories present
    by_v: dict[uuid.UUID, list[VillageInfrastructureGap]] = defaultdict(list)
    for r in rows:
        by_v[r.village_id].append(r)

    v_ids = list(by_v.keys())
    villages = {
        v.id: v
        for v in session.scalars(
            select(GeographicEntity).where(GeographicEntity.id.in_(v_ids))
        ).all()
    }

    priority_rank = {
        "confirmed_gap": 4,
        "suspected_gap": 3,
        "not_assessed": 2,
        "insufficient_data": 1,
        "no_identified_gap": 0,
    }
    features: list[dict[str, Any]] = []
    for vid, v_gaps in by_v.items():
        v = villages.get(vid)
        if v is None:
            continue
        geom_obj = v.boundary_simplified_geom or v.boundary_geom or v.centroid_geom
        if geom_obj is None:
            continue
        top = max(
            v_gaps,
            key=lambda g: (
                priority_rank.get(g.finding_status, 0),
                float(g.severity_score if g.severity_score is not None else -1.0),
            ),
        )
        features.append(
            {
                "type": "Feature",
                "id": str(v.id),
                "geometry": mapping(to_shape(geom_obj)),
                "properties": {
                    "id": str(v.id),
                    "village_name": v.official_name,
                    "lgd_code": v.lgd_code,
                    "top_category": top.facility_category_code,
                    "finding_status": top.finding_status,
                    "gap_type": top.gap_type,
                    "severity_score": top.severity_score,
                    "severity_band": top.severity_band,
                    "confidence_tier": top.confidence_tier,
                    "confirmed_count": sum(
                        1 for g in v_gaps if g.finding_status == "confirmed_gap"
                    ),
                    "suspected_count": sum(
                        1 for g in v_gaps if g.finding_status == "suspected_gap"
                    ),
                    "insufficient_count": sum(
                        1 for g in v_gaps if g.finding_status == "insufficient_data"
                    ),
                    "is_synthetic": v.is_synthetic,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def get_gap_dashboard_summary(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> GapDashboardSummaryResponse:
    r_stmt = select(GapAnalysisRun).order_by(desc(GapAnalysisRun.created_at))
    r_stmt = _apply_run_scope(r_stmt, actor)
    if not include_synthetic:
        r_stmt = r_stmt.where(GapAnalysisRun.is_synthetic.is_(False))
    runs = list(session.scalars(r_stmt).all())

    meth = _resolve_methodology(session, None)
    latest_summary: GapRunSummaryResponse | None = None
    epistemic: dict[str, int] = {}
    gap_types: dict[str, int] = {}
    sev_bands: dict[str, int] = {}

    if runs:
        latest = runs[0]
        lm = session.get(GapMethodologyVersion, latest.methodology_version_id) or meth
        latest_summary = _to_run_summary(latest, lm)
        sjson = latest.summary_json or {}
        epistemic = dict(sjson.get("epistemic_counts", {}))
        gap_types = dict(sjson.get("gap_type_counts", {}))
        sev_bands = dict(sjson.get("severity_band_counts", {}))

    kh_geo = session.scalar(
        select(func.count(GeographicEntity.id)).where(
            GeographicEntity.is_active.is_(True),
            GeographicEntity.is_synthetic.is_(False),
            or_(
                GeographicEntity.lgd_code == "386",
                GeographicEntity.official_name.ilike("%khordha%"),
            ),
        )
    ) or 0
    kh_gaps = session.scalar(
        select(func.count(VillageInfrastructureGap.id)).where(
            VillageInfrastructureGap.is_synthetic.is_(False)
        )
    ) or 0

    return GapDashboardSummaryResponse(
        total_runs=len(runs),
        active_methodology_version=meth.version_code,
        active_terrain_profile=meth.terrain_profile,
        latest_run=latest_summary,
        epistemic_counts=epistemic,
        gap_type_counts=gap_types,
        severity_band_counts=sev_bands,
        khordha_status={
            "district": "Khordha",
            "state": "Odisha",
            "lgd_code": "386",
            "non_synthetic_khordha_geo_entities": int(kh_geo),
            "non_synthetic_gap_evaluations": int(kh_gaps),
            "zero_fabricated_data_policy": "enforced",
        },
    )
