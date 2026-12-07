"""Business logic for Phase 4 infrastructure taxonomy, facilities, provenance & history."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from geoalchemy2.shape import from_shape
from shapely.geometry import Point
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.auth import Organization, User
from app.models.geo import GeographicEntity
from app.models.infrastructure import (
    Facility,
    FacilityCapacityMetric,
    FacilityHistory,
    FacilityProvenanceRecord,
    FacilityServiceCoverage,
    InfraIngestionBatch,
    InfrastructureCategory,
    InfrastructureFacilityType,
)
from app.modules.auth.service import extract_user_roles_and_permissions, record_audit_log
from app.modules.geo.spatial import normalize_geo_name
from app.modules.infrastructure.schemas import (
    CapacityMetricItem,
    CapacityUpdateRequest,
    CategoryCreateRequest,
    ConditionUpdateRequest,
    FacilityCreateRequest,
    FacilityDetailResponse,
    FacilityGeoJsonResponse,
    FacilityGeoRef,
    FacilityHistoryItem,
    FacilitySummaryItem,
    FacilityTypeCreateRequest,
    FacilityTypeSummary,
    FacilityUpdateRequest,
    InfraIngestionBatchItem,
    InfraInventorySummaryResponse,
    InfrastructureCategoryItem,
    OperationalStatusUpdateRequest,
    PaginatedFacilitiesResponse,
    ProvenanceCreateRequest,
    ProvenanceRecordItem,
    ServiceCoverageInput,
    ServiceCoverageItem,
    VerificationActionRequest,
)
from app.modules.infrastructure.validation import (
    compute_data_quality,
    validate_and_normalize_capacity_metrics,
    validate_facility_attributes,
)


def is_platform_global_actor(user: User) -> bool:
    """Return True only if actor holds the Platform Owner role."""
    roles, _, _ = extract_user_roles_and_permissions(user)
    return any(role.name == "super_admin" for role in roles)


def _get_assigned_region_entity_ids(session: Session, region_code: str) -> set[uuid.UUID]:
    """Resolve matching region IDs so subtree checks stay fast and unambiguous."""
    matches = session.scalars(
        select(GeographicEntity.id).where(
            GeographicEntity.is_active.is_(True),
            or_(
                GeographicEntity.lgd_code == region_code,
                GeographicEntity.external_source_code == region_code,
            ),
        )
    ).all()
    return set(matches)


def _apply_facility_scope(stmt, session: Session, actor: User, *, include_synthetic: bool):
    stmt = stmt.where(Facility.is_active.is_(True))
    if not include_synthetic:
        stmt = stmt.where(Facility.is_synthetic.is_(False))

    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            stmt = stmt.where(
                or_(
                    Facility.organization_id.is_(None),
                    Facility.organization_id == actor.organization_id,
                )
            )
        else:
            stmt = stmt.where(Facility.organization_id.is_(None))

        if actor.assigned_region_code and actor.assigned_region_code.strip():
            code = actor.assigned_region_code.strip()
            allowed_root_ids = _get_assigned_region_entity_ids(session, code)
            if not allowed_root_ids:
                stmt = stmt.where(Facility.id.is_(None))
            else:
                path_clauses = [
                    GeographicEntity.hierarchy_path.ilike(f"%{str(rid)}%")
                    for rid in allowed_root_ids
                ]
                allowed_geo_subq = select(GeographicEntity.id).where(
                    GeographicEntity.is_active.is_(True),
                    or_(GeographicEntity.id.in_(allowed_root_ids), *path_clauses),
                )
                stmt = stmt.where(Facility.geographic_entity_id.in_(allowed_geo_subq))

    return stmt


def ensure_geo_entity_accessible(
    session: Session, actor: User, geo_entity: GeographicEntity
) -> None:
    """Enforce org scope and optional assigned_region_code scope on geographic links."""
    if not geo_entity.is_active:
        raise AppError(
            code="GEO_ENTITY_NOT_FOUND",
            message="Referenced geographic entity does not exist or is inactive.",
            status_code=404,
        )
    if is_platform_global_actor(actor):
        return
    if (
        geo_entity.organization_id is not None
        and geo_entity.organization_id != actor.organization_id
    ):
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message="Cannot associate facility with a geographic unit outside your organization.",
            status_code=403,
        )
    if actor.assigned_region_code and actor.assigned_region_code.strip():
        code = actor.assigned_region_code.strip()
        allowed_roots = _get_assigned_region_entity_ids(session, code)
        if not allowed_roots:
            raise AppError(
                code="GEOGRAPHIC_SCOPE_DENIED",
                message=f"Assigned region code '{code}' has no accessible geographic entities.",
                status_code=403,
            )
        in_subtree = geo_entity.id in allowed_roots or any(
            str(rid) in (geo_entity.hierarchy_path or "") for rid in allowed_roots
        )
        if not in_subtree:
            raise AppError(
                code="GEOGRAPHIC_SCOPE_DENIED",
                message=(
                    "Target geographic entity lies outside your assigned "
                    "administrative region."
                ),
                status_code=403,
            )


def ensure_facility_accessible(
    session: Session,
    actor: User,
    facility: Facility,
    *,
    for_mutation: bool = False,
) -> None:
    if not facility.is_active:
        raise AppError(
            code="FACILITY_NOT_FOUND",
            message="Facility not found or has been deactivated.",
            status_code=404,
        )
    if is_platform_global_actor(actor):
        return
    if for_mutation and facility.organization_id is None:
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message=(
                "Shared reference facilities require state/platform admin "
                "governance to modify."
            ),
            status_code=403,
        )
    if facility.organization_id is not None and facility.organization_id != actor.organization_id:
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message="You do not have access to facilities belonging to another organization.",
            status_code=403,
        )
    if actor.assigned_region_code and actor.assigned_region_code.strip():
        geo = facility.geographic_entity or session.get(
            GeographicEntity, facility.geographic_entity_id
        )
        if geo is not None:
            ensure_geo_entity_accessible(session, actor, geo)


def _facility_query_options():
    return (
        selectinload(Facility.category),
        selectinload(Facility.facility_type),
        selectinload(Facility.geographic_entity),
        selectinload(Facility.capacity_metrics),
        selectinload(Facility.service_coverages),
        selectinload(Facility.provenance_records),
        selectinload(Facility.history_entries),
    )


def _sync_facility_quality(session: Session, facility: Facility) -> None:
    prov_rows = session.scalars(
        select(FacilityProvenanceRecord).where(FacilityProvenanceRecord.facility_id == facility.id)
    ).all()
    has_conflict = any(p.is_conflicting and p.verification_status != "rejected" for p in prov_rows)
    q_status, q_issues = compute_data_quality(
        latitude=facility.latitude,
        longitude=facility.longitude,
        external_identifier=facility.external_identifier,
        operational_status=facility.operational_status,
        physical_condition=facility.physical_condition,
        verification_status=facility.verification_status,
        last_verified_at=facility.last_verified_at,
        has_provenance=len(prov_rows) > 0,
        has_conflict=has_conflict,
    )
    facility.data_quality_status = q_status
    facility.data_quality_issues = q_issues


def record_facility_history(
    session: Session,
    *,
    facility_id: uuid.UUID,
    change_type: str,
    previous_values: dict[str, Any],
    new_values: dict[str, Any],
    changed_by: uuid.UUID | None,
    reason: str | None = None,
    provenance_record_id: uuid.UUID | None = None,
) -> None:
    session.add(
        FacilityHistory(
            facility_id=facility_id,
            change_type=change_type,
            previous_values=previous_values,
            new_values=new_values,
            reason=reason,
            provenance_record_id=provenance_record_id,
            changed_by=changed_by,
        )
    )


def to_facility_summary(facility: Facility) -> FacilitySummaryItem:
    has_conflict = any(
        p.is_conflicting and p.verification_status != "rejected"
        for p in (facility.provenance_records or [])
    )
    return FacilitySummaryItem(
        id=facility.id,
        organization_id=facility.organization_id,
        facility_name=facility.facility_name,
        category_id=facility.category_id,
        category_code=facility.category.code,
        category_name=facility.category.name,
        facility_type_id=facility.facility_type_id,
        facility_type_code=facility.facility_type.code,
        facility_type_name=facility.facility_type.name,
        geographic_entity=FacilityGeoRef(
            id=facility.geographic_entity.id,
            official_name=facility.geographic_entity.official_name,
            admin_level=facility.geographic_entity.admin_level,
            lgd_code=facility.geographic_entity.lgd_code,
        ),
        latitude=facility.latitude,
        longitude=facility.longitude,
        ownership_type=facility.ownership_type,  # type: ignore[arg-type]
        managing_authority=facility.managing_authority,
        external_identifier=facility.external_identifier,
        operational_status=facility.operational_status,  # type: ignore[arg-type]
        physical_condition=facility.physical_condition,  # type: ignore[arg-type]
        verification_status=facility.verification_status,  # type: ignore[arg-type]
        epistemic_classification=facility.epistemic_classification,  # type: ignore[arg-type]
        data_quality_status=facility.data_quality_status,
        data_quality_issues=list(facility.data_quality_issues or []),
        last_verified_at=facility.last_verified_at,
        is_synthetic=facility.is_synthetic,
        is_active=facility.is_active,
        has_conflicting_sources=has_conflict,
        updated_at=facility.updated_at,
    )


def to_facility_detail(facility: Facility) -> FacilityDetailResponse:
    summary = to_facility_summary(facility)
    metrics = sorted(facility.capacity_metrics, key=lambda m: m.metric_key)
    coverages = sorted(facility.service_coverages, key=lambda c: c.created_at, reverse=True)
    provs = sorted(facility.provenance_records, key=lambda p: p.created_at, reverse=True)
    hist = sorted(facility.history_entries, key=lambda h: h.changed_at, reverse=True)

    return FacilityDetailResponse(
        **summary.model_dump(),
        description=facility.description,
        address=facility.address,
        establishment_year=facility.establishment_year,
        facility_reference_code=facility.facility_reference_code,
        operational_notes=facility.operational_notes,
        operational_updated_at=facility.operational_updated_at,
        condition_notes=facility.condition_notes,
        condition_assessed_at=facility.condition_assessed_at,
        attributes=dict(facility.attributes_json or {}),
        capacity_metrics=[
            CapacityMetricItem(
                id=m.id,
                metric_key=m.metric_key,
                metric_label=m.metric_label,
                numeric_value=m.numeric_value,
                text_value=m.text_value,
                unit=m.unit,
                measurement_date=m.measurement_date,
                provenance_record_id=m.provenance_record_id,
                updated_at=m.updated_at,
            )
            for m in metrics
        ],
        service_coverages=[
            ServiceCoverageItem(
                id=c.id,
                households_served=c.households_served,
                population_served=c.population_served,
                villages_served_count=c.villages_served_count,
                served_geographic_entity_ids=list(c.served_geographic_entity_ids or []),
                coverage_description=c.coverage_description,
                service_area_sq_km=c.service_area_sq_km,
                coverage_basis=c.coverage_basis,  # type: ignore[arg-type]
                source_name=c.source_name,
                measurement_date=c.measurement_date,
                created_at=c.created_at,
            )
            for c in coverages
        ],
        provenance_records=[
            ProvenanceRecordItem(
                id=p.id,
                facility_id=p.facility_id,
                source_type=p.source_type,  # type: ignore[arg-type]
                source_name=p.source_name,
                source_organization=p.source_organization,
                source_url=p.source_url,
                collection_date=p.collection_date,
                publication_date=p.publication_date,
                last_verification_date=p.last_verification_date,
                ingestion_method=p.ingestion_method,
                external_identifier=p.external_identifier,
                supporting_document_ref=p.supporting_document_ref,
                source_checksum=p.source_checksum,
                import_batch_id=p.import_batch_id,
                epistemic_classification=p.epistemic_classification,  # type: ignore[arg-type]
                verification_status=p.verification_status,  # type: ignore[arg-type]
                is_conflicting=p.is_conflicting,
                conflict_notes=p.conflict_notes,
                observed_payload=dict(p.observed_payload or {}),
                reviewed_by=p.reviewed_by,
                reviewed_at=p.reviewed_at,
                review_notes=p.review_notes,
                created_at=p.created_at,
            )
            for p in provs
        ],
        history=[
            FacilityHistoryItem(
                id=h.id,
                change_type=h.change_type,
                previous_values=dict(h.previous_values or {}),
                new_values=dict(h.new_values or {}),
                reason=h.reason,
                provenance_record_id=h.provenance_record_id,
                changed_by=h.changed_by,
                changed_at=h.changed_at,
            )
            for h in hist
        ],
        created_at=facility.created_at,
    )


# ---------------------------------------------------------------------------
# Taxonomy Services
# ---------------------------------------------------------------------------
def list_taxonomy(
    session: Session, *, include_inactive: bool = False
) -> list[InfrastructureCategoryItem]:
    stmt = (
        select(InfrastructureCategory)
        .options(selectinload(InfrastructureCategory.facility_types))
        .order_by(InfrastructureCategory.display_order.asc(), InfrastructureCategory.name.asc())
    )
    if not include_inactive:
        stmt = stmt.where(InfrastructureCategory.is_active.is_(True))
    cats = session.scalars(stmt).all()
    return [
        InfrastructureCategoryItem(
            id=c.id,
            code=c.code,
            name=c.name,
            description=c.description,
            icon_key=c.icon_key,
            display_order=c.display_order,
            attribute_schema=dict(c.attribute_schema or {}),
            capacity_metrics_schema=list(c.capacity_metrics_schema or []),
            is_system=c.is_system,
            is_active=c.is_active,
            facility_types=[
                FacilityTypeSummary(
                    id=ft.id,
                    category_id=ft.category_id,
                    code=ft.code,
                    name=ft.name,
                    description=ft.description,
                    extra_attribute_schema=ft.extra_attribute_schema,
                    is_system=ft.is_system,
                    is_active=ft.is_active,
                )
                for ft in sorted(c.facility_types, key=lambda x: x.name)
                if include_inactive or ft.is_active
            ],
        )
        for c in cats
    ]


def create_category(
    session: Session, *, actor: User, payload: CategoryCreateRequest, ip_address: str | None = None
) -> InfrastructureCategoryItem:
    existing = session.scalar(
        select(InfrastructureCategory).where(InfrastructureCategory.code == payload.code.strip())
    )
    if existing is not None:
        raise AppError(
            code="CATEGORY_EXISTS",
            message=f"Category code '{payload.code}' already exists.",
            status_code=409,
        )
    cat = InfrastructureCategory(
        code=payload.code.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        icon_key=payload.icon_key.strip(),
        display_order=payload.display_order,
        attribute_schema=payload.attribute_schema,
        capacity_metrics_schema=[m.model_dump() for m in payload.capacity_metrics_schema],
        is_system=False,
        is_active=True,
    )
    session.add(cat)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.category_created",
        resource_type="infrastructure_category",
        resource_id=str(cat.id),
        details={"code": cat.code, "name": cat.name},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(cat)
    return InfrastructureCategoryItem(
        id=cat.id,
        code=cat.code,
        name=cat.name,
        description=cat.description,
        icon_key=cat.icon_key,
        display_order=cat.display_order,
        attribute_schema=dict(cat.attribute_schema or {}),
        capacity_metrics_schema=list(cat.capacity_metrics_schema or []),
        is_system=cat.is_system,
        is_active=cat.is_active,
        facility_types=[],
    )


def create_facility_type(
    session: Session,
    *,
    actor: User,
    payload: FacilityTypeCreateRequest,
    ip_address: str | None = None,
) -> FacilityTypeSummary:
    cat = session.get(InfrastructureCategory, payload.category_id)
    if cat is None or not cat.is_active:
        raise AppError(
            code="CATEGORY_NOT_FOUND",
            message="Parent infrastructure category does not exist.",
            status_code=404,
        )
    dup = session.scalar(
        select(InfrastructureFacilityType).where(
            InfrastructureFacilityType.category_id == cat.id,
            InfrastructureFacilityType.code == payload.code.strip(),
        )
    )
    if dup is not None:
        raise AppError(
            code="FACILITY_TYPE_EXISTS",
            message=(
                f"Facility type code '{payload.code}' already exists "
                f"under category '{cat.code}'."
            ),
            status_code=409,
        )
    ft = InfrastructureFacilityType(
        category_id=cat.id,
        code=payload.code.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        extra_attribute_schema=payload.extra_attribute_schema,
        is_system=False,
        is_active=True,
    )
    session.add(ft)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.facility_type_created",
        resource_type="infrastructure_facility_type",
        resource_id=str(ft.id),
        details={"category_code": cat.code, "type_code": ft.code, "name": ft.name},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(ft)
    return FacilityTypeSummary(
        id=ft.id,
        category_id=ft.category_id,
        code=ft.code,
        name=ft.name,
        description=ft.description,
        extra_attribute_schema=ft.extra_attribute_schema,
        is_system=ft.is_system,
        is_active=ft.is_active,
    )


# ---------------------------------------------------------------------------
# Facility Creation, Query & Updates
# ---------------------------------------------------------------------------
def _resolve_target_org_for_write(
    session: Session, actor: User, requested_org_id: uuid.UUID | None
) -> uuid.UUID | None:
    if is_platform_global_actor(actor):
        if requested_org_id is not None and session.get(Organization, requested_org_id) is None:
            raise AppError(
                code="ORGANIZATION_NOT_FOUND",
                message="Target organization was not found.",
                status_code=404,
            )
        return requested_org_id
    if actor.organization_id is None:
        raise AppError(
            code="ORGANIZATION_REQUIRED",
            message="Your account must belong to an organization to create or import facilities.",
            status_code=403,
        )
    if requested_org_id is not None and requested_org_id != actor.organization_id:
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message="Cannot create facilities in another organization.",
            status_code=403,
        )
    return actor.organization_id


def create_facility(
    session: Session,
    *,
    actor: User,
    payload: FacilityCreateRequest,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    target_org_id = _resolve_target_org_for_write(session, actor, payload.organization_id)
    geo_entity = session.get(GeographicEntity, payload.geographic_entity_id)
    if geo_entity is None:
        raise AppError(
            code="GEO_ENTITY_NOT_FOUND",
            message="Referenced geographic entity was not found.",
            status_code=404,
        )
    ensure_geo_entity_accessible(session, actor, geo_entity)

    category = session.get(InfrastructureCategory, payload.category_id)
    if category is None or not category.is_active:
        raise AppError(
            code="CATEGORY_NOT_FOUND",
            message="Infrastructure category was not found.",
            status_code=404,
        )
    ftype = session.get(InfrastructureFacilityType, payload.facility_type_id)
    if ftype is None or not ftype.is_active or ftype.category_id != category.id:
        raise AppError(
            code="INVALID_FACILITY_TYPE",
            message="Facility type does not belong to the selected category.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    validated_attrs = validate_facility_attributes(payload.attributes, category, ftype)
    normalized_metrics = validate_and_normalize_capacity_metrics(payload.capacity_metrics, category)

    ext_id = payload.external_identifier.strip() if payload.external_identifier else None
    if ext_id:
        dup = session.scalar(
            select(Facility).where(
                Facility.organization_id == target_org_id
                if target_org_id is not None
                else Facility.organization_id.is_(None),
                Facility.is_synthetic.is_(payload.is_synthetic),
                Facility.external_identifier == ext_id,
                Facility.is_active.is_(True),
            )
        )
        if dup is not None:
            raise AppError(
                code="DUPLICATE_EXTERNAL_IDENTIFIER",
                message=(
                    f"Active facility with external_identifier '{ext_id}' "
                    "already exists in scope."
                ),
                status_code=409,
            )

    point_wkb = (
        from_shape(Point(payload.longitude, payload.latitude), srid=4326)
        if payload.latitude is not None and payload.longitude is not None
        else None
    )

    prov_input = payload.provenance
    epistemic = prov_input.epistemic_classification if prov_input else "user_submitted"
    now = datetime.now(UTC)

    facility = Facility(
        id=uuid.uuid4(),
        organization_id=target_org_id,
        geographic_entity_id=geo_entity.id,
        category_id=category.id,
        facility_type_id=ftype.id,
        facility_name=payload.facility_name.strip(),
        normalized_name=normalize_geo_name(payload.facility_name),
        description=payload.description.strip() if payload.description else None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        location_geom=point_wkb,
        address=payload.address.strip() if payload.address else None,
        ownership_type=payload.ownership_type,
        managing_authority=payload.managing_authority.strip()
        if payload.managing_authority
        else None,
        establishment_year=payload.establishment_year,
        external_identifier=ext_id,
        facility_reference_code=payload.facility_reference_code,
        operational_status=payload.operational_status,
        operational_notes=payload.operational_notes,
        operational_updated_at=now if payload.operational_status != "unknown" else None,
        physical_condition=payload.physical_condition,
        condition_notes=payload.condition_notes,
        condition_assessed_at=now if payload.physical_condition != "not_assessed" else None,
        attributes_json=validated_attrs,
        verification_status="pending_verification" if prov_input else "unverified",
        epistemic_classification=epistemic,
        is_synthetic=payload.is_synthetic,
        is_active=True,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(facility)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            code="FACILITY_CONFLICT",
            message="Facility violates uniqueness or foreign-key constraints.",
            status_code=409,
        ) from exc

    prov_id: uuid.UUID | None = None
    if prov_input is not None:
        prov = FacilityProvenanceRecord(
            id=uuid.uuid4(),
            facility_id=facility.id,
            organization_id=target_org_id,
            source_type=prov_input.source_type,
            source_name=prov_input.source_name.strip(),
            source_organization=prov_input.source_organization,
            source_url=prov_input.source_url,
            collection_date=prov_input.collection_date,
            publication_date=prov_input.publication_date,
            ingestion_method=prov_input.ingestion_method,
            external_identifier=prov_input.external_identifier or ext_id,
            supporting_document_ref=prov_input.supporting_document_ref,
            epistemic_classification=prov_input.epistemic_classification,
            verification_status="pending_verification",
            observed_payload={
                "operational_status": payload.operational_status,
                "physical_condition": payload.physical_condition,
                **(prov_input.observed_payload or {}),
            },
            created_by=actor.id,
        )
        session.add(prov)
        session.flush()
        prov_id = prov.id

    for metric in normalized_metrics:
        session.add(
            FacilityCapacityMetric(
                facility_id=facility.id,
                metric_key=metric["metric_key"],
                metric_label=metric["metric_label"],
                numeric_value=metric["numeric_value"],
                text_value=metric["text_value"],
                unit=metric["unit"],
                measurement_date=metric["measurement_date"],
                provenance_record_id=prov_id,
                created_by=actor.id,
            )
        )

    if payload.service_coverage is not None:
        cov = payload.service_coverage
        session.add(
            FacilityServiceCoverage(
                facility_id=facility.id,
                households_served=cov.households_served,
                population_served=cov.population_served,
                villages_served_count=cov.villages_served_count,
                served_geographic_entity_ids=[str(gid) for gid in cov.served_geographic_entity_ids],
                coverage_description=cov.coverage_description,
                service_area_sq_km=cov.service_area_sq_km,
                coverage_basis=cov.coverage_basis,
                source_name=cov.source_name or (prov_input.source_name if prov_input else None),
                measurement_date=cov.measurement_date,
                provenance_record_id=prov_id,
                created_by=actor.id,
            )
        )

    _sync_facility_quality(session, facility)
    record_facility_history(
        session,
        facility_id=facility.id,
        change_type="created",
        previous_values={},
        new_values={
            "facility_name": facility.facility_name,
            "operational_status": facility.operational_status,
            "physical_condition": facility.physical_condition,
            "category_code": category.code,
            "facility_type_code": ftype.code,
        },
        changed_by=actor.id,
        provenance_record_id=prov_id,
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.facility_created",
        resource_type="facility",
        resource_id=str(facility.id),
        details={
            "facility_name": facility.facility_name,
            "category": category.code,
            "facility_type": ftype.code,
            "organization_id": str(target_org_id) if target_org_id else None,
        },
        ip_address=ip_address,
    )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def list_facilities(
    session: Session,
    actor: User,
    *,
    q: str | None = None,
    category_code: str | None = None,
    facility_type_code: str | None = None,
    geographic_entity_id: uuid.UUID | None = None,
    operational_status: str | None = None,
    physical_condition: str | None = None,
    verification_status: str | None = None,
    include_synthetic: bool = True,
    sort_by: str = "updated_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> PaginatedFacilitiesResponse:
    stmt = _apply_facility_scope(
        select(Facility), session, actor, include_synthetic=include_synthetic
    )

    if q and q.strip():
        raw_q = q.strip()
        norm_q = f"%{normalize_geo_name(raw_q)}%"
        stmt = stmt.where(
            or_(
                Facility.normalized_name.ilike(norm_q),
                Facility.external_identifier.ilike(f"%{raw_q}%"),
                Facility.facility_reference_code.ilike(f"%{raw_q}%"),
            )
        )
    if category_code:
        stmt = stmt.join(Facility.category).where(InfrastructureCategory.code == category_code)
    if facility_type_code:
        stmt = stmt.join(Facility.facility_type).where(
            InfrastructureFacilityType.code == facility_type_code
        )
    if geographic_entity_id is not None:
        # Include child settlements under selected block/district/state smoothly
        subtree_subq = select(GeographicEntity.id).where(
            GeographicEntity.is_active.is_(True),
            or_(
                GeographicEntity.id == geographic_entity_id,
                GeographicEntity.hierarchy_path.ilike(f"%{str(geographic_entity_id)}%"),
            ),
        )
        stmt = stmt.where(Facility.geographic_entity_id.in_(subtree_subq))
    if operational_status:
        stmt = stmt.where(Facility.operational_status == operational_status)
    if physical_condition:
        stmt = stmt.where(Facility.physical_condition == physical_condition)
    if verification_status:
        stmt = stmt.where(Facility.verification_status == verification_status)

    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    offset = (page - 1) * page_size

    sort_col_map = {
        "updated_at": Facility.updated_at,
        "facility_name": Facility.facility_name,
        "verification_status": Facility.verification_status,
        "operational_status": Facility.operational_status,
    }
    sort_col = sort_col_map.get(sort_by, Facility.updated_at)
    order_expr = sort_col.asc() if sort_dir == "asc" else sort_col.desc()

    rows = session.scalars(
        stmt.options(*_facility_query_options())
        .order_by(order_expr, Facility.facility_name.asc())
        .offset(offset)
        .limit(page_size)
    ).all()

    items = [to_facility_summary(row) for row in rows]
    return PaginatedFacilitiesResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )


def get_facility_detail(
    session: Session, actor: User, facility_id: uuid.UUID
) -> FacilityDetailResponse:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(
            code="FACILITY_NOT_FOUND", message="Facility was not found.", status_code=404
        )
    ensure_facility_accessible(session, actor, facility, for_mutation=False)
    return to_facility_detail(facility)


def update_facility(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    payload: FacilityUpdateRequest,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    previous: dict[str, Any] = {}
    new_vals: dict[str, Any] = {}

    if (
        payload.facility_name is not None
        and payload.facility_name.strip() != facility.facility_name
    ):
        previous["facility_name"] = facility.facility_name
        facility.facility_name = payload.facility_name.strip()
        facility.normalized_name = normalize_geo_name(facility.facility_name)
        new_vals["facility_name"] = facility.facility_name

    if (
        payload.geographic_entity_id is not None
        and payload.geographic_entity_id != facility.geographic_entity_id
    ):
        geo = session.get(GeographicEntity, payload.geographic_entity_id)
        if geo is None:
            raise AppError(
                code="GEO_ENTITY_NOT_FOUND", message="Geographic entity not found.", status_code=404
            )
        ensure_geo_entity_accessible(session, actor, geo)
        previous["geographic_entity_id"] = str(facility.geographic_entity_id)
        facility.geographic_entity_id = geo.id
        new_vals["geographic_entity_id"] = str(geo.id)

    cat = facility.category
    ftype = facility.facility_type
    if payload.category_id is not None and payload.category_id != facility.category_id:
        new_cat = session.get(InfrastructureCategory, payload.category_id)
        if new_cat is None or not new_cat.is_active:
            raise AppError(
                code="CATEGORY_NOT_FOUND", message="Category not found.", status_code=404
            )
        cat = new_cat
        previous["category_id"] = str(facility.category_id)
        facility.category_id = cat.id
        new_vals["category_id"] = str(cat.id)

    if (
        payload.facility_type_id is not None
        and payload.facility_type_id != facility.facility_type_id
    ):
        new_ftype = session.get(InfrastructureFacilityType, payload.facility_type_id)
        if new_ftype is None or not new_ftype.is_active or new_ftype.category_id != cat.id:
            raise AppError(
                code="INVALID_FACILITY_TYPE",
                message="Facility type does not match category.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        ftype = new_ftype
        previous["facility_type_id"] = str(facility.facility_type_id)
        facility.facility_type_id = ftype.id
        new_vals["facility_type_id"] = str(ftype.id)
    elif ftype.category_id != cat.id:
        raise AppError(
            code="INVALID_FACILITY_TYPE",
            message="Provide a valid facility_type_id when switching categories.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    if "latitude" in payload.model_fields_set or "longitude" in payload.model_fields_set:
        if (payload.latitude is None) != (payload.longitude is None):
            raise AppError(
                code="INVALID_COORDINATES",
                message="Provide both latitude and longitude or clear both.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        previous["coordinates"] = [facility.longitude, facility.latitude]
        facility.latitude = payload.latitude
        facility.longitude = payload.longitude
        facility.location_geom = (
            from_shape(Point(payload.longitude, payload.latitude), srid=4326)
            if payload.latitude is not None and payload.longitude is not None
            else None
        )
        new_vals["coordinates"] = [facility.longitude, facility.latitude]

    if payload.ownership_type is not None and payload.ownership_type != facility.ownership_type:
        previous["ownership_type"] = facility.ownership_type
        facility.ownership_type = payload.ownership_type
        new_vals["ownership_type"] = payload.ownership_type

    if payload.managing_authority is not None:
        previous["managing_authority"] = facility.managing_authority
        facility.managing_authority = payload.managing_authority.strip() or None
        new_vals["managing_authority"] = facility.managing_authority

    if "description" in payload.model_fields_set:
        facility.description = payload.description
    if "address" in payload.model_fields_set:
        facility.address = payload.address
    if "establishment_year" in payload.model_fields_set:
        facility.establishment_year = payload.establishment_year
    if "external_identifier" in payload.model_fields_set:
        facility.external_identifier = (
            payload.external_identifier.strip() if payload.external_identifier else None
        )
    if "facility_reference_code" in payload.model_fields_set:
        facility.facility_reference_code = payload.facility_reference_code

    if payload.attributes is not None:
        validated = validate_facility_attributes(payload.attributes, cat, ftype)
        previous["attributes"] = facility.attributes_json
        facility.attributes_json = validated
        new_vals["attributes"] = validated

    facility.updated_by = actor.id
    _sync_facility_quality(session, facility)

    if new_vals:
        change_type = (
            "location"
            if "coordinates" in new_vals
            else (
                "ownership"
                if "ownership_type" in new_vals or "managing_authority" in new_vals
                else "attributes"
            )
        )
        record_facility_history(
            session,
            facility_id=facility.id,
            change_type=change_type,
            previous_values=previous,
            new_values=new_vals,
            changed_by=actor.id,
            reason=payload.reason,
        )
        record_audit_log(
            session,
            actor_user_id=actor.id,
            action="infra.facility_updated",
            resource_type="facility",
            resource_id=str(facility.id),
            details={"fields": sorted(new_vals.keys())},
            ip_address=ip_address,
        )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def update_operational_status(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    payload: OperationalStatusUpdateRequest,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    prev = {
        "operational_status": facility.operational_status,
        "operational_notes": facility.operational_notes,
    }
    facility.operational_status = payload.operational_status
    facility.operational_notes = payload.operational_notes
    facility.operational_updated_at = datetime.now(UTC)
    facility.updated_by = actor.id

    prov_id: uuid.UUID | None = None
    if payload.source_name:
        prov = FacilityProvenanceRecord(
            facility_id=facility.id,
            organization_id=facility.organization_id,
            source_type=payload.source_type,
            source_name=payload.source_name,
            ingestion_method="manual_entry",
            epistemic_classification="field_surveyed"
            if payload.source_type == "field_survey"
            else "authorized_submission",
            verification_status="pending_verification",
            observed_payload={"operational_status": payload.operational_status},
            created_by=actor.id,
        )
        session.add(prov)
        session.flush()
        prov_id = prov.id

    _sync_facility_quality(session, facility)
    record_facility_history(
        session,
        facility_id=facility.id,
        change_type="operational_status",
        previous_values=prev,
        new_values={
            "operational_status": facility.operational_status,
            "operational_notes": facility.operational_notes,
        },
        changed_by=actor.id,
        reason=payload.reason,
        provenance_record_id=prov_id,
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.operational_status_updated",
        resource_type="facility",
        resource_id=str(facility.id),
        details={"previous": prev["operational_status"], "new": facility.operational_status},
        ip_address=ip_address,
    )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def update_physical_condition(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    payload: ConditionUpdateRequest,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    prev = {
        "physical_condition": facility.physical_condition,
        "condition_notes": facility.condition_notes,
    }
    facility.physical_condition = payload.physical_condition
    facility.condition_notes = payload.condition_notes
    facility.condition_assessed_at = datetime.now(UTC)
    facility.updated_by = actor.id

    prov_id: uuid.UUID | None = None
    if payload.source_name:
        prov = FacilityProvenanceRecord(
            facility_id=facility.id,
            organization_id=facility.organization_id,
            source_type=payload.source_type,
            source_name=payload.source_name,
            ingestion_method="manual_entry",
            epistemic_classification="field_surveyed"
            if payload.source_type == "field_survey"
            else "authorized_submission",
            verification_status="pending_verification",
            observed_payload={"physical_condition": payload.physical_condition},
            created_by=actor.id,
        )
        session.add(prov)
        session.flush()
        prov_id = prov.id

    _sync_facility_quality(session, facility)
    record_facility_history(
        session,
        facility_id=facility.id,
        change_type="physical_condition",
        previous_values=prev,
        new_values={
            "physical_condition": facility.physical_condition,
            "condition_notes": facility.condition_notes,
        },
        changed_by=actor.id,
        reason=payload.reason,
        provenance_record_id=prov_id,
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.physical_condition_updated",
        resource_type="facility",
        resource_id=str(facility.id),
        details={"previous": prev["physical_condition"], "new": facility.physical_condition},
        ip_address=ip_address,
    )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def upsert_capacity_metrics(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    payload: CapacityUpdateRequest,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    normalized = validate_and_normalize_capacity_metrics(payload.metrics, facility.category)
    prev = {
        m.metric_key: m.numeric_value if m.numeric_value is not None else m.text_value
        for m in facility.capacity_metrics
    }
    existing_by_key = {m.metric_key: m for m in facility.capacity_metrics}

    new_summary: dict[str, Any] = {}
    for entry in normalized:
        key = entry["metric_key"]
        existing = existing_by_key.get(key)
        if existing is not None:
            existing.metric_label = entry["metric_label"]
            existing.numeric_value = entry["numeric_value"]
            existing.text_value = entry["text_value"]
            existing.unit = entry["unit"]
            existing.measurement_date = entry["measurement_date"]
        else:
            session.add(
                FacilityCapacityMetric(
                    facility_id=facility.id,
                    metric_key=key,
                    metric_label=entry["metric_label"],
                    numeric_value=entry["numeric_value"],
                    text_value=entry["text_value"],
                    unit=entry["unit"],
                    measurement_date=entry["measurement_date"],
                    created_by=actor.id,
                )
            )
        new_summary[key] = (
            entry["numeric_value"] if entry["numeric_value"] is not None else entry["text_value"]
        )

    facility.updated_by = actor.id
    record_facility_history(
        session,
        facility_id=facility.id,
        change_type="capacity",
        previous_values=prev,
        new_values=new_summary,
        changed_by=actor.id,
        reason=payload.reason,
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.capacity_updated",
        resource_type="facility",
        resource_id=str(facility.id),
        details={"metric_keys": sorted(new_summary.keys())},
        ip_address=ip_address,
    )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def add_service_coverage(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    payload: ServiceCoverageInput,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    cov = FacilityServiceCoverage(
        facility_id=facility.id,
        households_served=payload.households_served,
        population_served=payload.population_served,
        villages_served_count=payload.villages_served_count,
        served_geographic_entity_ids=[str(g) for g in payload.served_geographic_entity_ids],
        coverage_description=payload.coverage_description,
        service_area_sq_km=payload.service_area_sq_km,
        coverage_basis=payload.coverage_basis,
        source_name=payload.source_name,
        measurement_date=payload.measurement_date,
        created_by=actor.id,
    )
    session.add(cov)
    facility.updated_by = actor.id
    record_facility_history(
        session,
        facility_id=facility.id,
        change_type="service_coverage",
        previous_values={},
        new_values={
            "households_served": payload.households_served,
            "population_served": payload.population_served,
            "villages_served_count": payload.villages_served_count,
            "coverage_basis": payload.coverage_basis,
        },
        changed_by=actor.id,
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.service_coverage_recorded",
        resource_type="facility",
        resource_id=str(facility.id),
        details={"coverage_basis": payload.coverage_basis},
        ip_address=ip_address,
    )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def add_provenance_observation(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    payload: ProvenanceCreateRequest,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    """Attach another source observation without silently overwriting existing verified state."""
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    conflicts: list[str] = []
    if (
        payload.observed_operational_status is not None
        and facility.operational_status != "unknown"
        and payload.observed_operational_status != facility.operational_status
    ):
        conflicts.append(
            f"operational_status mismatch: existing='{facility.operational_status}' "
            f"vs observed='{payload.observed_operational_status}'"
        )
    if (
        payload.observed_physical_condition is not None
        and facility.physical_condition != "not_assessed"
        and payload.observed_physical_condition != facility.physical_condition
    ):
        conflicts.append(
            f"physical_condition mismatch: existing='{facility.physical_condition}' "
            f"vs observed='{payload.observed_physical_condition}'"
        )

    is_conflicting = len(conflicts) > 0
    observed = dict(payload.observed_payload or {})
    if payload.observed_operational_status is not None:
        observed["operational_status"] = payload.observed_operational_status
    if payload.observed_physical_condition is not None:
        observed["physical_condition"] = payload.observed_physical_condition

    prov = FacilityProvenanceRecord(
        facility_id=facility.id,
        organization_id=facility.organization_id,
        source_type=payload.source_type,
        source_name=payload.source_name.strip(),
        source_organization=payload.source_organization,
        source_url=payload.source_url,
        collection_date=payload.collection_date,
        publication_date=payload.publication_date,
        ingestion_method=payload.ingestion_method,
        external_identifier=payload.external_identifier,
        supporting_document_ref=payload.supporting_document_ref,
        epistemic_classification=payload.epistemic_classification,
        verification_status="pending_verification",
        is_conflicting=is_conflicting,
        conflict_notes="; ".join(conflicts) if conflicts else None,
        observed_payload=observed,
        created_by=actor.id,
    )
    session.add(prov)
    session.flush()
    _sync_facility_quality(session, facility)
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.provenance_added",
        resource_type="facility",
        resource_id=str(facility.id),
        details={
            "source_name": prov.source_name,
            "is_conflicting": is_conflicting,
        },
        ip_address=ip_address,
    )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def verify_facility(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    payload: VerificationActionRequest,
    ip_address: str | None = None,
) -> FacilityDetailResponse:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    now = datetime.now(UTC)
    prev = {
        "verification_status": facility.verification_status,
        "epistemic_classification": facility.epistemic_classification,
        "operational_status": facility.operational_status,
        "physical_condition": facility.physical_condition,
    }

    if payload.provenance_record_id is not None:
        prov = session.get(FacilityProvenanceRecord, payload.provenance_record_id)
        if prov is None or prov.facility_id != facility.id:
            raise AppError(
                code="PROVENANCE_NOT_FOUND",
                message="Referenced provenance record does not belong to this facility.",
                status_code=404,
            )
        prov.verification_status = payload.verification_status
        prov.last_verification_date = now if payload.verification_status == "verified" else None
        prov.reviewed_by = actor.id
        prov.reviewed_at = now
        prov.review_notes = payload.review_notes
        if payload.verification_status in {"verified", "rejected"}:
            prov.is_conflicting = False

    if payload.apply_observed_status is not None:
        facility.operational_status = payload.apply_observed_status
        facility.operational_updated_at = now
    if payload.apply_observed_condition is not None:
        facility.physical_condition = payload.apply_observed_condition
        facility.condition_assessed_at = now

    facility.verification_status = payload.verification_status
    if payload.epistemic_classification is not None:
        facility.epistemic_classification = payload.epistemic_classification
    elif (
        payload.verification_status == "verified"
        and facility.epistemic_classification == "user_submitted"
    ):
        facility.epistemic_classification = "official_verified"

    if payload.verification_status == "verified":
        facility.last_verified_at = now
        facility.last_verified_by = actor.id
        # Resolve matching pending provenance rows if none targeted explicitly
        if payload.provenance_record_id is None:
            for p in facility.provenance_records:
                if p.verification_status == "pending_verification" and not p.is_conflicting:
                    p.verification_status = "verified"
                    p.last_verification_date = now
                    p.reviewed_by = actor.id
                    p.reviewed_at = now

    facility.updated_by = actor.id
    _sync_facility_quality(session, facility)

    record_facility_history(
        session,
        facility_id=facility.id,
        change_type="verification",
        previous_values=prev,
        new_values={
            "verification_status": facility.verification_status,
            "epistemic_classification": facility.epistemic_classification,
            "operational_status": facility.operational_status,
            "physical_condition": facility.physical_condition,
        },
        changed_by=actor.id,
        reason=payload.review_notes,
        provenance_record_id=payload.provenance_record_id,
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action=f"infra.facility_{payload.verification_status}",
        resource_type="facility",
        resource_id=str(facility.id),
        details={
            "previous_status": prev["verification_status"],
            "new_status": payload.verification_status,
            "provenance_record_id": str(payload.provenance_record_id)
            if payload.provenance_record_id
            else None,
        },
        ip_address=ip_address,
    )
    session.commit()
    return get_facility_detail(session, actor, facility.id)


def deactivate_facility(
    session: Session,
    *,
    actor: User,
    facility_id: uuid.UUID,
    reason: str,
    ip_address: str | None = None,
) -> FacilitySummaryItem:
    facility = session.scalar(
        select(Facility).options(*_facility_query_options()).where(Facility.id == facility_id)
    )
    if facility is None:
        raise AppError(code="FACILITY_NOT_FOUND", message="Facility not found.", status_code=404)
    ensure_facility_accessible(session, actor, facility, for_mutation=True)

    facility.is_active = False
    facility.deactivation_reason = reason.strip()
    facility.updated_by = actor.id

    record_facility_history(
        session,
        facility_id=facility.id,
        change_type="deactivated",
        previous_values={"is_active": True},
        new_values={"is_active": False},
        changed_by=actor.id,
        reason=facility.deactivation_reason,
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.facility_deactivated",
        resource_type="facility",
        resource_id=str(facility.id),
        details={"reason": facility.deactivation_reason},
        ip_address=ip_address,
    )
    session.commit()
    return to_facility_summary(facility)


def get_facilities_geojson(
    session: Session,
    actor: User,
    *,
    category_code: str | None = None,
    geographic_entity_id: uuid.UUID | None = None,
    include_synthetic: bool = True,
    limit: int = 300,
) -> FacilityGeoJsonResponse:
    stmt = _apply_facility_scope(
        select(Facility), session, actor, include_synthetic=include_synthetic
    ).where(Facility.location_geom.is_not(None))

    if category_code:
        stmt = stmt.join(Facility.category).where(InfrastructureCategory.code == category_code)
    if geographic_entity_id is not None:
        subtree_subq = select(GeographicEntity.id).where(
            GeographicEntity.is_active.is_(True),
            or_(
                GeographicEntity.id == geographic_entity_id,
                GeographicEntity.hierarchy_path.ilike(f"%{str(geographic_entity_id)}%"),
            ),
        )
        stmt = stmt.where(Facility.geographic_entity_id.in_(subtree_subq))

    rows = session.execute(
        select(Facility, func.ST_AsGeoJSON(Facility.location_geom))
        .select_from(Facility)
        .options(*_facility_query_options())
        .where(Facility.id.in_(stmt.with_only_columns(Facility.id)))
        .order_by(Facility.updated_at.desc())
        .limit(limit)
    ).all()

    features: list[dict[str, Any]] = []
    for facility, geom_str in rows:
        if not geom_str:
            continue
        summary = to_facility_summary(facility)
        features.append(
            {
                "type": "Feature",
                "id": str(facility.id),
                "geometry": json.loads(geom_str),
                "properties": summary.model_dump(mode="json"),
            }
        )

    return FacilityGeoJsonResponse(
        features=features,
        metadata={"returned_count": len(features), "limit": limit, "crs": "EPSG:4326"},
    )


def get_inventory_summary(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> InfraInventorySummaryResponse:
    """Return purely factual facility inventory counts (no adequacy, gaps, or impact scores)."""
    stmt = _apply_facility_scope(
        select(Facility), session, actor, include_synthetic=include_synthetic
    ).options(*_facility_query_options())
    rows = session.scalars(stmt.order_by(Facility.updated_at.desc())).all()

    total = len(rows)
    official = sum(1 for r in rows if not r.is_synthetic)
    synthetic = sum(1 for r in rows if r.is_synthetic)
    pending = sum(1 for r in rows if r.verification_status == "pending_verification")
    conflicting = sum(
        1
        for r in rows
        if any(
            p.is_conflicting and p.verification_status != "rejected" for p in r.provenance_records
        )
    )

    cat_counts: dict[tuple[str, str], int] = {}
    type_counts: dict[tuple[str, str, str], int] = {}
    op_counts: dict[str, int] = {}
    cond_counts: dict[str, int] = {}
    verif_counts: dict[str, int] = {}

    for r in rows:
        ck = (r.category.code, r.category.name)
        cat_counts[ck] = cat_counts.get(ck, 0) + 1
        tk = (r.category.code, r.facility_type.code, r.facility_type.name)
        type_counts[tk] = type_counts.get(tk, 0) + 1
        op_counts[r.operational_status] = op_counts.get(r.operational_status, 0) + 1
        cond_counts[r.physical_condition] = cond_counts.get(r.physical_condition, 0) + 1
        verif_counts[r.verification_status] = verif_counts.get(r.verification_status, 0) + 1

    batch_stmt = (
        select(InfraIngestionBatch).order_by(InfraIngestionBatch.created_at.desc()).limit(5)
    )
    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            batch_stmt = batch_stmt.where(
                InfraIngestionBatch.organization_id == actor.organization_id
            )
        else:
            batch_stmt = batch_stmt.where(InfraIngestionBatch.organization_id.is_(None))
    recent_batches = session.scalars(batch_stmt).all()

    return InfraInventorySummaryResponse(
        pilot_district_status="NOT_DECIDED",
        total_facilities=total,
        official_facilities=official,
        synthetic_facilities=synthetic,
        pending_verification_count=pending,
        conflicting_source_count=conflicting,
        by_category=[
            {"category_code": code, "category_name": name, "count": cnt}
            for (code, name), cnt in sorted(cat_counts.items(), key=lambda item: -item[1])
        ],
        by_facility_type=[
            {
                "category_code": cat_c,
                "facility_type_code": t_c,
                "facility_type_name": t_n,
                "count": cnt,
            }
            for (cat_c, t_c, t_n), cnt in sorted(type_counts.items(), key=lambda item: -item[1])
        ],
        by_operational_status=op_counts,
        by_physical_condition=cond_counts,
        by_verification_status=verif_counts,
        recently_updated=[to_facility_summary(r) for r in rows[:8]],
        recent_batches=[
            InfraIngestionBatchItem(
                id=b.id,
                organization_id=b.organization_id,
                uploaded_by_user_id=b.uploaded_by_user_id,
                committed_by_user_id=b.committed_by_user_id,
                filename=b.filename,
                file_format=b.file_format,
                file_checksum_sha256=b.file_checksum_sha256,
                source_type=b.source_type,  # type: ignore[arg-type]
                source_name=b.source_name,
                source_organization=b.source_organization,
                epistemic_classification=b.epistemic_classification,  # type: ignore[arg-type]
                is_synthetic=b.is_synthetic,
                status=b.status,
                column_mapping=dict(b.column_mapping or {}),
                total_records=b.total_records,
                valid_records=b.valid_records,
                invalid_records=b.invalid_records,
                duplicate_records=b.duplicate_records,
                conflict_records=b.conflict_records,
                imported_records=b.imported_records,
                updated_records=b.updated_records,
                rejected_records=b.rejected_records,
                skipped_protected_records=b.skipped_protected_records,
                created_at=b.created_at,
                committed_at=b.committed_at,
            )
            for b in recent_batches
        ],
    )
