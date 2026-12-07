"""FastAPI router for Phase 7 Infrastructure Gap Detection & Intelligence Engine."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.dependencies import require_permissions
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
from app.modules.gaps.service import (
    create_gap_methodology,
    get_gap_dashboard_summary,
    get_gap_features_geojson,
    get_gap_run_detail,
    get_village_gap_history,
    list_gap_methodologies,
    list_gap_runs,
    list_regional_gap_summaries,
    list_village_gaps,
    run_gap_detection_analysis,
)

router = APIRouter(prefix="/gaps", tags=["Phase 7: Gap Intelligence"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
GapReadDep = Annotated[User, Depends(require_permissions("gap:read"))]
GapAnalyzeDep = Annotated[User, Depends(require_permissions("gap:analyze"))]
GapMethodManageDep = Annotated[User, Depends(require_permissions("gap:methodology:manage"))]


@router.get(
    "/dashboard",
    response_model=GapDashboardSummaryResponse,
    summary="Gap Intelligence dashboard summary, epistemic breakdown & Khordha readiness",
)
def get_gaps_dashboard(
    session: DbSessionDep,
    actor: GapReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> GapDashboardSummaryResponse:
    return get_gap_dashboard_summary(session, actor, include_synthetic=include_synthetic)


@router.get(
    "/methodology/versions",
    response_model=list[GapMethodologyItem],
    summary="List versioned terrain-aware gap detection methodologies and policy norms",
)
def get_gap_methodologies(
    session: DbSessionDep,
    _: GapReadDep,
) -> list[GapMethodologyItem]:
    return list_gap_methodologies(session)


@router.post(
    "/methodology/versions",
    response_model=GapMethodologyItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create custom/cloned gap methodology norm profile",
)
def post_gap_methodology(
    request: Request,
    payload: GapMethodologyCreateRequest,
    session: DbSessionDep,
    actor: GapMethodManageDep,
) -> GapMethodologyItem:
    ip = request.client.host if request.client else None
    return create_gap_methodology(session, actor=actor, payload=payload, ip_address=ip)


@router.post(
    "/runs",
    response_model=GapRunDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute infrastructure gap detection run across villages & regions",
)
def post_gap_run(
    request: Request,
    payload: GapRunRequest,
    session: DbSessionDep,
    actor: GapAnalyzeDep,
) -> GapRunDetailResponse:
    ip = request.client.host if request.client else None
    return run_gap_detection_analysis(session, actor=actor, payload=payload, ip_address=ip)


@router.get(
    "/runs",
    response_model=list[GapRunSummaryResponse],
    summary="List historical gap detection runs",
)
def get_gap_runs(
    session: DbSessionDep,
    actor: GapReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[GapRunSummaryResponse]:
    return list_gap_runs(session, actor, include_synthetic=include_synthetic, limit=limit)


@router.get(
    "/runs/{run_id}",
    response_model=GapRunDetailResponse,
    summary="Inspect complete gap detection run with village gaps & regional rollups",
)
def get_gap_run(
    run_id: uuid.UUID,
    session: DbSessionDep,
    actor: GapReadDep,
) -> GapRunDetailResponse:
    return get_gap_run_detail(session, actor, run_id)


@router.get(
    "/villages",
    response_model=PaginatedVillageGapsResponse,
    summary="Filter and paginate detected village-level infrastructure gaps",
)
def get_village_gaps(
    session: DbSessionDep,
    actor: GapReadDep,
    run_id: Annotated[uuid.UUID | None, Query()] = None,
    region_entity_id: Annotated[uuid.UUID | None, Query()] = None,
    facility_category_code: Annotated[str | None, Query()] = None,
    finding_status: Annotated[str | None, Query()] = None,
    gap_type: Annotated[str | None, Query()] = None,
    severity_band: Annotated[str | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> PaginatedVillageGapsResponse:
    return list_village_gaps(
        session,
        actor,
        run_id=run_id,
        region_entity_id=region_entity_id,
        facility_category_code=facility_category_code,
        finding_status=finding_status,
        gap_type=gap_type,
        severity_band=severity_band,
        include_synthetic=include_synthetic,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/villages/{village_id}",
    response_model=list[VillageGapItem],
    summary="Historical gap evaluations for a specific village",
)
def get_village_gaps_history(
    village_id: uuid.UUID,
    session: DbSessionDep,
    actor: GapReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> list[VillageGapItem]:
    return get_village_gap_history(
        session, actor, village_id, include_synthetic=include_synthetic
    )


@router.get(
    "/regions",
    response_model=list[RegionalGapSummaryItem],
    summary="GP, Block, and District gap rollups with explicit incomplete-data counts",
)
def get_regional_gap_summaries(
    session: DbSessionDep,
    actor: GapReadDep,
    run_id: Annotated[uuid.UUID | None, Query()] = None,
    admin_level: Annotated[str | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
) -> list[RegionalGapSummaryItem]:
    return list_regional_gap_summaries(
        session,
        actor,
        run_id=run_id,
        admin_level=admin_level,
        include_synthetic=include_synthetic,
    )


@router.get(
    "/features",
    summary="GeoJSON FeatureCollection of village gap classifications & severity for MapLibre",
)
def get_gap_map_features(
    session: DbSessionDep,
    actor: GapReadDep,
    run_id: Annotated[uuid.UUID | None, Query()] = None,
    facility_category_code: Annotated[str | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
) -> dict[str, Any]:
    return get_gap_features_geojson(
        session,
        actor,
        run_id=run_id,
        facility_category_code=facility_category_code,
        include_synthetic=include_synthetic,
    )
