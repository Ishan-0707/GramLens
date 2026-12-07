"""Query, spatial filtering, hierarchy traversal, and summary services for Phase 3 geography."""

import json
import uuid

from geoalchemy2.shape import to_shape
from sqlalchemy import false, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.auth import User
from app.models.geo import (
    DataSource,
    GeographicAlias,
    GeographicEntity,
    GeoIngestionBatch,
)
from app.modules.auth.scoping import _region_entity_ids, entity_in_actor_scope
from app.modules.auth.service import extract_user_roles_and_permissions
from app.modules.geo.schemas import (
    DataSourceListItem,
    GeoAncestorItem,
    GeoBoundaryResponse,
    GeoEntityDetailResponse,
    GeoEntitySummary,
    GeoIngestionBatchDetailResponse,
    GeoIngestionBatchItem,
    GeoIngestionRejectionItem,
    GeoJsonFeature,
    GeoJsonFeatureCollection,
    GeoPointLookupResponse,
    GeoStatusResponse,
    PaginatedGeoBatchesResponse,
    PaginatedGeoEntitiesResponse,
)
from app.modules.geo.spatial import normalize_geo_name


def is_platform_global_actor(user: User) -> bool:
    """Return True only if user holds the Platform Owner role."""
    roles, _, _ = extract_user_roles_and_permissions(user)
    return any(role.name == "super_admin" for role in roles)


def _scope_entities_query(session: Session, stmt, actor: User, include_synthetic: bool):
    """Apply multi-tenant organization, region, and synthetic fixture filters."""
    stmt = stmt.where(GeographicEntity.is_active.is_(True))
    if not include_synthetic:
        stmt = stmt.where(GeographicEntity.is_synthetic.is_(False))

    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            stmt = stmt.where(
                or_(
                    GeographicEntity.organization_id.is_(None),
                    GeographicEntity.organization_id == actor.organization_id,
                )
            )
        else:
            stmt = stmt.where(GeographicEntity.organization_id.is_(None))

        allowed_geo_ids = _region_entity_ids(session, actor)
        if allowed_geo_ids == ():
            stmt = stmt.where(false())
        elif allowed_geo_ids is not None:
            stmt = stmt.where(GeographicEntity.id.in_(allowed_geo_ids))
    return stmt


def _ensure_entity_visible(session: Session, actor: User, entity: GeographicEntity) -> None:
    if not entity.is_active:
        raise AppError(
            code="GEO_ENTITY_NOT_FOUND", message="Geographic entity not found.", status_code=404
        )
    if is_platform_global_actor(actor):
        return
    if not entity_in_actor_scope(session, actor, entity):
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message=(
                "You do not have access to geographic entities outside your "
                "assigned organization or region."
            ),
            status_code=403,
        )


def _extract_centroid_and_bbox(
    entity: GeographicEntity,
) -> tuple[list[float] | None, list[float] | None]:
    centroid_coords: list[float] | None = None
    bbox_coords: list[float] | None = None

    if entity.centroid_geom is not None:
        pt = to_shape(entity.centroid_geom)
        centroid_coords = [round(float(pt.x), 6), round(float(pt.y), 6)]

    geom_for_bounds = entity.boundary_simplified_geom or entity.boundary_geom
    if geom_for_bounds is not None:
        bounds = to_shape(geom_for_bounds).bounds
        bbox_coords = [round(float(c), 6) for c in bounds]
        if centroid_coords is None:
            c = to_shape(geom_for_bounds).centroid
            centroid_coords = [round(float(c.x), 6), round(float(c.y), 6)]
    elif centroid_coords is not None:
        x, y = centroid_coords
        bbox_coords = [x, y, x, y]

    return centroid_coords, bbox_coords


def to_geo_entity_summary(
    entity: GeographicEntity, *, parent_name: str | None = None
) -> GeoEntitySummary:
    centroid, bbox = _extract_centroid_and_bbox(entity)
    return GeoEntitySummary(
        id=entity.id,
        organization_id=entity.organization_id,
        admin_level=entity.admin_level,  # type: ignore[arg-type]
        local_level_label=entity.local_level_label,
        official_name=entity.official_name,
        normalized_name=entity.normalized_name,
        lgd_code=entity.lgd_code,
        lgd_status=entity.lgd_status,  # type: ignore[arg-type]
        census_code=entity.census_code,
        external_source_code=entity.external_source_code,
        parent_id=entity.parent_id,
        parent_name=parent_name or (entity.parent.official_name if entity.parent else None),
        state_id=entity.state_id,
        district_id=entity.district_id,
        hierarchy_depth=entity.hierarchy_depth,
        hierarchy_path=entity.hierarchy_path,
        aliases=list(entity.aliases_json or []),
        centroid=centroid,
        bbox=bbox,
        area_sq_km=entity.area_sq_km,
        area_source=entity.area_source,
        geometry_status=entity.geometry_status,  # type: ignore[arg-type]
        epistemic_tier=entity.epistemic_tier,  # type: ignore[arg-type]
        verification_status=entity.verification_status,  # type: ignore[arg-type]
        confidence_score=entity.confidence_score,
        effective_date=entity.effective_date,
        is_synthetic=entity.is_synthetic,
        data_source_code=entity.data_source.code if entity.data_source else None,
        data_source_name=entity.data_source.name if entity.data_source else None,
    )


def get_geo_status(session: Session, actor: User) -> GeoStatusResponse:
    scoped_all = _scope_entities_query(
        session, select(GeographicEntity), actor, include_synthetic=True
    )
    rows = session.scalars(scoped_all).all()

    total_entities = len(rows)
    official_entities = sum(1 for r in rows if not r.is_synthetic)
    synthetic_entities = sum(1 for r in rows if r.is_synthetic)

    counts_by_level: dict[str, int] = {}
    for row in rows:
        counts_by_level[row.admin_level] = counts_by_level.get(row.admin_level, 0) + 1

    batch_stmt = select(func.max(GeoIngestionBatch.created_at))
    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            batch_stmt = batch_stmt.where(
                or_(
                    GeoIngestionBatch.organization_id.is_(None),
                    GeoIngestionBatch.organization_id == actor.organization_id,
                )
            )
        else:
            batch_stmt = batch_stmt.where(GeoIngestionBatch.organization_id.is_(None))
    last_ingestion_at = session.scalar(batch_stmt)

    pilot_active = official_entities > 0
    return GeoStatusResponse(
        pilot_district_status=(
            "KHORDHA_ODISHA_PILOT_ACTIVE" if pilot_active else "KHORDHA_ODISHA_PENDING_DATA"
        ),
        pilot_policy_note=(
            "Pilot district active: Khordha district, Odisha, India (LGD 386) — "
            "reconciled pilot boundaries and Census 2011 village codes loaded with "
            "unresolved LGD codes preserved as unavailable."
            if pilot_active
            else (
                "Pilot district selected: Khordha district, Odisha, India (LGD 386). "
                "Real Khordha boundaries have not yet been imported; only authorized or clearly "
                "labeled synthetic test datasets are shown."
            )
        ),
        official_dataset_ready=pilot_active,
        total_entities=total_entities,
        official_entities=official_entities,
        synthetic_entities=synthetic_entities,
        counts_by_level=counts_by_level,
        last_ingestion_at=last_ingestion_at,
        supported_formats=[
            "GeoJSON (.geojson/.json)",
            "ESRI Shapefile (.zip)",
            "GeoPackage (.gpkg)",
        ],
    )


def list_data_sources(session: Session, actor: User) -> list[DataSourceListItem]:
    sources = session.scalars(
        select(DataSource).order_by(DataSource.is_official.desc(), DataSource.name.asc())
    ).all()
    count_stmt = _scope_entities_query(
        session,
        select(GeographicEntity.data_source_id, func.count(GeographicEntity.id)),
        actor,
        include_synthetic=True,
    ).group_by(GeographicEntity.data_source_id)
    counts = dict(session.execute(count_stmt).all())
    return [
        DataSourceListItem(
            id=ds.id,
            code=ds.code,
            name=ds.name,
            source_type=ds.source_type,
            authority_name=ds.authority_name,
            source_url=ds.source_url,
            license=ds.license,
            default_epistemic_tier=ds.default_epistemic_tier,  # type: ignore[arg-type]
            description=ds.description,
            is_official=ds.is_official,
            entity_count=int(counts.get(ds.id, 0)),
        )
        for ds in sources
    ]


def search_geo_entities(
    session: Session,
    actor: User,
    *,
    q: str | None = None,
    admin_level: str | None = None,
    parent_id: uuid.UUID | None = None,
    root_only: bool = False,
    state_id: uuid.UUID | None = None,
    district_id: uuid.UUID | None = None,
    lgd_code: str | None = None,
    verification_status: str | None = None,
    source_code: str | None = None,
    include_synthetic: bool = True,
    page: int = 1,
    page_size: int = 25,
) -> PaginatedGeoEntitiesResponse:
    stmt = _scope_entities_query(session, select(GeographicEntity), actor, include_synthetic)

    if admin_level:
        stmt = stmt.where(GeographicEntity.admin_level == admin_level)
    if root_only:
        allowed_geo_ids = (
            None if is_platform_global_actor(actor) else _region_entity_ids(session, actor)
        )
        if allowed_geo_ids is not None and allowed_geo_ids != ():
            stmt = stmt.where(
                or_(
                    GeographicEntity.parent_id.is_(None),
                    ~GeographicEntity.parent_id.in_(allowed_geo_ids),
                )
            )
        else:
            stmt = stmt.where(GeographicEntity.parent_id.is_(None))
    elif parent_id is not None:
        stmt = stmt.where(GeographicEntity.parent_id == parent_id)
    if state_id is not None:
        stmt = stmt.where(GeographicEntity.state_id == state_id)
    if district_id is not None:
        stmt = stmt.where(GeographicEntity.district_id == district_id)
    if lgd_code and lgd_code.strip():
        stmt = stmt.where(GeographicEntity.lgd_code == lgd_code.strip())
    if verification_status:
        stmt = stmt.where(GeographicEntity.verification_status == verification_status)
    if source_code:
        stmt = stmt.join(GeographicEntity.data_source).where(DataSource.code == source_code)

    if q and q.strip():
        raw_q = q.strip()
        norm_q = f"%{normalize_geo_name(raw_q)}%"
        alias_subq = select(GeographicAlias.entity_id).where(
            GeographicAlias.normalized_alias.ilike(norm_q)
        )
        stmt = stmt.where(
            or_(
                GeographicEntity.normalized_name.ilike(norm_q),
                GeographicEntity.lgd_code == raw_q,
                GeographicEntity.lgd_code.ilike(f"{raw_q}%"),
                GeographicEntity.census_code == raw_q,
                GeographicEntity.id.in_(alias_subq),
            )
        )

    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    offset = (page - 1) * page_size
    rows = session.scalars(
        stmt.options(
            selectinload(GeographicEntity.parent),
            selectinload(GeographicEntity.data_source),
        )
        .order_by(GeographicEntity.hierarchy_depth.asc(), GeographicEntity.official_name.asc())
        .offset(offset)
        .limit(page_size)
    ).all()

    items = [to_geo_entity_summary(row) for row in rows]
    return PaginatedGeoEntitiesResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )


def get_geo_entity_detail(
    session: Session, actor: User, entity_id: uuid.UUID
) -> GeoEntityDetailResponse:
    entity = session.scalar(
        select(GeographicEntity)
        .options(
            selectinload(GeographicEntity.parent),
            selectinload(GeographicEntity.data_source),
        )
        .where(GeographicEntity.id == entity_id)
    )
    if entity is None:
        raise AppError(
            code="GEO_ENTITY_NOT_FOUND",
            message="Geographic entity not found.",
            status_code=404,
        )
    _ensure_entity_visible(session, actor, entity)

    # Walk ancestor chain safely (bounded to max 10 hops)
    ancestors: list[GeoAncestorItem] = []
    cur_parent_id = entity.parent_id
    visited = {entity.id}
    for _ in range(10):
        if cur_parent_id is None or cur_parent_id in visited:
            break
        visited.add(cur_parent_id)
        parent = session.get(GeographicEntity, cur_parent_id)
        if parent is None:
            break
        ancestors.append(
            GeoAncestorItem(
                id=parent.id,
                admin_level=parent.admin_level,  # type: ignore[arg-type]
                official_name=parent.official_name,
                lgd_code=parent.lgd_code,
            )
        )
        cur_parent_id = parent.parent_id
    ancestors.reverse()

    children_count = int(
        session.scalar(
            _scope_entities_query(
                session,
                select(func.count())
                .select_from(GeographicEntity)
                .where(GeographicEntity.parent_id == entity.id),
                actor,
                include_synthetic=True,
            )
        )
        or 0
    )

    summary = to_geo_entity_summary(entity)
    return GeoEntityDetailResponse(
        **summary.model_dump(),
        ancestors=ancestors,
        children_count=children_count,
        geometry_repair_note=entity.geometry_repair_note,
        source_crs=entity.source_crs,
        source_record_ref=entity.source_record_ref,
        properties=dict(entity.properties_json or {}),
        created_at=entity.created_at,
        updated_at=entity.updated_at,
    )


def get_entity_boundary(
    session: Session, actor: User, entity_id: uuid.UUID, *, simplified: bool = True
) -> GeoBoundaryResponse:
    entity = session.scalar(
        select(GeographicEntity)
        .options(
            selectinload(GeographicEntity.parent),
            selectinload(GeographicEntity.data_source),
        )
        .where(GeographicEntity.id == entity_id)
    )
    if entity is None:
        raise AppError(
            code="GEO_ENTITY_NOT_FOUND",
            message="Geographic entity not found.",
            status_code=404,
        )
    _ensure_entity_visible(session, actor, entity)

    geom_col = (
        GeographicEntity.boundary_simplified_geom
        if simplified and entity.boundary_simplified_geom is not None
        else GeographicEntity.boundary_geom
    )
    geojson_str = None
    if entity.boundary_geom is not None or entity.boundary_simplified_geom is not None:
        geojson_str = session.scalar(
            select(func.ST_AsGeoJSON(geom_col)).where(GeographicEntity.id == entity.id)
        )

    summary = to_geo_entity_summary(entity)
    feature = None
    if geojson_str:
        feature = GeoJsonFeature(
            id=str(entity.id),
            geometry=json.loads(geojson_str),
            properties=summary.model_dump(mode="json"),
        )
    return GeoBoundaryResponse(entity=summary, feature=feature, simplified=simplified)


def query_map_features(
    session: Session,
    actor: User,
    *,
    bbox: tuple[float, float, float, float] | None = None,
    admin_level: str | None = None,
    parent_id: uuid.UUID | None = None,
    include_synthetic: bool = True,
    simplified: bool = True,
    limit: int = 250,
) -> GeoJsonFeatureCollection:
    stmt = _scope_entities_query(session, select(GeographicEntity), actor, include_synthetic)
    if admin_level:
        stmt = stmt.where(GeographicEntity.admin_level == admin_level)
    if parent_id is not None:
        stmt = stmt.where(GeographicEntity.parent_id == parent_id)

    geom_col = (
        func.coalesce(GeographicEntity.boundary_simplified_geom, GeographicEntity.boundary_geom)
        if simplified
        else GeographicEntity.boundary_geom
    )
    stmt = stmt.where(
        or_(
            GeographicEntity.boundary_geom.is_not(None), GeographicEntity.centroid_geom.is_not(None)
        )
    )

    if bbox is not None:
        minx, miny, maxx, maxy = bbox
        envelope = func.ST_MakeEnvelope(minx, miny, maxx, maxy, 4326)
        stmt = stmt.where(
            or_(
                func.ST_Intersects(geom_col, envelope),
                func.ST_Intersects(GeographicEntity.centroid_geom, envelope),
            )
        )

    rows = session.execute(
        select(
            GeographicEntity,
            func.ST_AsGeoJSON(func.coalesce(geom_col, GeographicEntity.centroid_geom)),
        )
        .select_from(GeographicEntity)
        .options(
            selectinload(GeographicEntity.parent),
            selectinload(GeographicEntity.data_source),
        )
        .where(GeographicEntity.id.in_(stmt.with_only_columns(GeographicEntity.id)))
        .order_by(GeographicEntity.hierarchy_depth.asc(), GeographicEntity.official_name.asc())
        .limit(limit)
    ).all()

    features: list[GeoJsonFeature] = []
    for entity, geojson_text in rows:
        if not geojson_text:
            continue
        summary = to_geo_entity_summary(entity)
        features.append(
            GeoJsonFeature(
                id=str(entity.id),
                geometry=json.loads(geojson_text),
                properties=summary.model_dump(mode="json"),
            )
        )

    return GeoJsonFeatureCollection(
        features=features,
        metadata={
            "returned_count": len(features),
            "limit": limit,
            "simplified": simplified,
            "crs": "EPSG:4326",
            "pilot_district_status": (
                "KHORDHA_ODISHA_PILOT_ACTIVE"
                if any(not f.properties.get("is_synthetic", False) for f in features)
                else "KHORDHA_ODISHA_PENDING_DATA"
            ),
        },
    )


def lookup_entities_at_point(
    session: Session,
    actor: User,
    *,
    lng: float,
    lat: float,
    include_synthetic: bool = True,
) -> GeoPointLookupResponse:
    """Return containing administrative entities ordered from broadest to finest."""
    pt = func.ST_SetSRID(func.ST_MakePoint(lng, lat), 4326)
    stmt = (
        _scope_entities_query(session, select(GeographicEntity), actor, include_synthetic)
        .options(
            selectinload(GeographicEntity.parent),
            selectinload(GeographicEntity.data_source),
        )
        .where(GeographicEntity.boundary_geom.is_not(None))
        .where(func.ST_Intersects(GeographicEntity.boundary_geom, pt))
        .order_by(GeographicEntity.hierarchy_depth.asc(), GeographicEntity.official_name.asc())
    )
    rows = session.scalars(stmt).all()
    return GeoPointLookupResponse(
        lng=lng,
        lat=lat,
        matches=[to_geo_entity_summary(row) for row in rows],
    )


def to_batch_item(batch: GeoIngestionBatch) -> GeoIngestionBatchItem:
    return GeoIngestionBatchItem(
        id=batch.id,
        organization_id=batch.organization_id,
        uploaded_by_user_id=batch.uploaded_by_user_id,
        data_source_code=batch.data_source.code if batch.data_source else "",
        data_source_name=batch.data_source.name if batch.data_source else "",
        filename=batch.filename,
        file_format=batch.file_format,
        file_checksum_sha256=batch.file_checksum_sha256,
        source_crs=batch.source_crs,
        source_publication_date=batch.source_publication_date,
        mode=batch.mode,  # type: ignore[arg-type]
        status=batch.status,
        epistemic_tier=batch.epistemic_tier,  # type: ignore[arg-type]
        is_synthetic=batch.is_synthetic,
        total_records=batch.total_records,
        valid_records=batch.valid_records,
        invalid_records=batch.invalid_records,
        duplicate_records=batch.duplicate_records,
        missing_identifiers=batch.missing_identifiers,
        missing_parents=batch.missing_parents,
        invalid_geometries=batch.invalid_geometries,
        repaired_geometries=batch.repaired_geometries,
        imported_records=batch.imported_records,
        updated_records=batch.updated_records,
        rejected_records=batch.rejected_records,
        skipped_lower_quality=batch.skipped_lower_quality,
        summary=dict(batch.summary_json or {}),
        created_at=batch.created_at,
        completed_at=batch.completed_at,
    )


def list_ingestion_batches(
    session: Session, actor: User, *, page: int = 1, page_size: int = 20
) -> PaginatedGeoBatchesResponse:
    stmt = select(GeoIngestionBatch)
    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            stmt = stmt.where(GeoIngestionBatch.organization_id == actor.organization_id)
        else:
            stmt = stmt.where(GeoIngestionBatch.organization_id.is_(None))

    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    offset = (page - 1) * page_size
    rows = session.scalars(
        stmt.options(selectinload(GeoIngestionBatch.data_source))
        .order_by(GeoIngestionBatch.created_at.desc())
        .offset(offset)
        .limit(page_size)
    ).all()
    items = [to_batch_item(b) for b in rows]
    return PaginatedGeoBatchesResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )


def get_ingestion_batch_detail(
    session: Session, actor: User, batch_id: uuid.UUID
) -> GeoIngestionBatchDetailResponse:
    batch = session.scalar(
        select(GeoIngestionBatch)
        .options(
            selectinload(GeoIngestionBatch.data_source),
            selectinload(GeoIngestionBatch.rejections),
        )
        .where(GeoIngestionBatch.id == batch_id)
    )
    if batch is None:
        raise AppError(
            code="BATCH_NOT_FOUND", message="Ingestion batch not found.", status_code=404
        )

    if not is_platform_global_actor(actor):
        if batch.organization_id != actor.organization_id:
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message="You cannot inspect ingestion batches belonging to another organization.",
                status_code=403,
            )

    rejections = sorted(batch.rejections, key=lambda r: (r.row_index, r.created_at))
    return GeoIngestionBatchDetailResponse(
        batch=to_batch_item(batch),
        rejections=[
            GeoIngestionRejectionItem(
                id=rej.id,
                row_index=rej.row_index,
                source_identifier=rej.source_identifier,
                official_name=rej.official_name,
                admin_level=rej.admin_level,
                rejection_code=rej.rejection_code,
                rejection_reason=rej.rejection_reason,
                raw_properties=dict(rej.raw_properties or {}),
                created_at=rej.created_at,
            )
            for rej in rejections[:200]
        ],
    )
