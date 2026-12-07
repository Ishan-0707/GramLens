"""Phase 3 geographic intelligence, spatial query, hierarchy, and ingestion API endpoints."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.dependencies import require_permissions
from app.modules.geo.schemas import (
    DataSourceListItem,
    GeoBoundaryResponse,
    GeoEntityDetailResponse,
    GeoIngestionBatchDetailResponse,
    GeoJsonFeatureCollection,
    GeoPointLookupResponse,
    GeoStatusResponse,
    PaginatedGeoBatchesResponse,
    PaginatedGeoEntitiesResponse,
)
from app.modules.geo.service import (
    get_entity_boundary,
    get_geo_entity_detail,
    get_geo_status,
    get_ingestion_batch_detail,
    list_data_sources,
    list_ingestion_batches,
    lookup_entities_at_point,
    query_map_features,
    search_geo_entities,
)
from app.modules.ingestion.geo_ingestion import ingest_geographic_dataset
from app.modules.ingestion.uploads import read_upload_limited

router = APIRouter(prefix="/geo", tags=["Geographic Intelligence & Ingestion"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
GeoReaderDep = Annotated[User, Depends(require_permissions("geo:read"))]
GeoIngestorDep = Annotated[User, Depends(require_permissions("geo:ingest"))]

_ADMIN_LEVEL_REGEX = "^(country|state|district|sub_district|block|gram_panchayat|village)$"


def _parse_bbox(raw_bbox: str | None) -> tuple[float, float, float, float] | None:
    if raw_bbox is None or not raw_bbox.strip():
        return None
    parts = [part.strip() for part in raw_bbox.split(",")]
    if len(parts) != 4:
        raise AppError(
            code="INVALID_BBOX",
            message="bbox must contain exactly 4 comma-separated numbers: minx,miny,maxx,maxy.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    try:
        minx, miny, maxx, maxy = (float(p) for p in parts)
    except ValueError as exc:
        raise AppError(
            code="INVALID_BBOX",
            message="bbox coordinates must be valid numeric floats.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        ) from exc

    if minx >= maxx or miny >= maxy or minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
        raise AppError(
            code="INVALID_BBOX",
            message="bbox must satisfy -180 <= minx < maxx <= 180 and -90 <= miny < maxy <= 90.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    return minx, miny, maxx, maxy


@router.get(
    "/status",
    response_model=GeoStatusResponse,
    summary="Geographic readiness, counts by administrative level, and pilot status",
)
def geo_status(session: DbSessionDep, actor: GeoReaderDep) -> GeoStatusResponse:
    return get_geo_status(session, actor)


@router.get(
    "/sources",
    response_model=list[DataSourceListItem],
    summary="List registered geographic data sources and entity counts",
)
def geo_sources(session: DbSessionDep, actor: GeoReaderDep) -> list[DataSourceListItem]:
    return list_data_sources(session, actor)


@router.get(
    "/entities",
    response_model=PaginatedGeoEntitiesResponse,
    summary="Search and filter administrative geography entities (without heavy geometry)",
)
def list_geo_entities(
    session: DbSessionDep,
    actor: GeoReaderDep,
    q: Annotated[str | None, Query(max_length=120)] = None,
    admin_level: Annotated[str | None, Query(pattern=_ADMIN_LEVEL_REGEX)] = None,
    parent_id: Annotated[uuid.UUID | None, Query()] = None,
    root_only: Annotated[bool, Query()] = False,
    state_id: Annotated[uuid.UUID | None, Query()] = None,
    district_id: Annotated[uuid.UUID | None, Query()] = None,
    lgd_code: Annotated[str | None, Query(max_length=32)] = None,
    verification_status: Annotated[
        str | None, Query(pattern="^(verified|unverified|conflicted)$")
    ] = None,
    source_code: Annotated[str | None, Query(max_length=64)] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedGeoEntitiesResponse:
    return search_geo_entities(
        session,
        actor,
        q=q,
        admin_level=admin_level,
        parent_id=parent_id,
        root_only=root_only,
        state_id=state_id,
        district_id=district_id,
        lgd_code=lgd_code,
        verification_status=verification_status,
        source_code=source_code,
        include_synthetic=include_synthetic,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/entities/{entity_id}",
    response_model=GeoEntityDetailResponse,
    summary="Retrieve full administrative entity details, hierarchy ancestors, and provenance",
)
def get_entity_detail(
    entity_id: uuid.UUID,
    session: DbSessionDep,
    actor: GeoReaderDep,
) -> GeoEntityDetailResponse:
    return get_geo_entity_detail(session, actor, entity_id)


@router.get(
    "/entities/{entity_id}/children",
    response_model=PaginatedGeoEntitiesResponse,
    summary="List direct administrative children for an entity",
)
def get_entity_children(
    entity_id: uuid.UUID,
    session: DbSessionDep,
    actor: GeoReaderDep,
    include_synthetic: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
) -> PaginatedGeoEntitiesResponse:
    # Ensure parent is visible before listing children
    get_geo_entity_detail(session, actor, entity_id)
    return search_geo_entities(
        session,
        actor,
        parent_id=entity_id,
        include_synthetic=include_synthetic,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/entities/{entity_id}/boundary",
    response_model=GeoBoundaryResponse,
    summary="Retrieve single-entity GeoJSON boundary and metadata",
)
def get_entity_geojson_boundary(
    entity_id: uuid.UUID,
    session: DbSessionDep,
    actor: GeoReaderDep,
    simplified: bool = Query(default=True),
) -> GeoBoundaryResponse:
    return get_entity_boundary(session, actor, entity_id, simplified=simplified)


@router.get(
    "/features",
    response_model=GeoJsonFeatureCollection,
    summary="Query bounded GeoJSON FeatureCollection for MapLibre vector rendering",
)
def get_map_features(
    session: DbSessionDep,
    settings: SettingsDep,
    actor: GeoReaderDep,
    bbox: Annotated[str | None, Query(description="minx,miny,maxx,maxy")] = None,
    admin_level: Annotated[str | None, Query(pattern=_ADMIN_LEVEL_REGEX)] = None,
    parent_id: Annotated[uuid.UUID | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    simplified: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=500)] = 250,
) -> GeoJsonFeatureCollection:
    parsed_bbox = _parse_bbox(bbox)
    effective_limit = min(limit, settings.geo_max_features_per_query)
    return query_map_features(
        session,
        actor,
        bbox=parsed_bbox,
        admin_level=admin_level,
        parent_id=parent_id,
        include_synthetic=include_synthetic,
        simplified=simplified,
        limit=effective_limit,
    )


@router.get(
    "/spatial/point-lookup",
    response_model=GeoPointLookupResponse,
    summary="Resolve containing administrative boundaries at WGS84 (lng, lat)",
)
def point_in_polygon_lookup(
    session: DbSessionDep,
    actor: GeoReaderDep,
    lng: float = Query(..., ge=-180.0, le=180.0),
    lat: float = Query(..., ge=-90.0, le=90.0),
    include_synthetic: bool = Query(default=True),
) -> GeoPointLookupResponse:
    return lookup_entities_at_point(
        session,
        actor,
        lng=lng,
        lat=lat,
        include_synthetic=include_synthetic,
    )


@router.post(
    "/ingestion/upload",
    response_model=GeoIngestionBatchDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Validate or commit a GeoJSON, zipped Shapefile, or GeoPackage geographic dataset",
)
async def upload_geo_dataset(
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
    actor: GeoIngestorDep,
    file: Annotated[UploadFile, File(...)],
    data_source_code: Annotated[str, Form(...)],
    mode: Annotated[str, Form()] = "validate_only",
    default_admin_level: Annotated[str | None, Form()] = None,
    default_parent_id: Annotated[str | None, Form()] = None,
    organization_id: Annotated[str | None, Form()] = None,
    epistemic_tier: Annotated[str | None, Form()] = None,
    is_synthetic: Annotated[bool, Form()] = False,
    allow_geometry_repair: Annotated[bool, Form()] = True,
    source_crs_override: Annotated[str | None, Form()] = None,
    source_publication_date: Annotated[date | None, Form()] = None,
) -> GeoIngestionBatchDetailResponse:
    raw_bytes = await read_upload_limited(
        file, max_bytes=settings.geo_max_upload_mb * 1024 * 1024
    )
    parsed_parent_id: uuid.UUID | None = None
    if default_parent_id and default_parent_id.strip():
        try:
            parsed_parent_id = uuid.UUID(default_parent_id.strip())
        except ValueError as exc:
            raise AppError(
                code="INVALID_PARENT_UUID",
                message="default_parent_id must be a valid UUID.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

    parsed_org_id: uuid.UUID | None = None
    if organization_id and organization_id.strip():
        try:
            parsed_org_id = uuid.UUID(organization_id.strip())
        except ValueError as exc:
            raise AppError(
                code="INVALID_ORGANIZATION_UUID",
                message="organization_id must be a valid UUID.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

    client_ip = request.client.host if request.client else None
    return ingest_geographic_dataset(
        session,
        settings=settings,
        actor=actor,
        filename=file.filename or "dataset.geojson",
        raw_bytes=raw_bytes,
        data_source_code=data_source_code,
        mode=mode,
        default_admin_level=default_admin_level.strip() if default_admin_level else None,
        default_parent_id=parsed_parent_id,
        organization_id=parsed_org_id,
        epistemic_tier=epistemic_tier.strip() if epistemic_tier else None,
        is_synthetic=is_synthetic,
        allow_geometry_repair=allow_geometry_repair,
        source_crs_override=source_crs_override,
        source_publication_date=source_publication_date,
        ip_address=client_ip,
    )


@router.get(
    "/ingestion/batches",
    response_model=PaginatedGeoBatchesResponse,
    summary="List geographic ingestion validation/commit batches",
)
def geo_list_batches(
    session: DbSessionDep,
    actor: GeoIngestorDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> PaginatedGeoBatchesResponse:
    return list_ingestion_batches(session, actor, page=page, page_size=page_size)


@router.get(
    "/ingestion/batches/{batch_id}",
    response_model=GeoIngestionBatchDetailResponse,
    summary="Retrieve ingestion batch data-quality summary and rejected records",
)
def geo_get_batch_detail(
    batch_id: uuid.UUID,
    session: DbSessionDep,
    actor: GeoIngestorDep,
) -> GeoIngestionBatchDetailResponse:
    return get_ingestion_batch_detail(session, actor, batch_id)
