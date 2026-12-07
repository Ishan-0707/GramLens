"""Phase 6 FastAPI routes for road networks, routing, service areas, E2SFCA & methodology."""

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.models.auth import User
from app.modules.accessibility.schemas import (
    AccessibilityDashboardSummaryResponse,
    AccessibilityMethodologyCreateRequest,
    AccessibilityMethodologyItem,
    AccessibilityRunRequest,
    AccessibilityRunResponse,
    NetworkTopologyReportItem,
    RoadIngestionResponse,
    RoadNetworkDatasetItem,
    RoadSegmentItem,
    RouteCalculationRequest,
    RouteCalculationResponse,
    VillageAccessibilityItem,
)
from app.modules.accessibility.service import (
    calculate_route,
    create_accessibility_methodology_version,
    get_accessibility_dashboard_summary,
    get_accessibility_run_detail,
    get_network_topology,
    get_road_features_geojson,
    get_village_accessibility_history,
    list_accessibility_methodology_versions,
    list_road_datasets,
    list_road_segments,
    run_accessibility_analysis,
    upload_road_dataset,
)
from app.modules.auth.dependencies import require_permissions
from app.modules.ingestion.uploads import read_upload_limited

router = APIRouter(prefix="/accessibility", tags=["GIS Accessibility & Connectivity"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

AccReadDep = Annotated[User, Depends(require_permissions("accessibility:read"))]
AccAnalyzeDep = Annotated[User, Depends(require_permissions("accessibility:analyze"))]
NetworkManageDep = Annotated[User, Depends(require_permissions("accessibility:network:manage"))]
MethodManageDep = Annotated[User, Depends(require_permissions("accessibility:methodology:manage"))]


@router.get(
    "/dashboard",
    response_model=AccessibilityDashboardSummaryResponse,
    summary="Overview metrics and selected routing engine rationale for Phase 6",
)
def get_dashboard(
    session: DbSessionDep,
    actor: AccReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> AccessibilityDashboardSummaryResponse:
    return get_accessibility_dashboard_summary(
        session, actor, include_synthetic=include_synthetic
    )


# ---------------------------------------------------------------------------
# Road Network Datasets, Segments & Topology
# ---------------------------------------------------------------------------
@router.get(
    "/networks/datasets",
    response_model=list[RoadNetworkDatasetItem],
    summary="List versioned road network datasets and latest topology reports",
)
def get_road_datasets(
    session: DbSessionDep,
    actor: AccReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> list[RoadNetworkDatasetItem]:
    return list_road_datasets(session, actor, include_synthetic=include_synthetic)


@router.get(
    "/networks/datasets/{dataset_id}/topology",
    response_model=NetworkTopologyReportItem,
    summary="Retrieve topology diagnostics and version evidence for a road dataset",
)
def get_road_dataset_topology(
    dataset_id: uuid.UUID,
    session: DbSessionDep,
    actor: AccReadDep,
) -> NetworkTopologyReportItem:
    return get_network_topology(session, actor, dataset_id=dataset_id)


@router.post(
    "/networks/upload",
    response_model=RoadIngestionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest GeoJSON road segments, snap junctions, and validate network topology",
)
async def post_upload_road_network(
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
    actor: NetworkManageDep,
    file: Annotated[UploadFile, File(...)],
    dataset_code: Annotated[str, Form(...)],
    name: Annotated[str, Form(...)],
    source_name: Annotated[str, Form(...)],
    source_type: Annotated[str, Form()] = "osm",
    license_info: Annotated[str, Form()] = "OpenStreetMap ODbL 1.0 / Government Attribution",
    publication_date: Annotated[date | None, Form()] = None,
    epistemic_classification: Annotated[str, Form()] = "field_surveyed",
    snap_tolerance_meters: Annotated[float, Form()] = 25.0,
    region_entity_id: Annotated[uuid.UUID | None, Form()] = None,
    source_crs: Annotated[str, Form()] = "EPSG:4326",
    is_synthetic: Annotated[bool, Form()] = False,
) -> RoadIngestionResponse:
    raw = await read_upload_limited(file, max_bytes=settings.geo_max_upload_mb * 1024 * 1024)
    ip = request.client.host if request.client else None
    return upload_road_dataset(
        session,
        actor=actor,
        raw_bytes=raw,
        dataset_code=dataset_code,
        name=name,
        source_name=source_name,
        source_type=source_type,
        license_info=license_info,
        publication_date=publication_date,
        epistemic_classification=epistemic_classification,
        snap_tolerance_meters=snap_tolerance_meters,
        region_entity_id=region_entity_id,
        source_crs=source_crs,
        is_synthetic=is_synthetic,
        ip_address=ip,
    )


@router.get(
    "/networks/segments",
    response_model=list[RoadSegmentItem],
    summary="Search road segments in active/selected road network dataset",
)
def get_segments(
    session: DbSessionDep,
    actor: AccReadDep,
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    road_class: Annotated[str | None, Query()] = None,
    surface_type: Annotated[str | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[RoadSegmentItem]:
    return list_road_segments(
        session,
        actor,
        dataset_id=dataset_id,
        road_class=road_class,
        surface_type=surface_type,
        include_synthetic=include_synthetic,
        limit=limit,
    )


@router.get(
    "/networks/features",
    summary="Serve road network GeoJSON FeatureCollection for MapLibre",
)
def get_network_geojson(
    session: DbSessionDep,
    actor: AccReadDep,
    dataset_id: Annotated[uuid.UUID | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> dict[str, Any]:
    return get_road_features_geojson(
        session,
        actor,
        dataset_id=dataset_id,
        include_synthetic=include_synthetic,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# Routing, Service Areas & Regional/Village Accessibility Analysis
# ---------------------------------------------------------------------------
@router.post(
    "/route",
    response_model=RouteCalculationResponse,
    summary="Compute straight-line and road-network shortest route & travel time",
)
def post_calculate_route(
    payload: RouteCalculationRequest,
    session: DbSessionDep,
    actor: AccAnalyzeDep,
) -> RouteCalculationResponse:
    return calculate_route(session, actor=actor, payload=payload)


@router.post(
    "/runs",
    response_model=AccessibilityRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run village/facility accessibility analysis, service areas, and E2SFCA",
)
def post_accessibility_run(
    request: Request,
    payload: AccessibilityRunRequest,
    session: DbSessionDep,
    actor: AccAnalyzeDep,
) -> AccessibilityRunResponse:
    ip = request.client.host if request.client else None
    return run_accessibility_analysis(session, actor=actor, payload=payload, ip_address=ip)


@router.get(
    "/runs/{run_id}",
    response_model=AccessibilityRunResponse,
    summary="Retrieve persisted accessibility analysis run, village results & service areas",
)
def get_run_detail(
    run_id: uuid.UUID,
    session: DbSessionDep,
    actor: AccReadDep,
) -> AccessibilityRunResponse:
    return get_accessibility_run_detail(session, actor, run_id)


@router.get(
    "/villages/{village_id}/history",
    response_model=list[VillageAccessibilityItem],
    summary="Retrieve historical village accessibility & travel-time results",
)
def get_village_history(
    village_id: uuid.UUID,
    session: DbSessionDep,
    actor: AccReadDep,
) -> list[VillageAccessibilityItem]:
    return get_village_accessibility_history(session, actor, village_id)


# ---------------------------------------------------------------------------
# Methodology & Travel Speed / Threshold Versions
# ---------------------------------------------------------------------------
@router.get(
    "/methodology/versions",
    response_model=list[AccessibilityMethodologyItem],
    summary="List versioned accessibility methodologies, speeds & category thresholds",
)
def get_methodology_versions(
    session: DbSessionDep,
    actor: AccReadDep,
) -> list[AccessibilityMethodologyItem]:
    _ = actor
    return list_accessibility_methodology_versions(session)


@router.post(
    "/methodology/versions",
    response_model=AccessibilityMethodologyItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new versioned accessibility methodology preserving historical snapshots",
)
def post_methodology_version(
    request: Request,
    payload: AccessibilityMethodologyCreateRequest,
    session: DbSessionDep,
    actor: MethodManageDep,
) -> AccessibilityMethodologyItem:
    ip = request.client.host if request.client else None
    return create_accessibility_methodology_version(
        session, actor=actor, payload=payload, ip_address=ip
    )
