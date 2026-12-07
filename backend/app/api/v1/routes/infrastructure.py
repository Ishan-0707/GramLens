"""Phase 4 FastAPI endpoints for infrastructure taxonomy, facilities, provenance, and ingestion."""

import json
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
from app.modules.infrastructure.schemas import (
    CapacityUpdateRequest,
    CategoryCreateRequest,
    ConditionUpdateRequest,
    DeactivateFacilityRequest,
    FacilityCreateRequest,
    FacilityDetailResponse,
    FacilityGeoJsonResponse,
    FacilitySummaryItem,
    FacilityTypeCreateRequest,
    FacilityTypeSummary,
    FacilityUpdateRequest,
    InfraIngestionBatchDetailResponse,
    InfraInventorySummaryResponse,
    InfrastructureCategoryItem,
    OperationalStatusUpdateRequest,
    PaginatedFacilitiesResponse,
    PaginatedInfraBatchesResponse,
    ProvenanceCreateRequest,
    ServiceCoverageInput,
    VerificationActionRequest,
)
from app.modules.infrastructure.service import (
    add_provenance_observation,
    add_service_coverage,
    create_category,
    create_facility,
    create_facility_type,
    deactivate_facility,
    get_facilities_geojson,
    get_facility_detail,
    get_inventory_summary,
    list_facilities,
    list_taxonomy,
    update_facility,
    update_operational_status,
    update_physical_condition,
    upsert_capacity_metrics,
    verify_facility,
)
from app.modules.ingestion.infra_ingestion import (
    commit_infra_ingestion_batch,
    get_infra_batch_detail,
    list_infra_batches,
    upload_and_validate_infra_dataset,
)
from app.modules.ingestion.uploads import read_upload_limited

router = APIRouter(prefix="/infrastructure", tags=["Infrastructure & Public Services"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

InfraReadDep = Annotated[User, Depends(require_permissions("infra:read"))]
InfraCreateDep = Annotated[User, Depends(require_permissions("infra:create"))]
InfraUpdateDep = Annotated[User, Depends(require_permissions("infra:update"))]
InfraVerifyDep = Annotated[User, Depends(require_permissions("infra:verify"))]
TaxonomyManageDep = Annotated[User, Depends(require_permissions("infra:taxonomy:manage"))]
InfraUploadDep = Annotated[User, Depends(require_permissions("infra:ingest:upload"))]
InfraCommitDep = Annotated[User, Depends(require_permissions("infra:ingest:commit"))]


# ---------------------------------------------------------------------------
# Taxonomy Routes
# ---------------------------------------------------------------------------
@router.get(
    "/taxonomy/categories",
    response_model=list[InfrastructureCategoryItem],
    summary="List configurable infrastructure categories and facility sub-types",
)
def get_taxonomy_categories(
    session: DbSessionDep,
    _actor: InfraReadDep,
    include_inactive: Annotated[bool, Query()] = False,
) -> list[InfrastructureCategoryItem]:
    return list_taxonomy(session, include_inactive=include_inactive)


@router.post(
    "/taxonomy/categories",
    response_model=InfrastructureCategoryItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new configurable infrastructure category",
)
def post_taxonomy_category(
    request: Request,
    payload: CategoryCreateRequest,
    session: DbSessionDep,
    actor: TaxonomyManageDep,
) -> InfrastructureCategoryItem:
    ip = request.client.host if request.client else None
    return create_category(session, actor=actor, payload=payload, ip_address=ip)


@router.post(
    "/taxonomy/types",
    response_model=FacilityTypeSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Add a new facility sub-type under an existing category",
)
def post_taxonomy_type(
    request: Request,
    payload: FacilityTypeCreateRequest,
    session: DbSessionDep,
    actor: TaxonomyManageDep,
) -> FacilityTypeSummary:
    ip = request.client.host if request.client else None
    return create_facility_type(session, actor=actor, payload=payload, ip_address=ip)


# ---------------------------------------------------------------------------
# Inventory Reporting & Map GeoJSON
# ---------------------------------------------------------------------------
@router.get(
    "/summary",
    response_model=InfraInventorySummaryResponse,
    summary="Factual facility inventory summary (without gap or adequacy scoring)",
)
def get_infra_summary(
    session: DbSessionDep,
    actor: InfraReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> InfraInventorySummaryResponse:
    return get_inventory_summary(session, actor, include_synthetic=include_synthetic)


@router.get(
    "/features",
    response_model=FacilityGeoJsonResponse,
    summary="GeoJSON FeatureCollection of geolocated facilities for Phase 3 MapLibre integration",
)
def get_infra_geojson_features(
    session: DbSessionDep,
    actor: InfraReadDep,
    category_code: Annotated[str | None, Query(max_length=64)] = None,
    geographic_entity_id: Annotated[uuid.UUID | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=500)] = 300,
) -> FacilityGeoJsonResponse:
    return get_facilities_geojson(
        session,
        actor,
        category_code=category_code,
        geographic_entity_id=geographic_entity_id,
        include_synthetic=include_synthetic,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# Facility CRUD, Separated State, Capacity, Coverage, Provenance & Verification
# ---------------------------------------------------------------------------
@router.get(
    "/facilities",
    response_model=PaginatedFacilitiesResponse,
    summary=(
        "Search and filter facilities by category, type, geography, "
        "operational status, and verification status"
    ),
)
def get_facilities(
    session: DbSessionDep,
    actor: InfraReadDep,
    q: Annotated[str | None, Query(max_length=120)] = None,
    category_code: Annotated[str | None, Query(max_length=64)] = None,
    facility_type_code: Annotated[str | None, Query(max_length=80)] = None,
    geographic_entity_id: Annotated[uuid.UUID | None, Query()] = None,
    operational_status: Annotated[str | None, Query(max_length=40)] = None,
    physical_condition: Annotated[str | None, Query(max_length=24)] = None,
    verification_status: Annotated[str | None, Query(max_length=32)] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    sort_by: Annotated[
        str, Query(pattern="^(updated_at|facility_name|verification_status|operational_status)$")
    ] = "updated_at",
    sort_dir: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedFacilitiesResponse:
    return list_facilities(
        session,
        actor,
        q=q,
        category_code=category_code,
        facility_type_code=facility_type_code,
        geographic_entity_id=geographic_entity_id,
        operational_status=operational_status,
        physical_condition=physical_condition,
        verification_status=verification_status,
        include_synthetic=include_synthetic,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/facilities",
    response_model=FacilityDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary=(
        "Create a new infrastructure or public-service facility with "
        "structured attributes & provenance"
    ),
)
def post_facility(
    request: Request,
    payload: FacilityCreateRequest,
    session: DbSessionDep,
    actor: InfraCreateDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return create_facility(session, actor=actor, payload=payload, ip_address=ip)


@router.get(
    "/facilities/{facility_id}",
    response_model=FacilityDetailResponse,
    summary=(
        "Retrieve full facility profile, capacity metrics, service coverage, "
        "provenance, and change history"
    ),
)
def get_single_facility(
    facility_id: uuid.UUID,
    session: DbSessionDep,
    actor: InfraReadDep,
) -> FacilityDetailResponse:
    return get_facility_detail(session, actor, facility_id)


@router.patch(
    "/facilities/{facility_id}",
    response_model=FacilityDetailResponse,
    summary="Update core facility metadata, coordinates, ownership, or schema attributes",
)
def patch_single_facility(
    facility_id: uuid.UUID,
    request: Request,
    payload: FacilityUpdateRequest,
    session: DbSessionDep,
    actor: InfraUpdateDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return update_facility(
        session, actor=actor, facility_id=facility_id, payload=payload, ip_address=ip
    )


@router.patch(
    "/facilities/{facility_id}/operational",
    response_model=FacilityDetailResponse,
    summary="Update operational status independently from existence and physical condition",
)
def patch_facility_operational_status(
    facility_id: uuid.UUID,
    request: Request,
    payload: OperationalStatusUpdateRequest,
    session: DbSessionDep,
    actor: InfraUpdateDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return update_operational_status(
        session, actor=actor, facility_id=facility_id, payload=payload, ip_address=ip
    )


@router.patch(
    "/facilities/{facility_id}/condition",
    response_model=FacilityDetailResponse,
    summary="Record physical condition assessment independently from operational status",
)
def patch_facility_condition(
    facility_id: uuid.UUID,
    request: Request,
    payload: ConditionUpdateRequest,
    session: DbSessionDep,
    actor: InfraUpdateDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return update_physical_condition(
        session, actor=actor, facility_id=facility_id, payload=payload, ip_address=ip
    )


@router.put(
    "/facilities/{facility_id}/capacity",
    response_model=FacilityDetailResponse,
    summary="Upsert category-appropriate structured capacity metrics",
)
def put_facility_capacity(
    facility_id: uuid.UUID,
    request: Request,
    payload: CapacityUpdateRequest,
    session: DbSessionDep,
    actor: InfraUpdateDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return upsert_capacity_metrics(
        session, actor=actor, facility_id=facility_id, payload=payload, ip_address=ip
    )


@router.post(
    "/facilities/{facility_id}/coverage",
    response_model=FacilityDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add structured service coverage observation (households/population/villages served)",
)
def post_facility_coverage(
    facility_id: uuid.UUID,
    request: Request,
    payload: ServiceCoverageInput,
    session: DbSessionDep,
    actor: InfraUpdateDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return add_service_coverage(
        session, actor=actor, facility_id=facility_id, payload=payload, ip_address=ip
    )


@router.post(
    "/facilities/{facility_id}/provenance",
    response_model=FacilityDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary=(
        "Attach additional source observation (preserving conflicting observations "
        "without overwriting)"
    ),
)
def post_facility_provenance(
    facility_id: uuid.UUID,
    request: Request,
    payload: ProvenanceCreateRequest,
    session: DbSessionDep,
    actor: InfraUpdateDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return add_provenance_observation(
        session, actor=actor, facility_id=facility_id, payload=payload, ip_address=ip
    )


@router.post(
    "/facilities/{facility_id}/verify",
    response_model=FacilityDetailResponse,
    summary=(
        "Verify, reject, mark outdated, or resolve conflicting "
        "facility/provenance observations"
    ),
)
def post_verify_facility(
    facility_id: uuid.UUID,
    request: Request,
    payload: VerificationActionRequest,
    session: DbSessionDep,
    actor: InfraVerifyDep,
) -> FacilityDetailResponse:
    ip = request.client.host if request.client else None
    return verify_facility(
        session, actor=actor, facility_id=facility_id, payload=payload, ip_address=ip
    )


@router.post(
    "/facilities/{facility_id}/deactivate",
    response_model=FacilitySummaryItem,
    summary="Deactivate a facility record cleanly while preserving history and audit trail",
)
def post_deactivate_facility(
    facility_id: uuid.UUID,
    request: Request,
    payload: DeactivateFacilityRequest,
    session: DbSessionDep,
    actor: InfraVerifyDep,
) -> FacilitySummaryItem:
    ip = request.client.host if request.client else None
    return deactivate_facility(
        session, actor=actor, facility_id=facility_id, reason=payload.reason, ip_address=ip
    )


# ---------------------------------------------------------------------------
# Ingestion Routes (Upload + Validate/Preview -> Explicit Commit)
# ---------------------------------------------------------------------------
@router.post(
    "/ingestion/upload",
    response_model=InfraIngestionBatchDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and validate a CSV, XLSX, or GeoJSON infrastructure dataset with preview",
)
async def upload_infra_dataset(
    request: Request,
    session: DbSessionDep,
    settings: SettingsDep,
    actor: InfraUploadDep,
    file: Annotated[UploadFile, File(...)],
    source_type: Annotated[str, Form()] = "authorized_submission",
    source_name: Annotated[str, Form()] = "Uploaded Infrastructure Dataset",
    source_organization: Annotated[str | None, Form()] = None,
    source_url: Annotated[str | None, Form()] = None,
    collection_date: Annotated[date | None, Form()] = None,
    publication_date: Annotated[date | None, Form()] = None,
    epistemic_classification: Annotated[str, Form()] = "user_submitted",
    default_category_code: Annotated[str | None, Form()] = None,
    default_facility_type_code: Annotated[str | None, Form()] = None,
    organization_id: Annotated[str | None, Form()] = None,
    column_mapping_json: Annotated[str | None, Form()] = None,
    is_synthetic: Annotated[bool, Form()] = False,
    idempotency_key: Annotated[str | None, Form()] = None,
) -> InfraIngestionBatchDetailResponse:
    raw_bytes = await read_upload_limited(
        file, max_bytes=settings.geo_max_upload_mb * 1024 * 1024
    )
    parsed_org: uuid.UUID | None = None
    if organization_id and organization_id.strip():
        try:
            parsed_org = uuid.UUID(organization_id.strip())
        except ValueError as exc:
            raise AppError(
                code="INVALID_ORGANIZATION_UUID",
                message="organization_id must be a valid UUID.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

    parsed_mapping: dict[str, str] | None = None
    if column_mapping_json and column_mapping_json.strip():
        try:
            raw_map = json.loads(column_mapping_json)
            if not isinstance(raw_map, dict):
                raise ValueError("must be object")
            parsed_mapping = {str(k): str(v) for k, v in raw_map.items()}
        except Exception as exc:
            raise AppError(
                code="INVALID_COLUMN_MAPPING",
                message=(
                    "column_mapping_json must be a valid JSON object mapping "
                    "source columns to target fields."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

    ip = request.client.host if request.client else None
    return upload_and_validate_infra_dataset(
        session,
        settings=settings,
        actor=actor,
        filename=file.filename or "facilities.csv",
        raw_bytes=raw_bytes,
        source_type=source_type.strip(),
        source_name=source_name.strip(),
        source_organization=source_organization,
        source_url=source_url,
        collection_date=collection_date,
        publication_date=publication_date,
        epistemic_classification=epistemic_classification.strip(),
        default_category_code=default_category_code.strip() if default_category_code else None,
        default_facility_type_code=default_facility_type_code.strip()
        if default_facility_type_code
        else None,
        organization_id=parsed_org,
        column_mapping=parsed_mapping,
        is_synthetic=is_synthetic,
        idempotency_key=idempotency_key,
        ip_address=ip,
    )


@router.post(
    "/ingestion/batches/{batch_id}/commit",
    response_model=InfraIngestionBatchDetailResponse,
    summary="Explicitly and idempotently commit validated infrastructure batch records",
)
def commit_infra_dataset_batch(
    batch_id: uuid.UUID,
    request: Request,
    session: DbSessionDep,
    actor: InfraCommitDep,
) -> InfraIngestionBatchDetailResponse:
    ip = request.client.host if request.client else None
    return commit_infra_ingestion_batch(session, actor=actor, batch_id=batch_id, ip_address=ip)


@router.get(
    "/ingestion/batches",
    response_model=PaginatedInfraBatchesResponse,
    summary="List infrastructure ingestion batches",
)
def get_infra_batches(
    session: DbSessionDep,
    actor: InfraUploadDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaginatedInfraBatchesResponse:
    return list_infra_batches(session, actor, page=page, page_size=page_size)


@router.get(
    "/ingestion/batches/{batch_id}",
    response_model=InfraIngestionBatchDetailResponse,
    summary="Retrieve infrastructure ingestion batch preview, summary counts, and rejections",
)
def get_infra_batch(
    batch_id: uuid.UUID,
    session: DbSessionDep,
    actor: InfraUploadDep,
) -> InfraIngestionBatchDetailResponse:
    return get_infra_batch_detail(session, actor, batch_id)
