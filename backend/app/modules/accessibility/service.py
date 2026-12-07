"""Domain services for Phase 6 road network management, routing, service areas & E2SFCA."""

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import status
from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import mapping
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.accessibility import (
    AccessibilityAnalysisRun,
    AccessibilityMethodologyVersion,
    FacilityServiceArea,
    NetworkTopologyReport,
    RoadJunction,
    RoadNetworkDataset,
    RoadSegment,
    VillageAccessibilityResult,
)
from app.models.assessment import PopulationObservation
from app.models.auth import User
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility
from app.modules.accessibility.road_ingestion import ingest_road_geojson
from app.modules.accessibility.routing_engine import (
    RoadNetworkGraph,
    build_explainability_payload,
    build_road_graph,
    build_service_area_polygon,
    decay_weight,
    geodesic_distance_m,
)
from app.modules.accessibility.schemas import (
    AccessibilityDashboardSummaryResponse,
    AccessibilityMethodologyCreateRequest,
    AccessibilityMethodologyItem,
    AccessibilityRunRequest,
    AccessibilityRunResponse,
    FacilityServiceAreaItem,
    NetworkTopologyReportItem,
    RoadIngestionResponse,
    RoadNetworkDatasetItem,
    RoadSegmentItem,
    RouteCalculationRequest,
    RouteCalculationResponse,
    VillageAccessibilityItem,
)
from app.modules.auth.service import record_audit_log
from app.modules.infrastructure.service import (
    _get_assigned_region_entity_ids,
    ensure_facility_accessible,
    ensure_geo_entity_accessible,
    is_platform_global_actor,
)

ROUTING_ENGINE_LABEL = "pgRouting-Aligned PostGIS Graph Engine (Option A)"
ROUTING_ENGINE_RATIONALE = (
    "Selected Option A (PostGIS + pgRouting-compatible topological schema executed via "
    "deterministic SQL-filtered Dijkstra/Isochrone engine) over Valhalla: $0 license/hosting cost, "
    "zero extra C++ tile-compilation sidecars, full multi-tenant organization isolation, dynamic "
    "per-segment road condition/monsoon rules, and seamless SQL pgRouting extension compatibility."
)


def _apply_dataset_scope(stmt: Any, session: Session, actor: User) -> Any:
    if is_platform_global_actor(actor):
        return stmt
    conds = []
    if actor.organization_id is not None:
        conds.append(RoadNetworkDataset.organization_id == actor.organization_id)
    conds.append(RoadNetworkDataset.organization_id.is_(None))
    return stmt.where(or_(*conds))


def _allowed_region_entity_subquery(session: Session, actor: User):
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
    allowed_subq = _allowed_region_entity_subquery(session, actor)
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
    allowed_subq = _allowed_region_entity_subquery(session, actor)
    if allowed_subq is False:
        return stmt.where(Facility.id.is_(None))
    if allowed_subq is not None:
        stmt = stmt.where(Facility.geographic_entity_id.in_(allowed_subq))
    return stmt


def _to_topology_item(rep: NetworkTopologyReport) -> NetworkTopologyReportItem:
    return NetworkTopologyReportItem(
        id=rep.id,
        dataset_id=rep.dataset_id,
        total_segments=rep.total_segments,
        valid_segments=rep.valid_segments,
        rejected_segments=rep.rejected_segments,
        duplicate_segments=rep.duplicate_segments,
        snapped_endpoints=rep.snapped_endpoints,
        junction_count=rep.junction_count,
        connected_components_count=rep.connected_components_count,
        largest_component_segments=rep.largest_component_segments,
        isolated_segments_count=rep.isolated_segments_count,
        connectivity_ratio_pct=rep.connectivity_ratio_pct,
        rejections=list(rep.rejections_json or []),
        notes=list(rep.notes_json or []),
        generated_at=rep.generated_at,
    )


def _to_dataset_item(
    ds: RoadNetworkDataset, rep: NetworkTopologyReport | None = None
) -> RoadNetworkDatasetItem:
    return RoadNetworkDatasetItem(
        id=ds.id,
        organization_id=ds.organization_id,
        region_entity_id=ds.region_entity_id,
        dataset_code=ds.dataset_code,
        name=ds.name,
        version_number=ds.version_number,
        version_label=ds.version_label,
        source_name=ds.source_name,
        source_type=ds.source_type,
        publication_date=ds.publication_date,
        license_info=ds.license_info,
        source_crs=ds.source_crs,
        snap_tolerance_meters=ds.snap_tolerance_meters,
        epistemic_classification=ds.epistemic_classification,
        topology_status=ds.topology_status,
        is_active=ds.is_active,
        is_synthetic=ds.is_synthetic,
        created_at=ds.created_at,
        latest_topology_report=_to_topology_item(rep) if rep else None,
    )


def _to_methodology_item(m: AccessibilityMethodologyVersion) -> AccessibilityMethodologyItem:
    return AccessibilityMethodologyItem(
        id=m.id,
        version_code=m.version_code,
        name=m.name,
        description=m.description,
        travel_modes=dict(m.travel_modes_json or {}),
        category_thresholds=dict(m.category_thresholds_json or {}),
        e2sfca_config=dict(m.e2sfca_config_json or {}),
        is_active=m.is_active,
        is_default=m.is_default,
        created_at=m.created_at,
    )


def _resolve_methodology(
    session: Session, version_code: str | None = None
) -> AccessibilityMethodologyVersion:
    if version_code:
        m = session.scalar(
            select(AccessibilityMethodologyVersion).where(
                AccessibilityMethodologyVersion.version_code == version_code
            )
        )
    else:
        m = session.scalar(
            select(AccessibilityMethodologyVersion)
            .where(AccessibilityMethodologyVersion.is_default.is_(True))
            .order_by(AccessibilityMethodologyVersion.created_at.desc())
        )
    if m is None:
        raise AppError(
            code="ACCESSIBILITY_METHODOLOGY_NOT_FOUND",
            message="Requested accessibility methodology version was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return m


def _resolve_dataset(
    session: Session,
    actor: User,
    dataset_id: uuid.UUID | None,
    *,
    include_synthetic: bool = True,
) -> RoadNetworkDataset | None:
    if dataset_id is not None:
        ds = session.get(RoadNetworkDataset, dataset_id)
        if ds is None:
            raise AppError(
                code="ROAD_DATASET_NOT_FOUND",
                message="Road network dataset was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if (
            not is_platform_global_actor(actor)
            and ds.organization_id is not None
            and ds.organization_id != actor.organization_id
        ):
            raise AppError(
                code="FORBIDDEN_ORGANIZATION_SCOPE",
                message="You cannot access road networks outside your organization.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return ds

    stmt = _apply_dataset_scope(
        select(RoadNetworkDataset).where(RoadNetworkDataset.is_active.is_(True)),
        session,
        actor,
    )
    if not include_synthetic:
        stmt = stmt.where(RoadNetworkDataset.is_synthetic.is_(False))
    stmt = stmt.order_by(RoadNetworkDataset.created_at.desc())
    return session.scalar(stmt)


def _load_graph_for_dataset(
    session: Session,
    *,
    dataset: RoadNetworkDataset,
    travel_mode: str,
    season_mode: str,
    methodology: AccessibilityMethodologyVersion,
) -> RoadNetworkGraph:
    junctions = list(
        session.scalars(
            select(RoadJunction).where(RoadJunction.dataset_id == dataset.id)
        ).all()
    )
    segments = list(
        session.scalars(
            select(RoadSegment).where(RoadSegment.dataset_id == dataset.id)
        ).all()
    )
    j_xy: dict[uuid.UUID, tuple[float, float]] = {}
    for j in junctions:
        pt = to_shape(j.geom)
        j_xy[j.id] = (float(pt.x), float(pt.y))

    seg_coords: dict[uuid.UUID, list[tuple[float, float]]] = {}
    for s in segments:
        line = to_shape(s.geom)
        seg_coords[s.id] = [(float(c[0]), float(c[1])) for c in line.coords]

    return build_road_graph(
        junctions=junctions,
        segments=segments,
        junction_xy_lookup=j_xy,
        segment_coords_lookup=seg_coords,
        travel_mode=travel_mode,
        season_mode=season_mode,
        travel_modes_config=methodology.travel_modes_json or {},
    )


def _entity_representative_point(entity: GeographicEntity) -> tuple[float, float] | None:
    if entity.centroid_geom is not None:
        pt = to_shape(entity.centroid_geom)
        return float(pt.x), float(pt.y)
    if entity.boundary_geom is not None:
        c = to_shape(entity.boundary_geom).centroid
        return float(c.x), float(c.y)
    return None


def _facility_capacity_summary(fac: Facility) -> dict[str, Any]:
    metrics = {
        m.metric_key: m.numeric_value
        for m in fac.capacity_metrics
        if m.numeric_value is not None
    }
    return {
        "metrics": metrics,
        "operational_status": fac.operational_status,
        "physical_condition": fac.physical_condition,
        "verification_status": fac.verification_status,
    }


def _facility_supply_value(fac: Facility, preferred_keys: list[str]) -> float | None:
    by_key = {
        m.metric_key: m.numeric_value
        for m in fac.capacity_metrics
        if m.numeric_value is not None
    }
    for key in preferred_keys:
        if key in by_key and by_key[key] and float(by_key[key]) > 0:
            if key == "classrooms":
                return float(by_key[key]) * 30.0
            return float(by_key[key])
    return None


def _latest_population_for_village(
    session: Session, village_id: uuid.UUID, include_synthetic: bool
) -> tuple[PopulationObservation | None, bool]:
    stmt = select(PopulationObservation).where(
        PopulationObservation.geographic_entity_id == village_id,
        PopulationObservation.is_active.is_(True),
    )
    if not include_synthetic:
        stmt = stmt.where(PopulationObservation.is_synthetic.is_(False))
    stmt = stmt.order_by(
        PopulationObservation.reference_year.desc(),
        PopulationObservation.created_at.desc(),
    )
    pop = session.scalar(stmt)
    if pop is None:
        return None, False
    age = datetime.now(UTC).year - pop.reference_year
    outdated = age > 5 or pop.epistemic_classification == "official_outdated"
    return pop, outdated


# ---------------------------------------------------------------------------
# Road Network & Methodology Endpoints
# ---------------------------------------------------------------------------
def list_road_datasets(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> list[RoadNetworkDatasetItem]:
    stmt = _apply_dataset_scope(select(RoadNetworkDataset), session, actor)
    if not include_synthetic:
        stmt = stmt.where(RoadNetworkDataset.is_synthetic.is_(False))
    datasets = list(session.scalars(stmt.order_by(RoadNetworkDataset.created_at.desc())).all())
    out: list[RoadNetworkDatasetItem] = []
    for ds in datasets:
        rep = session.scalar(
            select(NetworkTopologyReport)
            .where(NetworkTopologyReport.dataset_id == ds.id)
            .order_by(NetworkTopologyReport.generated_at.desc())
        )
        out.append(_to_dataset_item(ds, rep))
    return out


def get_network_topology(
    session: Session,
    actor: User,
    *,
    dataset_id: uuid.UUID,
) -> NetworkTopologyReportItem:
    stmt = _apply_dataset_scope(
        select(RoadNetworkDataset).where(RoadNetworkDataset.id == dataset_id),
        session,
        actor,
    )
    dataset = session.scalar(stmt)
    if dataset is None:
        raise AppError(
            code="ROAD_DATASET_NOT_FOUND",
            message="Road network dataset not found or outside the actor scope.",
            status_code=404,
        )
    report = session.scalar(
        select(NetworkTopologyReport)
        .where(NetworkTopologyReport.dataset_id == dataset_id)
        .order_by(NetworkTopologyReport.generated_at.desc())
    )
    if report is None:
        raise AppError(
            code="TOPOLOGY_REPORT_NOT_FOUND",
            message="No topology validation report exists for this road dataset.",
            status_code=404,
        )
    return _to_topology_item(report)


def upload_road_dataset(
    session: Session,
    *,
    actor: User,
    raw_bytes: bytes,
    dataset_code: str,
    name: str,
    source_name: str,
    source_type: str,
    license_info: str,
    publication_date: date | None,
    epistemic_classification: str,
    snap_tolerance_meters: float,
    region_entity_id: uuid.UUID | None,
    source_crs: str,
    is_synthetic: bool,
    ip_address: str | None = None,
) -> RoadIngestionResponse:
    if region_entity_id is not None:
        ent = session.get(GeographicEntity, region_entity_id)
        if ent is None:
            raise AppError(
                code="GEO_ENTITY_NOT_FOUND",
                message="Target region entity not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        ensure_geo_entity_accessible(session, actor, ent)

    try:
        ds, report = ingest_road_geojson(
            session,
            raw_bytes=raw_bytes,
            organization_id=actor.organization_id,
            region_entity_id=region_entity_id,
            dataset_code=dataset_code.strip(),
            name=name.strip(),
            source_name=source_name.strip(),
            source_type=source_type,
            license_info=license_info.strip(),
            publication_date=publication_date,
            epistemic_classification=epistemic_classification,
            snap_tolerance_meters=snap_tolerance_meters,
            is_synthetic=is_synthetic,
            actor_user_id=actor.id,
            source_crs=source_crs.strip() or "EPSG:4326",
        )
    except ValueError as exc:
        session.rollback()
        raise AppError(
            code="INVALID_ROAD_GEOJSON",
            message=str(exc),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="accessibility.road_dataset_ingested",
        resource_type="road_network_dataset",
        resource_id=str(ds.id),
        details={
            "dataset_code": ds.dataset_code,
            "version": ds.version_label,
            "valid_segments": report.valid_segments,
            "rejected_segments": report.rejected_segments,
            "components": report.connected_components_count,
            "is_synthetic": ds.is_synthetic,
        },
        ip_address=ip_address,
    )
    session.commit()
    return RoadIngestionResponse(
        dataset=_to_dataset_item(ds, report),
        topology_report=_to_topology_item(report),
    )


def list_road_segments(
    session: Session,
    actor: User,
    *,
    dataset_id: uuid.UUID | None = None,
    road_class: str | None = None,
    surface_type: str | None = None,
    include_synthetic: bool = True,
    limit: int = 200,
) -> list[RoadSegmentItem]:
    ds = _resolve_dataset(session, actor, dataset_id, include_synthetic=include_synthetic)
    if ds is None:
        return []
    stmt = select(RoadSegment).where(RoadSegment.dataset_id == ds.id)
    if road_class:
        stmt = stmt.where(RoadSegment.road_class == road_class)
    if surface_type:
        stmt = stmt.where(RoadSegment.surface_type == surface_type)
    if not include_synthetic:
        stmt = stmt.where(RoadSegment.is_synthetic.is_(False))
    rows = list(session.scalars(stmt.limit(min(500, limit))).all())
    return [
        RoadSegmentItem(
            id=r.id,
            dataset_id=r.dataset_id,
            external_segment_id=r.external_segment_id,
            name=r.name,
            road_class=r.road_class,
            surface_type=r.surface_type,
            physical_condition=r.physical_condition,
            width_m=r.width_m,
            length_m=r.length_m,
            one_way=r.one_way,
            has_bridge_or_culvert=r.has_bridge_or_culvert,
            seasonal_restricted=r.seasonal_restricted,
            monsoon_passable=r.monsoon_passable,
            allowed_modes=list(r.allowed_modes_json or []),
            component_id=r.component_id,
            source_name=r.source_name,
            epistemic_classification=r.epistemic_classification,
            is_valid_topology=r.is_valid_topology,
        )
        for r in rows
    ]


def get_road_features_geojson(
    session: Session,
    actor: User,
    *,
    dataset_id: uuid.UUID | None = None,
    include_synthetic: bool = True,
    limit: int = 500,
) -> dict[str, Any]:
    ds = _resolve_dataset(session, actor, dataset_id, include_synthetic=include_synthetic)
    if ds is None:
        return {"type": "FeatureCollection", "features": []}

    stmt = select(RoadSegment).where(RoadSegment.dataset_id == ds.id)
    if not include_synthetic:
        stmt = stmt.where(RoadSegment.is_synthetic.is_(False))
    rows = list(session.scalars(stmt.limit(min(1000, limit))).all())
    features = []
    for r in rows:
        features.append(
            {
                "type": "Feature",
                "id": str(r.id),
                "geometry": mapping(to_shape(r.geom)),
                "properties": {
                    "id": str(r.id),
                    "dataset_id": str(r.dataset_id),
                    "name": r.name or "Unnamed Road",
                    "road_class": r.road_class,
                    "surface_type": r.surface_type,
                    "physical_condition": r.physical_condition,
                    "length_m": r.length_m,
                    "monsoon_passable": r.monsoon_passable,
                    "component_id": r.component_id,
                    "is_synthetic": r.is_synthetic,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def list_accessibility_methodology_versions(session: Session) -> list[AccessibilityMethodologyItem]:
    rows = list(
        session.scalars(
            select(AccessibilityMethodologyVersion).order_by(
                AccessibilityMethodologyVersion.created_at.desc()
            )
        ).all()
    )
    return [_to_methodology_item(r) for r in rows]


def create_accessibility_methodology_version(
    session: Session,
    *,
    actor: User,
    payload: AccessibilityMethodologyCreateRequest,
    ip_address: str | None = None,
) -> AccessibilityMethodologyItem:
    dup = session.scalar(
        select(AccessibilityMethodologyVersion).where(
            AccessibilityMethodologyVersion.version_code == payload.version_code
        )
    )
    if dup is not None:
        raise AppError(
            code="METHODOLOGY_VERSION_EXISTS",
            message=f"Methodology version '{payload.version_code}' already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )
    base = _resolve_methodology(session, payload.clone_from_version_code)

    if payload.make_default:
        existing_defaults = session.scalars(
            select(AccessibilityMethodologyVersion).where(
                AccessibilityMethodologyVersion.is_default.is_(True)
            )
        ).all()
        for row in existing_defaults:
            row.is_default = False

    new_ver = AccessibilityMethodologyVersion(
        version_code=payload.version_code,
        name=payload.name,
        description=payload.description,
        travel_modes_json=(
            payload.travel_modes
            if payload.travel_modes is not None
            else json.loads(json.dumps(base.travel_modes_json))
        ),
        category_thresholds_json=(
            payload.category_thresholds
            if payload.category_thresholds is not None
            else json.loads(json.dumps(base.category_thresholds_json))
        ),
        e2sfca_config_json=(
            payload.e2sfca_config
            if payload.e2sfca_config is not None
            else json.loads(json.dumps(base.e2sfca_config_json))
        ),
        is_active=True,
        is_default=payload.make_default,
        created_by=actor.id,
    )
    session.add(new_ver)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="accessibility.methodology_created",
        resource_type="accessibility_methodology_version",
        resource_id=str(new_ver.id),
        details={"version_code": new_ver.version_code, "make_default": payload.make_default},
        ip_address=ip_address,
    )
    session.commit()
    return _to_methodology_item(new_ver)


# ---------------------------------------------------------------------------
# Routing & Point-to-Point / Nearest-Facility Analysis
# ---------------------------------------------------------------------------
def _evaluate_village_to_facility_route(
    *,
    village: GeographicEntity,
    village_pt: tuple[float, float] | None,
    candidate_facilities: list[Facility],
    category_code: str,
    graph: RoadNetworkGraph | None,
    dataset: RoadNetworkDataset | None,
    methodology: AccessibilityMethodologyVersion,
    travel_mode: str,
    season_mode: str,
    max_snap_distance_m: float,
    population_total: int | None,
    pop_ref_year: int | None,
    pop_outdated: bool,
) -> dict[str, Any]:
    now_iso = datetime.now(UTC).isoformat()
    limitations: list[str] = [
        "Travel times are modeled speeds by road class/surface/season, "
        "not observed field travel logs."
    ]
    if pop_outdated:
        limitations.append(
            f"Village population baseline references {pop_ref_year} (outdated baseline)."
        )

    if village_pt is None:
        limitations.append(
            "Village lacks centroid or polygon geometry; spatial distance unavailable."
        )
        return {
            "nearest_facility": None,
            "state": "insufficient_data",
            "straight_line_m": None,
            "network_m": None,
            "time_min": None,
            "speed_kmh": None,
            "orig_snap_m": None,
            "dest_snap_m": None,
            "route_available": False,
            "route_geom": None,
            "confidence_score": 0.15,
            "confidence_tier": "insufficient",
            "limitations": limitations,
            "explainability": build_explainability_payload(
                origin_village_id=str(village.id),
                origin_village_name=village.official_name,
                destination_facility_id=None,
                destination_facility_name=None,
                facility_category_code=category_code,
                network_dataset_code=dataset.dataset_code if dataset else None,
                network_dataset_version=dataset.version_label if dataset else None,
                network_calculation_method="straight_line_and_graph_dijkstra",
                travel_mode=travel_mode,
                season_mode=season_mode,
                straight_line_distance_m=None,
                network_distance_m=None,
                estimated_travel_time_min=None,
                assumed_speed_kmh=None,
                population_reference_year=pop_ref_year,
                facility_capacity_summary={},
                calculated_at_iso=now_iso,
                methodology_version_code=methodology.version_code,
                source_provenance=[dataset.source_name] if dataset else [],
                confidence_score=0.15,
                confidence_tier="insufficient",
                limitations=limitations,
            ),
        }

    # Filter facilities with valid Point geometry & operational availability
    geolocated_facs: list[tuple[Facility, tuple[float, float], float]] = []
    for fac in candidate_facilities:
        if fac.location_geom is None or not fac.is_active:
            continue
        if fac.operational_status in {"permanently_closed", "under_construction"}:
            continue
        pt = to_shape(fac.location_geom)
        sl_m = geodesic_distance_m(village_pt[0], village_pt[1], float(pt.x), float(pt.y))
        geolocated_facs.append((fac, (float(pt.x), float(pt.y)), sl_m))

    if not geolocated_facs:
        limitations.append(
            f"No operational geolocated facilities found in category '{category_code}'."
        )
        return {
            "nearest_facility": None,
            "state": "insufficient_data",
            "straight_line_m": None,
            "network_m": None,
            "time_min": None,
            "speed_kmh": None,
            "orig_snap_m": None,
            "dest_snap_m": None,
            "route_available": False,
            "route_geom": None,
            "confidence_score": 0.2,
            "confidence_tier": "insufficient",
            "limitations": limitations,
            "explainability": build_explainability_payload(
                origin_village_id=str(village.id),
                origin_village_name=village.official_name,
                destination_facility_id=None,
                destination_facility_name=None,
                facility_category_code=category_code,
                network_dataset_code=dataset.dataset_code if dataset else None,
                network_dataset_version=dataset.version_label if dataset else None,
                network_calculation_method="straight_line_and_graph_dijkstra",
                travel_mode=travel_mode,
                season_mode=season_mode,
                straight_line_distance_m=None,
                network_distance_m=None,
                estimated_travel_time_min=None,
                assumed_speed_kmh=None,
                population_reference_year=pop_ref_year,
                facility_capacity_summary={},
                calculated_at_iso=now_iso,
                methodology_version_code=methodology.version_code,
                source_provenance=[dataset.source_name] if dataset else [],
                confidence_score=0.2,
                confidence_tier="insufficient",
                limitations=limitations,
            ),
        }

    # Baseline straight-line nearest
    geolocated_facs.sort(key=lambda item: item[2])
    sl_nearest_fac, _, sl_nearest_m = geolocated_facs[0]

    if graph is None or dataset is None or not graph.all_edges:
        limitations.append(
            "No valid active road network graph available; only straight-line distance computed."
        )
        return {
            "nearest_facility": sl_nearest_fac,
            "state": "unverified_network",
            "straight_line_m": sl_nearest_m,
            "network_m": None,
            "time_min": None,
            "speed_kmh": None,
            "orig_snap_m": None,
            "dest_snap_m": None,
            "route_available": False,
            "route_geom": None,
            "confidence_score": 0.30,
            "confidence_tier": "low",
            "limitations": limitations,
            "explainability": build_explainability_payload(
                origin_village_id=str(village.id),
                origin_village_name=village.official_name,
                destination_facility_id=str(sl_nearest_fac.id),
                destination_facility_name=sl_nearest_fac.facility_name,
                facility_category_code=category_code,
                network_dataset_code=dataset.dataset_code if dataset else None,
                network_dataset_version=dataset.version_label if dataset else None,
                network_calculation_method="straight_line_geodesic_only",
                travel_mode=travel_mode,
                season_mode=season_mode,
                straight_line_distance_m=sl_nearest_m,
                network_distance_m=None,
                estimated_travel_time_min=None,
                assumed_speed_kmh=None,
                population_reference_year=pop_ref_year,
                facility_capacity_summary=_facility_capacity_summary(sl_nearest_fac),
                calculated_at_iso=now_iso,
                methodology_version_code=methodology.version_code,
                source_provenance=[
                    getattr(sl_nearest_fac, "source_name", "facility_registry")
                ],
                confidence_score=0.30,
                confidence_tier="low",
                limitations=limitations,
            ),
        }

    orig_jid, orig_snap_m = graph.snap_point(village_pt[0], village_pt[1], max_snap_distance_m)
    if orig_jid is None:
        limitations.append(
            f"Village could not snap to routable road network within {int(max_snap_distance_m)}m "
            f"(nearest node {orig_snap_m}m)."
        )
        return {
            "nearest_facility": sl_nearest_fac,
            "state": "disconnected",
            "straight_line_m": sl_nearest_m,
            "network_m": None,
            "time_min": None,
            "speed_kmh": None,
            "orig_snap_m": orig_snap_m,
            "dest_snap_m": None,
            "route_available": False,
            "route_geom": None,
            "confidence_score": 0.35,
            "confidence_tier": "low",
            "limitations": limitations,
            "explainability": build_explainability_payload(
                origin_village_id=str(village.id),
                origin_village_name=village.official_name,
                destination_facility_id=str(sl_nearest_fac.id),
                destination_facility_name=sl_nearest_fac.facility_name,
                facility_category_code=category_code,
                network_dataset_code=dataset.dataset_code,
                network_dataset_version=dataset.version_label,
                network_calculation_method="straight_line_fallback_disconnected",
                travel_mode=travel_mode,
                season_mode=season_mode,
                straight_line_distance_m=sl_nearest_m,
                network_distance_m=None,
                estimated_travel_time_min=None,
                assumed_speed_kmh=None,
                population_reference_year=pop_ref_year,
                facility_capacity_summary=_facility_capacity_summary(sl_nearest_fac),
                calculated_at_iso=now_iso,
                methodology_version_code=methodology.version_code,
                source_provenance=[dataset.source_name],
                confidence_score=0.35,
                confidence_tier="low",
                limitations=limitations,
            ),
        }

    # Single-source Dijkstra from village across entire reachable component
    times_by_j, dists_by_j = graph.shortest_times_from(orig_jid)

    best_tuple: tuple[Facility, float, float, float, uuid.UUID, float] | None = None
    for fac, fpt, sl_m in geolocated_facs:
        dest_jid, dest_snap_m = graph.snap_point(fpt[0], fpt[1], max_snap_distance_m)
        if dest_jid is None or dest_jid not in times_by_j:
            continue
        t_min = round(times_by_j[dest_jid], 2)
        d_m = round(dists_by_j[dest_jid], 2)
        if best_tuple is None or t_min < best_tuple[1]:
            best_tuple = (fac, t_min, d_m, sl_m, dest_jid, float(dest_snap_m or 0.0))

    if best_tuple is None:
        limitations.append(
            "Origin village is connected locally, but no operational target facility is reachable "
            f"via passable {season_mode}-season {travel_mode} network edges."
        )
        return {
            "nearest_facility": sl_nearest_fac,
            "state": "disconnected",
            "straight_line_m": sl_nearest_m,
            "network_m": None,
            "time_min": None,
            "speed_kmh": None,
            "orig_snap_m": orig_snap_m,
            "dest_snap_m": None,
            "route_available": False,
            "route_geom": None,
            "confidence_score": 0.45,
            "confidence_tier": "low",
            "limitations": limitations,
            "explainability": build_explainability_payload(
                origin_village_id=str(village.id),
                origin_village_name=village.official_name,
                destination_facility_id=str(sl_nearest_fac.id),
                destination_facility_name=sl_nearest_fac.facility_name,
                facility_category_code=category_code,
                network_dataset_code=dataset.dataset_code,
                network_dataset_version=dataset.version_label,
                network_calculation_method="graph_dijkstra_no_path",
                travel_mode=travel_mode,
                season_mode=season_mode,
                straight_line_distance_m=sl_nearest_m,
                network_distance_m=None,
                estimated_travel_time_min=None,
                assumed_speed_kmh=None,
                population_reference_year=pop_ref_year,
                facility_capacity_summary=_facility_capacity_summary(sl_nearest_fac),
                calculated_at_iso=now_iso,
                methodology_version_code=methodology.version_code,
                source_provenance=[dataset.source_name],
                confidence_score=0.45,
                confidence_tier="low",
                limitations=limitations,
            ),
        }

    chosen_fac, time_min, net_m, sl_m, dest_jid, dest_snap_m = best_tuple
    path_res = graph.shortest_path(orig_jid, dest_jid, weight_by="time")
    route_geom = path_res[2] if path_res else None
    eff_speed = round((net_m / 1000.0) / (time_min / 60.0), 2) if time_min > 0 else None

    if orig_snap_m and orig_snap_m > 1500.0:
        limitations.append(
            f"Origin village snapped {round(orig_snap_m, 1)}m to road graph "
            "(>1500m possible unmapped spur)."
        )
    if dataset.topology_status != "validated":
        limitations.append(f"Road dataset topology status is '{dataset.topology_status}'.")

    state = (
        "outdated_input"
        if pop_outdated
        else ("unverified_network" if dataset.topology_status == "pending" else "calculated")
    )
    conf_score = (
        0.85
        if state == "calculated" and dataset.epistemic_classification == "official_verified"
        else 0.72
    )
    if pop_outdated or dataset.topology_status != "validated":
        conf_score = round(max(0.45, conf_score - 0.15), 2)
    conf_tier = "high" if conf_score >= 0.80 else ("medium" if conf_score >= 0.55 else "low")

    return {
        "nearest_facility": chosen_fac,
        "state": state,
        "straight_line_m": sl_m,
        "network_m": net_m,
        "time_min": time_min,
        "speed_kmh": eff_speed,
        "orig_snap_m": orig_snap_m,
        "dest_snap_m": dest_snap_m,
        "route_available": True,
        "route_geom": route_geom,
        "confidence_score": conf_score,
        "confidence_tier": conf_tier,
        "limitations": limitations,
        "explainability": build_explainability_payload(
            origin_village_id=str(village.id),
            origin_village_name=village.official_name,
            destination_facility_id=str(chosen_fac.id),
            destination_facility_name=chosen_fac.facility_name,
            facility_category_code=category_code,
            network_dataset_code=dataset.dataset_code,
            network_dataset_version=dataset.version_label,
            network_calculation_method="pgrouting_aligned_dijkstra_time_weighted",
            travel_mode=travel_mode,
            season_mode=season_mode,
            straight_line_distance_m=sl_m,
            network_distance_m=net_m,
            estimated_travel_time_min=time_min,
            assumed_speed_kmh=eff_speed,
            population_reference_year=pop_ref_year,
            facility_capacity_summary=_facility_capacity_summary(chosen_fac),
            calculated_at_iso=now_iso,
            methodology_version_code=methodology.version_code,
            source_provenance=[
                f"Road network: {dataset.source_name} ({dataset.version_label})",
                f"Facility: {chosen_fac.facility_name} ({chosen_fac.epistemic_classification})",
            ],
            confidence_score=conf_score,
            confidence_tier=conf_tier,
            limitations=limitations,
            extra={
                "origin_snap_distance_m": orig_snap_m,
                "dest_snap_distance_m": dest_snap_m,
                "speed_basis": (methodology.travel_modes_json or {}).get(
                    "speed_basis", "model_assumption"
                ),
            },
        ),
    }


def calculate_route(
    session: Session, *, actor: User, payload: RouteCalculationRequest
) -> RouteCalculationResponse:
    village = session.get(GeographicEntity, payload.origin_village_id)
    if village is None:
        raise AppError(
            code="VILLAGE_NOT_FOUND",
            message="Origin village not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    ensure_geo_entity_accessible(session, actor, village)

    methodology = _resolve_methodology(session, payload.methodology_version_code)
    dataset = _resolve_dataset(session, actor, payload.dataset_id, include_synthetic=True)

    candidates: list[Facility] = []
    cat_code = payload.facility_category_code or "healthcare"
    if payload.destination_facility_id is not None:
        fac = session.scalar(
            select(Facility)
            .options(selectinload(Facility.category), selectinload(Facility.capacity_metrics))
            .where(Facility.id == payload.destination_facility_id)
        )
        if fac is None:
            raise AppError(
                code="FACILITY_NOT_FOUND",
                message="Destination facility not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        ensure_facility_accessible(session, actor, fac)
        candidates = [fac]
        cat_code = fac.category.code
    else:
        fac_stmt = (
            select(Facility)
            .join(Facility.category)
            .options(selectinload(Facility.category), selectinload(Facility.capacity_metrics))
            .where(Facility.is_active.is_(True))
        )
        fac_stmt = _apply_facility_scope(fac_stmt, session, actor)
        if payload.facility_category_code:
            fac_stmt = fac_stmt.where(Facility.category.has(code=payload.facility_category_code))
        candidates = list(session.scalars(fac_stmt).all())

    graph = (
        _load_graph_for_dataset(
            session,
            dataset=dataset,
            travel_mode=payload.travel_mode,
            season_mode=payload.season_mode,
            methodology=methodology,
        )
        if dataset is not None
        else None
    )

    pop, pop_outdated = _latest_population_for_village(session, village.id, include_synthetic=True)
    eval_res = _evaluate_village_to_facility_route(
        village=village,
        village_pt=_entity_representative_point(village),
        candidate_facilities=candidates,
        category_code=cat_code,
        graph=graph,
        dataset=dataset,
        methodology=methodology,
        travel_mode=payload.travel_mode,
        season_mode=payload.season_mode,
        max_snap_distance_m=payload.max_snap_distance_m,
        population_total=pop.total_population if pop else None,
        pop_ref_year=pop.reference_year if pop else None,
        pop_outdated=pop_outdated,
    )

    dest_fac = eval_res["nearest_facility"]
    rgeom = eval_res["route_geom"]
    return RouteCalculationResponse(
        origin_village_id=village.id,
        origin_village_name=village.official_name,
        destination_facility_id=dest_fac.id if dest_fac else None,
        destination_facility_name=dest_fac.facility_name if dest_fac else None,
        facility_category_code=cat_code,
        state=eval_res["state"],
        travel_mode=payload.travel_mode,
        season_mode=payload.season_mode,
        straight_line_distance_m=eval_res["straight_line_m"],
        network_distance_m=eval_res["network_m"],
        estimated_travel_time_min=eval_res["time_min"],
        assumed_speed_kmh=eval_res["speed_kmh"],
        origin_snap_distance_m=eval_res["orig_snap_m"],
        dest_snap_distance_m=eval_res["dest_snap_m"],
        route_available=eval_res["route_available"],
        route_geojson=mapping(rgeom) if rgeom is not None else None,
        limitations=eval_res["limitations"],
        explainability=eval_res["explainability"],
    )


# ---------------------------------------------------------------------------
# Full Regional/Village Accessibility & Service Area Run + E2SFCA
# ---------------------------------------------------------------------------
def run_accessibility_analysis(
    session: Session,
    *,
    actor: User,
    payload: AccessibilityRunRequest,
    ip_address: str | None = None,
) -> AccessibilityRunResponse:
    methodology = _resolve_methodology(session, payload.methodology_version_code)
    dataset = _resolve_dataset(
        session, actor, payload.dataset_id, include_synthetic=payload.include_synthetic
    )

    region: GeographicEntity | None = None
    if payload.region_entity_id is not None:
        region = session.get(GeographicEntity, payload.region_entity_id)
        if region is None:
            raise AppError(
                code="GEO_ENTITY_NOT_FOUND",
                message="Target region not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        ensure_geo_entity_accessible(session, actor, region)

    target_org_id = (
        region.organization_id
        if region is not None and region.organization_id is not None
        else (
            dataset.organization_id
            if dataset is not None and dataset.organization_id is not None
            else actor.organization_id
        )
    )

    v_stmt = select(GeographicEntity).where(
        GeographicEntity.admin_level == "village",
        GeographicEntity.is_active.is_(True),
    )
    v_stmt = _apply_geo_scope(v_stmt, session, actor)
    if not payload.include_synthetic:
        v_stmt = v_stmt.where(GeographicEntity.is_synthetic.is_(False))
    if payload.region_entity_id is not None:
        # Filter child villages belonging to selected region or itself
        v_stmt = v_stmt.where(
            or_(
                GeographicEntity.id == payload.region_entity_id,
                GeographicEntity.parent_id == payload.region_entity_id,
                GeographicEntity.district_id == payload.region_entity_id,
                GeographicEntity.state_id == payload.region_entity_id,
                GeographicEntity.hierarchy_path.contains(str(payload.region_entity_id)),
            )
        )
    villages = list(session.scalars(v_stmt).all())

    # Resolve child villages via descendant tree if needed for block/GP scopes
    if payload.region_entity_id is not None and not villages:
        all_v_stmt = select(GeographicEntity).where(
            GeographicEntity.admin_level == "village", GeographicEntity.is_active.is_(True)
        )
        all_v_stmt = _apply_geo_scope(all_v_stmt, session, actor)
        if not payload.include_synthetic:
            all_v_stmt = all_v_stmt.where(GeographicEntity.is_synthetic.is_(False))
        reg_ent = session.get(GeographicEntity, payload.region_entity_id)
        if reg_ent is not None:
            villages = [
                v
                for v in session.scalars(all_v_stmt).all()
                if reg_ent.official_name in (v.hierarchy_path or "")
            ]

    cat_code = payload.facility_category_code or "healthcare"
    thresholds_cfg = methodology.category_thresholds_json or {}
    cat_cfg = thresholds_cfg.get(cat_code, {})
    eff_threshold = float(payload.threshold_minutes or cat_cfg.get("threshold_minutes", 30.0))

    f_stmt = (
        select(Facility)
        .join(Facility.category)
        .options(selectinload(Facility.category), selectinload(Facility.capacity_metrics))
        .where(Facility.is_active.is_(True))
    )
    f_stmt = _apply_facility_scope(f_stmt, session, actor)
    if not payload.include_synthetic:
        f_stmt = f_stmt.where(Facility.is_synthetic.is_(False))
    if payload.facility_category_code:
        f_stmt = f_stmt.where(Facility.category.has(code=cat_code))
    facilities = list(session.scalars(f_stmt).all())

    graph = (
        _load_graph_for_dataset(
            session,
            dataset=dataset,
            travel_mode=payload.travel_mode,
            season_mode=payload.season_mode,
            methodology=methodology,
        )
        if dataset is not None
        else None
    )

    run = AccessibilityAnalysisRun(
        organization_id=target_org_id,
        region_entity_id=payload.region_entity_id,
        dataset_id=dataset.id if dataset else None,
        methodology_version_id=methodology.id,
        travel_mode=payload.travel_mode,
        season_mode=payload.season_mode,
        facility_category_code=cat_code,
        threshold_minutes=eff_threshold,
        status="completed",
        summary_json={},
        is_synthetic=payload.include_synthetic,
        run_by=actor.id,
    )
    session.add(run)
    session.flush()

    # Load village populations upfront
    village_pts: dict[uuid.UUID, tuple[float, float] | None] = {}
    village_pops: dict[uuid.UUID, tuple[PopulationObservation | None, bool]] = {}
    for v in villages:
        village_pts[v.id] = _entity_representative_point(v)
        village_pops[v.id] = _latest_population_for_village(
            session, v.id, payload.include_synthetic
        )

    # 1. Service Area Generation + E2SFCA Step 1 per operational facility
    e2sfca_cfg = methodology.e2sfca_config_json or {}
    decay_bands = e2sfca_cfg.get("decay_bands", [])
    scale_factor = float(e2sfca_cfg.get("scale_factor", 10000.0))
    cap_keys = list(
        e2sfca_cfg.get("capacity_metric_keys", ["beds", "student_capacity", "classrooms"])
    )

    fac_supply_ratios: dict[uuid.UUID, tuple[float, dict[uuid.UUID, float]]] = {}
    sa_items: list[FacilityServiceAreaItem] = []

    for fac in facilities:
        if fac.location_geom is None or fac.operational_status in {
            "permanently_closed",
            "under_construction",
        }:
            continue
        fpt = to_shape(fac.location_geom)
        flng, flat = float(fpt.x), float(fpt.y)
        sa_lims: list[str] = [
            f"Threshold ({eff_threshold} min) source: {cat_cfg.get('source', 'Methodology rule')} "
            f"[{cat_cfg.get('threshold_authority_type', 'gramlens_assessment_rule')}]."
        ]

        if graph is None or not graph.all_edges or dataset is None:
            sa_lims.append("No valid road network graph available; service-area polygon skipped.")
            sa_row = FacilityServiceArea(
                run_id=run.id,
                organization_id=target_org_id,
                facility_id=fac.id,
                facility_category_code=fac.category.code,
                travel_mode=payload.travel_mode,
                season_mode=payload.season_mode,
                threshold_minutes=eff_threshold,
                state="unverified_network",
                covered_villages_count=0,
                uncovered_villages_count=len(villages),
                disconnected_villages_count=len(villages),
                covered_population=None,
                area_sq_km=None,
                covered_village_ids_json=[],
                service_area_geom=None,
                limitations_json=sa_lims,
                explainability_json={"threshold_minutes": eff_threshold, "category_cfg": cat_cfg},
            )
            session.add(sa_row)
            session.flush()
            sa_items.append(
                FacilityServiceAreaItem(
                    id=sa_row.id,
                    run_id=run.id,
                    facility_id=fac.id,
                    facility_name=fac.facility_name,
                    facility_category_code=fac.category.code,
                    travel_mode=payload.travel_mode,
                    season_mode=payload.season_mode,
                    threshold_minutes=eff_threshold,
                    state="unverified_network",
                    covered_villages_count=0,
                    uncovered_villages_count=len(villages),
                    disconnected_villages_count=len(villages),
                    covered_population=None,
                    area_sq_km=None,
                    covered_village_ids=[],
                    service_area_geojson=None,
                    limitations=sa_lims,
                    explainability=sa_row.explainability_json,
                    generated_at=sa_row.generated_at,
                )
            )
            continue

        f_jid, _ = graph.snap_point(flng, flat, payload.max_snap_distance_m)
        if f_jid is None:
            sa_lims.append(
                f"Facility failed to snap to road network within "
                f"{int(payload.max_snap_distance_m)}m."
            )
            sa_row = FacilityServiceArea(
                run_id=run.id,
                organization_id=target_org_id,
                facility_id=fac.id,
                facility_category_code=fac.category.code,
                travel_mode=payload.travel_mode,
                season_mode=payload.season_mode,
                threshold_minutes=eff_threshold,
                state="disconnected",
                covered_villages_count=0,
                uncovered_villages_count=len(villages),
                disconnected_villages_count=len(villages),
                covered_population=None,
                area_sq_km=None,
                covered_village_ids_json=[],
                service_area_geom=None,
                limitations_json=sa_lims,
                explainability_json={"threshold_minutes": eff_threshold, "category_cfg": cat_cfg},
            )
            session.add(sa_row)
            session.flush()
            sa_items.append(
                FacilityServiceAreaItem(
                    id=sa_row.id,
                    run_id=run.id,
                    facility_id=fac.id,
                    facility_name=fac.facility_name,
                    facility_category_code=fac.category.code,
                    travel_mode=payload.travel_mode,
                    season_mode=payload.season_mode,
                    threshold_minutes=eff_threshold,
                    state="disconnected",
                    covered_villages_count=0,
                    uncovered_villages_count=len(villages),
                    disconnected_villages_count=len(villages),
                    covered_population=None,
                    area_sq_km=None,
                    covered_village_ids=[],
                    service_area_geojson=None,
                    limitations=sa_lims,
                    explainability=sa_row.explainability_json,
                    generated_at=sa_row.generated_at,
                )
            )
            continue

        mp_geom, area_km2, reach_times_by_j = build_service_area_polygon(
            graph=graph,
            facility_lng=flng,
            facility_lat=flat,
            facility_junction_id=f_jid,
            threshold_minutes=eff_threshold,
        )

        # Evaluate which villages fall inside service area
        covered_ids: list[str] = []
        disconnected_cnt = 0
        uncovered_cnt = 0
        pop_sum = 0
        has_any_pop = False
        has_missing_pop = False
        has_outdated_pop = False
        weighted_pop_demand = 0.0
        village_times_to_fac: dict[uuid.UUID, float] = {}

        for v in villages:
            vpt = village_pts[v.id]
            if vpt is None:
                disconnected_cnt += 1
                continue
            v_jid, _ = graph.snap_point(vpt[0], vpt[1], payload.max_snap_distance_m)
            if v_jid is None:
                disconnected_cnt += 1
                continue
            if v_jid in reach_times_by_j and reach_times_by_j[v_jid] <= eff_threshold:
                t_val = reach_times_by_j[v_jid]
                covered_ids.append(str(v.id))
                village_times_to_fac[v.id] = t_val
                pop_obs, p_old = village_pops[v.id]
                if pop_obs and pop_obs.total_population is not None:
                    has_any_pop = True
                    pop_sum += pop_obs.total_population
                    if p_old:
                        has_outdated_pop = True
                    w_val = decay_weight(t_val, eff_threshold, decay_bands)
                    weighted_pop_demand += pop_obs.total_population * w_val
                else:
                    has_missing_pop = True
            else:
                uncovered_cnt += 1

        if has_missing_pop:
            sa_lims.append(
                "One or more covered villages lack population observations "
                "(excluded from sum, not treated as zero)."
            )
        if has_outdated_pop:
            sa_lims.append("Population sum includes >5-year-old baseline(s).")

        supply_val = _facility_supply_value(fac, cap_keys)
        if supply_val is not None and weighted_pop_demand > 0:
            rj = (supply_val * scale_factor) / weighted_pop_demand
            fac_supply_ratios[fac.id] = (rj, village_times_to_fac)

        sa_state = (
            "outdated_input"
            if has_outdated_pop
            else ("calculated" if covered_ids else "disconnected")
        )
        sa_row = FacilityServiceArea(
            run_id=run.id,
            organization_id=target_org_id,
            facility_id=fac.id,
            facility_category_code=fac.category.code,
            travel_mode=payload.travel_mode,
            season_mode=payload.season_mode,
            threshold_minutes=eff_threshold,
            state=sa_state,
            covered_villages_count=len(covered_ids),
            uncovered_villages_count=uncovered_cnt,
            disconnected_villages_count=disconnected_cnt,
            covered_population=pop_sum if has_any_pop else None,
            area_sq_km=area_km2,
            covered_village_ids_json=covered_ids,
            service_area_geom=from_shape(mp_geom, srid=4326) if mp_geom else None,
            limitations_json=sa_lims,
            explainability_json={
                "threshold_minutes": eff_threshold,
                "category_threshold_meta": cat_cfg,
                "dataset_version": dataset.version_label,
                "travel_mode": payload.travel_mode,
                "season_mode": payload.season_mode,
            },
        )
        session.add(sa_row)
        session.flush()
        sa_items.append(
            FacilityServiceAreaItem(
                id=sa_row.id,
                run_id=run.id,
                facility_id=fac.id,
                facility_name=fac.facility_name,
                facility_category_code=fac.category.code,
                travel_mode=payload.travel_mode,
                season_mode=payload.season_mode,
                threshold_minutes=eff_threshold,
                state=sa_state,
                covered_villages_count=len(covered_ids),
                uncovered_villages_count=uncovered_cnt,
                disconnected_villages_count=disconnected_cnt,
                covered_population=sa_row.covered_population,
                area_sq_km=area_km2,
                covered_village_ids=covered_ids,
                service_area_geojson=mapping(mp_geom) if mp_geom else None,
                limitations=sa_lims,
                explainability=sa_row.explainability_json,
                generated_at=sa_row.generated_at,
            )
        )

    # 2. Per-Village Accessibility + E2SFCA Step 2
    v_items: list[VillageAccessibilityItem] = []
    within_thresh_cnt = 0
    disconnected_v_cnt = 0
    insufficient_cnt = 0
    doc_pop_total = 0
    doc_pop_covered = 0
    any_doc_pop = False

    for v in villages:
        pop_obs, pop_old = village_pops[v.id]
        pop_val = pop_obs.total_population if pop_obs else None
        pop_yr = pop_obs.reference_year if pop_obs else None
        if pop_val is not None:
            any_doc_pop = True
            doc_pop_total += pop_val

        eval_res = _evaluate_village_to_facility_route(
            village=v,
            village_pt=village_pts[v.id],
            candidate_facilities=facilities,
            category_code=cat_code,
            graph=graph,
            dataset=dataset,
            methodology=methodology,
            travel_mode=payload.travel_mode,
            season_mode=payload.season_mode,
            max_snap_distance_m=payload.max_snap_distance_m,
            population_total=pop_val,
            pop_ref_year=pop_yr,
            pop_outdated=pop_old,
        )

        # Compute E2SFCA index strictly when prerequisites hold
        e2sfca_score: float | None = None
        e2sfca_state = "insufficient_data"
        if eval_res["state"] in {"disconnected", "unverified_network"}:
            e2sfca_state = eval_res["state"]
        elif pop_val is None or not fac_supply_ratios:
            e2sfca_state = "insufficient_data"
            eval_res["limitations"].append(
                "E2SFCA omitted: missing village population or facility supply capacity metric."
            )
        else:
            acc_idx = 0.0
            for _, (rj, v_time_map) in fac_supply_ratios.items():
                if v.id in v_time_map:
                    w = decay_weight(v_time_map[v.id], eff_threshold, decay_bands)
                    acc_idx += rj * w
            e2sfca_score = round(acc_idx, 3)
            e2sfca_state = "outdated_input" if pop_old else "calculated"

        t_min = eval_res["time_min"]
        if eval_res["state"] == "disconnected":
            disconnected_v_cnt += 1
        elif eval_res["state"] in {"insufficient_data", "unverified_network"}:
            insufficient_cnt += 1
        if t_min is not None and t_min <= eff_threshold:
            within_thresh_cnt += 1
            if pop_val is not None:
                doc_pop_covered += pop_val

        nearest_fac = eval_res["nearest_facility"]
        rgeom = eval_res["route_geom"]
        v_row = VillageAccessibilityResult(
            run_id=run.id,
            organization_id=target_org_id,
            village_id=v.id,
            facility_category_code=cat_code,
            nearest_facility_id=nearest_fac.id if nearest_fac else None,
            state=eval_res["state"],
            straight_line_distance_m=eval_res["straight_line_m"],
            network_distance_m=eval_res["network_m"],
            estimated_travel_time_min=t_min,
            assumed_speed_kmh=eval_res["speed_kmh"],
            origin_snap_distance_m=eval_res["orig_snap_m"],
            dest_snap_distance_m=eval_res["dest_snap_m"],
            route_available=eval_res["route_available"],
            route_geom=from_shape(rgeom, srid=4326) if rgeom is not None else None,
            e2sfca_score=e2sfca_score,
            e2sfca_state=e2sfca_state,
            population_total=pop_val,
            population_reference_year=pop_yr,
            facility_capacity_summary=_facility_capacity_summary(nearest_fac)
            if nearest_fac
            else {},
            confidence_score=eval_res["confidence_score"],
            confidence_tier=eval_res["confidence_tier"],
            limitations_json=eval_res["limitations"],
            explainability_json=eval_res["explainability"],
        )
        session.add(v_row)
        session.flush()
        v_items.append(
            VillageAccessibilityItem(
                id=v_row.id,
                run_id=run.id,
                village_id=v.id,
                village_name=v.official_name,
                village_lgd_code=v.lgd_code,
                facility_category_code=cat_code,
                nearest_facility_id=v_row.nearest_facility_id,
                nearest_facility_name=nearest_fac.facility_name if nearest_fac else None,
                state=v_row.state,  # type: ignore[arg-type]
                straight_line_distance_m=v_row.straight_line_distance_m,
                network_distance_m=v_row.network_distance_m,
                estimated_travel_time_min=v_row.estimated_travel_time_min,
                assumed_speed_kmh=v_row.assumed_speed_kmh,
                origin_snap_distance_m=v_row.origin_snap_distance_m,
                dest_snap_distance_m=v_row.dest_snap_distance_m,
                route_available=v_row.route_available,
                route_geojson=mapping(rgeom) if rgeom is not None else None,
                e2sfca_score=v_row.e2sfca_score,
                e2sfca_state=v_row.e2sfca_state,
                population_total=v_row.population_total,
                population_reference_year=v_row.population_reference_year,
                facility_capacity_summary=v_row.facility_capacity_summary,
                confidence_score=v_row.confidence_score,
                confidence_tier=v_row.confidence_tier,
                limitations=list(v_row.limitations_json or []),
                explainability=dict(v_row.explainability_json or {}),
                calculated_at=v_row.calculated_at,
            )
        )

    run.summary_json = {
        "villages_evaluated": len(villages),
        "villages_reachable_within_threshold": within_thresh_cnt,
        "villages_disconnected": disconnected_v_cnt,
        "villages_insufficient_or_outdated": insufficient_cnt,
        "facilities_analyzed": len(sa_items),
        "documented_population_total": doc_pop_total if any_doc_pop else None,
        "documented_population_covered": doc_pop_covered if any_doc_pop else None,
    }
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="accessibility.analysis_run_completed",
        resource_type="accessibility_analysis_run",
        resource_id=str(run.id),
        details={
            "category": cat_code,
            "mode": payload.travel_mode,
            "season": payload.season_mode,
            "villages": len(villages),
        },
        ip_address=ip_address,
    )
    session.commit()

    return AccessibilityRunResponse(
        id=run.id,
        organization_id=run.organization_id,
        region_entity_id=run.region_entity_id,
        dataset_id=run.dataset_id,
        methodology_version_code=methodology.version_code,
        travel_mode=run.travel_mode,  # type: ignore[arg-type]
        season_mode=run.season_mode,  # type: ignore[arg-type]
        facility_category_code=run.facility_category_code,
        threshold_minutes=run.threshold_minutes,
        status=run.status,
        summary=run.summary_json,
        is_synthetic=run.is_synthetic,
        created_at=run.created_at,
        village_results=v_items,
        service_areas=sa_items,
    )


def get_accessibility_dashboard_summary(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> AccessibilityDashboardSummaryResponse:
    datasets = list_road_datasets(session, actor, include_synthetic=include_synthetic)
    seg_stmt = select(func.count()).select_from(RoadSegment)
    if not is_platform_global_actor(actor):
        conds = [RoadSegment.organization_id.is_(None)]
        if actor.organization_id is not None:
            conds.append(RoadSegment.organization_id == actor.organization_id)
        seg_stmt = seg_stmt.where(or_(*conds))
    if not include_synthetic:
        seg_stmt = seg_stmt.where(RoadSegment.is_synthetic.is_(False))
    total_segs = int(session.scalar(seg_stmt) or 0)

    run_stmt = select(AccessibilityAnalysisRun)
    if not is_platform_global_actor(actor):
        conds = [AccessibilityAnalysisRun.organization_id.is_(None)]
        if actor.organization_id is not None:
            conds.append(AccessibilityAnalysisRun.organization_id == actor.organization_id)
        run_stmt = run_stmt.where(or_(*conds))
    if not include_synthetic:
        run_stmt = run_stmt.where(AccessibilityAnalysisRun.is_synthetic.is_(False))
    runs = list(
        session.scalars(run_stmt.order_by(AccessibilityAnalysisRun.created_at.desc())).all()
    )
    latest = runs[0] if runs else None
    meth = _resolve_methodology(session)
    lsum = (latest.summary_json or {}) if latest else {}

    notes = [
        "Straight-line geodesic distances are reported separately from road-network distances.",
        "Travel times reflect modeled speed profiles rather than observed traffic telemetry.",
    ]
    if not datasets:
        notes.append("No road network datasets ingested yet; network routing awaits road data.")

    return AccessibilityDashboardSummaryResponse(
        routing_engine_selected=ROUTING_ENGINE_LABEL,
        routing_engine_rationale=ROUTING_ENGINE_RATIONALE,
        total_road_datasets=len(datasets),
        total_road_segments=total_segs,
        validated_network_datasets=sum(
            1 for d in datasets if d.topology_status in {"validated", "issues_detected"}
        ),
        total_analysis_runs=len(runs),
        villages_evaluated=int(lsum.get("villages_evaluated", 0)),
        villages_reachable_within_threshold=int(
            lsum.get("villages_reachable_within_threshold", 0)
        ),
        villages_disconnected=int(lsum.get("villages_disconnected", 0)),
        villages_insufficient_or_outdated=int(lsum.get("villages_insufficient_or_outdated", 0)),
        facilities_analyzed=int(lsum.get("facilities_analyzed", 0)),
        service_areas_generated=int(lsum.get("facilities_analyzed", 0)),
        documented_population_total=lsum.get("documented_population_total"),
        documented_population_covered=lsum.get("documented_population_covered"),
        latest_run_id=latest.id if latest else None,
        methodology_version_code=meth.version_code,
        notes=notes,
    )


def get_accessibility_run_detail(
    session: Session, actor: User, run_id: uuid.UUID
) -> AccessibilityRunResponse:
    run = session.get(AccessibilityAnalysisRun, run_id)
    if run is None:
        raise AppError(
            code="ACCESSIBILITY_RUN_NOT_FOUND",
            message="Accessibility analysis run not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if (
        not is_platform_global_actor(actor)
        and run.organization_id is not None
        and run.organization_id != actor.organization_id
    ):
        raise AppError(
            code="FORBIDDEN_ORGANIZATION_SCOPE",
            message="Cannot inspect accessibility runs outside your organization.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    meth = session.get(AccessibilityMethodologyVersion, run.methodology_version_id)
    v_rows = list(
        session.scalars(
            select(VillageAccessibilityResult).where(VillageAccessibilityResult.run_id == run.id)
        ).all()
    )
    sa_rows = list(
        session.scalars(
            select(FacilityServiceArea).where(FacilityServiceArea.run_id == run.id)
        ).all()
    )
    v_items: list[VillageAccessibilityItem] = []
    for vr in v_rows:
        vil = session.get(GeographicEntity, vr.village_id)
        fac = session.get(Facility, vr.nearest_facility_id) if vr.nearest_facility_id else None
        v_items.append(
            VillageAccessibilityItem(
                id=vr.id,
                run_id=vr.run_id,
                village_id=vr.village_id,
                village_name=vil.official_name if vil else "",
                village_lgd_code=vil.lgd_code if vil else None,
                facility_category_code=vr.facility_category_code,
                nearest_facility_id=vr.nearest_facility_id,
                nearest_facility_name=fac.facility_name if fac else None,
                state=vr.state,  # type: ignore[arg-type]
                straight_line_distance_m=vr.straight_line_distance_m,
                network_distance_m=vr.network_distance_m,
                estimated_travel_time_min=vr.estimated_travel_time_min,
                assumed_speed_kmh=vr.assumed_speed_kmh,
                origin_snap_distance_m=vr.origin_snap_distance_m,
                dest_snap_distance_m=vr.dest_snap_distance_m,
                route_available=vr.route_available,
                route_geojson=(
                    mapping(to_shape(vr.route_geom)) if vr.route_geom is not None else None
                ),
                e2sfca_score=vr.e2sfca_score,
                e2sfca_state=vr.e2sfca_state,
                population_total=vr.population_total,
                population_reference_year=vr.population_reference_year,
                facility_capacity_summary=dict(vr.facility_capacity_summary or {}),
                confidence_score=vr.confidence_score,
                confidence_tier=vr.confidence_tier,
                limitations=list(vr.limitations_json or []),
                explainability=dict(vr.explainability_json or {}),
                calculated_at=vr.calculated_at,
            )
        )
    sa_items: list[FacilityServiceAreaItem] = []
    for sr in sa_rows:
        fac = session.get(Facility, sr.facility_id)
        sa_items.append(
            FacilityServiceAreaItem(
                id=sr.id,
                run_id=sr.run_id,
                facility_id=sr.facility_id,
                facility_name=fac.facility_name if fac else "",
                facility_category_code=sr.facility_category_code,
                travel_mode=sr.travel_mode,  # type: ignore[arg-type]
                season_mode=sr.season_mode,  # type: ignore[arg-type]
                threshold_minutes=sr.threshold_minutes,
                state=sr.state,  # type: ignore[arg-type]
                covered_villages_count=sr.covered_villages_count,
                uncovered_villages_count=sr.uncovered_villages_count,
                disconnected_villages_count=sr.disconnected_villages_count,
                covered_population=sr.covered_population,
                area_sq_km=sr.area_sq_km,
                covered_village_ids=list(sr.covered_village_ids_json or []),
                service_area_geojson=(
                    mapping(to_shape(sr.service_area_geom))
                    if sr.service_area_geom is not None
                    else None
                ),
                limitations=list(sr.limitations_json or []),
                explainability=dict(sr.explainability_json or {}),
                generated_at=sr.generated_at,
            )
        )
    return AccessibilityRunResponse(
        id=run.id,
        organization_id=run.organization_id,
        region_entity_id=run.region_entity_id,
        dataset_id=run.dataset_id,
        methodology_version_code=meth.version_code if meth else "v1.0-phase6",
        travel_mode=run.travel_mode,  # type: ignore[arg-type]
        season_mode=run.season_mode,  # type: ignore[arg-type]
        facility_category_code=run.facility_category_code,
        threshold_minutes=run.threshold_minutes,
        status=run.status,
        summary=dict(run.summary_json or {}),
        is_synthetic=run.is_synthetic,
        created_at=run.created_at,
        village_results=v_items,
        service_areas=sa_items,
    )


def get_village_accessibility_history(
    session: Session, actor: User, village_id: uuid.UUID
) -> list[VillageAccessibilityItem]:
    vil = session.get(GeographicEntity, village_id)
    if vil is None:
        raise AppError(
            code="VILLAGE_NOT_FOUND",
            message="Village not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    ensure_geo_entity_accessible(session, actor, vil)
    rows = list(
        session.scalars(
            select(VillageAccessibilityResult)
            .where(VillageAccessibilityResult.village_id == village_id)
            .order_by(VillageAccessibilityResult.calculated_at.desc())
            .limit(50)
        ).all()
    )
    out: list[VillageAccessibilityItem] = []
    for vr in rows:
        fac = session.get(Facility, vr.nearest_facility_id) if vr.nearest_facility_id else None
        out.append(
            VillageAccessibilityItem(
                id=vr.id,
                run_id=vr.run_id,
                village_id=vr.village_id,
                village_name=vil.official_name,
                village_lgd_code=vil.lgd_code,
                facility_category_code=vr.facility_category_code,
                nearest_facility_id=vr.nearest_facility_id,
                nearest_facility_name=fac.facility_name if fac else None,
                state=vr.state,  # type: ignore[arg-type]
                straight_line_distance_m=vr.straight_line_distance_m,
                network_distance_m=vr.network_distance_m,
                estimated_travel_time_min=vr.estimated_travel_time_min,
                assumed_speed_kmh=vr.assumed_speed_kmh,
                origin_snap_distance_m=vr.origin_snap_distance_m,
                dest_snap_distance_m=vr.dest_snap_distance_m,
                route_available=vr.route_available,
                route_geojson=(
                    mapping(to_shape(vr.route_geom)) if vr.route_geom is not None else None
                ),
                e2sfca_score=vr.e2sfca_score,
                e2sfca_state=vr.e2sfca_state,
                population_total=vr.population_total,
                population_reference_year=vr.population_reference_year,
                facility_capacity_summary=dict(vr.facility_capacity_summary or {}),
                confidence_score=vr.confidence_score,
                confidence_tier=vr.confidence_tier,
                limitations=list(vr.limitations_json or []),
                explainability=dict(vr.explainability_json or {}),
                calculated_at=vr.calculated_at,
            )
        )
    return out
