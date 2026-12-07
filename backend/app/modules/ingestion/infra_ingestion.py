"""Multi-format Phase 4 infrastructure validation, preview, and idempotent commit pipeline."""

import csv
import hashlib
import io
import json
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi import status
from geoalchemy2.shape import from_shape
from openpyxl import load_workbook
from shapely.geometry import Point
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AppError
from app.models.auth import User
from app.models.geo import GeographicEntity
from app.models.infrastructure import (
    Facility,
    FacilityCapacityMetric,
    FacilityProvenanceRecord,
    FacilityServiceCoverage,
    InfraIngestionBatch,
    InfraIngestionRejection,
    InfrastructureCategory,
    InfrastructureFacilityType,
)
from app.modules.auth.service import record_audit_log
from app.modules.geo.spatial import normalize_geo_name
from app.modules.infrastructure.schemas import (
    CapacityMetricInput,
    InfraIngestionBatchDetailResponse,
    InfraIngestionBatchItem,
    InfraIngestionRejectionItem,
    PaginatedInfraBatchesResponse,
)
from app.modules.infrastructure.service import (
    _sync_facility_quality,
    ensure_geo_entity_accessible,
    is_platform_global_actor,
    record_facility_history,
)
from app.modules.infrastructure.validation import (
    validate_and_normalize_capacity_metrics,
    validate_facility_attributes,
)

SUPPORTED_INFRA_FORMATS = {
    ".csv": "csv",
    ".xlsx": "xlsx",
    ".geojson": "geojson",
    ".json": "geojson",
}

VALID_OWNERSHIP = {"government", "private", "community", "ppp", "ngo", "unknown"}
VALID_OP_STATUS = {
    "operational",
    "partially_operational",
    "temporarily_non_operational",
    "permanently_closed",
    "under_construction",
    "unknown",
}
VALID_CONDITION = {"good", "fair", "poor", "critical", "not_assessed"}
VALID_SOURCE_TYPES = {
    "government_dataset",
    "government_report",
    "official_registry",
    "census_dataset",
    "field_survey",
    "authorized_submission",
    "other_documented",
}
VALID_EPISTEMIC = {
    "official_verified",
    "official_unverified_recent",
    "field_surveyed",
    "user_submitted",
    "estimated",
    "unavailable",
}

DEFAULT_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "facility_name": ("facility_name", "name", "asset_name", "school_name", "title"),
    "category_code": ("category_code", "category", "sector"),
    "facility_type_code": ("facility_type_code", "facility_type", "type_code", "sub_type", "type"),
    "geographic_entity_id": ("geographic_entity_id", "geo_id", "entity_id"),
    "geographic_lgd_code": (
        "geographic_lgd_code",
        "lgd_code",
        "village_lgd",
        "gp_lgd",
        "block_lgd",
        "lgd",
    ),
    "latitude": ("latitude", "lat", "y"),
    "longitude": ("longitude", "lng", "lon", "long", "x"),
    "address": ("address", "location_description"),
    "description": ("description", "remarks"),
    "ownership_type": ("ownership_type", "ownership"),
    "managing_authority": ("managing_authority", "authority", "department"),
    "establishment_year": ("establishment_year", "established_year", "year_established"),
    "external_identifier": (
        "external_identifier",
        "external_id",
        "udise_code",
        "hfr_id",
        "asset_code",
    ),
    "operational_status": ("operational_status", "op_status", "status"),
    "physical_condition": ("physical_condition", "condition", "condition_grade"),
    "households_served": ("households_served",),
    "population_served": ("population_served",),
    "villages_served_count": ("villages_served_count",),
}


def _detect_format(filename: str) -> str:
    lower = Path(filename).name.lower()
    for ext, fmt in SUPPORTED_INFRA_FORMATS.items():
        if lower.endswith(ext):
            return fmt
    raise AppError(
        code="UNSUPPORTED_INFRA_FORMAT",
        message="Unsupported format. Allowed: .csv, .xlsx, .geojson, .json.",
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
    )


def _cell_to_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    text = str(val).strip()
    return text if text != "" else None


def _parse_dataset_rows(
    raw_bytes: bytes, file_format: str, filename: str
) -> tuple[list[dict[str, Any]], list[str]]:
    if file_format == "csv":
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise AppError(
                code="MALFORMED_CSV",
                message=f"CSV '{filename}' has no header row.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        headers = [h.strip() for h in reader.fieldnames if h is not None]
        rows: list[dict[str, Any]] = []
        for raw_row in reader:
            cleaned = {str(k).strip(): _cell_to_str(v) for k, v in raw_row.items() if k is not None}
            if any(v is not None for v in cleaned.values()):
                rows.append(cleaned)
        return rows, headers

    if file_format == "xlsx":
        try:
            wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        except Exception as exc:
            raise AppError(
                code="MALFORMED_XLSX",
                message=f"Unable to open Excel workbook '{filename}': {exc}",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc
        ws = wb.active
        if ws is None:
            raise AppError(
                code="EMPTY_XLSX",
                message="Workbook has no active worksheet.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        iter_rows = ws.iter_rows(values_only=True)
        try:
            header_tuple = next(iter_rows)
        except StopIteration as exc:
            raise AppError(
                code="EMPTY_XLSX",
                message="Workbook worksheet contains zero rows.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc
        headers = [
            str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(header_tuple)
        ]
        rows = []
        for vals in iter_rows:
            row_dict = {
                headers[i]: _cell_to_str(vals[i] if i < len(vals) else None)
                for i in range(len(headers))
            }
            if any(v is not None for v in row_dict.values()):
                rows.append(row_dict)
        wb.close()
        return rows, headers

    # GeoJSON FeatureCollection
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise AppError(
            code="MALFORMED_GEOJSON",
            message=f"Could not parse GeoJSON '{filename}': {exc}",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        ) from exc
    if not isinstance(parsed, dict) or parsed.get("type") != "FeatureCollection":
        raise AppError(
            code="MALFORMED_GEOJSON",
            message="GeoJSON file must contain a top-level FeatureCollection object.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    features = parsed.get("features") or []
    rows = []
    header_set: list[str] = []
    seen_headers: set[str] = set()
    for feat in features:
        if not isinstance(feat, dict):
            continue
        props = dict(feat.get("properties") or {})
        geom = feat.get("geometry")
        if isinstance(geom, dict) and geom.get("type") == "Point":
            coords = geom.get("coordinates")
            if isinstance(coords, list) and len(coords) >= 2:
                props.setdefault("longitude", coords[0])
                props.setdefault("latitude", coords[1])
        cleaned: dict[str, Any] = {}
        for k, v in props.items():
            key_str = str(k).strip()
            cleaned[key_str] = _cell_to_str(v)
            if key_str not in seen_headers:
                seen_headers.add(key_str)
                header_set.append(key_str)
        rows.append(cleaned)
    return rows, header_set


def _extract_field(
    row: dict[str, Any], canonical: str, column_mapping: dict[str, str]
) -> str | None:
    # Priority 1: explicit column_mapping from user ({source_column: canonical_field})
    for src_col, target_field in column_mapping.items():
        if target_field == canonical and src_col in row and row[src_col] is not None:
            return str(row[src_col]).strip()
    # Priority 2: canonical / known aliases case-insensitively
    lowered = {k.lower(): v for k, v in row.items()}
    for alias in DEFAULT_COLUMN_ALIASES.get(canonical, (canonical,)):
        if alias in lowered and lowered[alias] is not None:
            return str(lowered[alias]).strip()
    return None


def _to_batch_item(batch: InfraIngestionBatch) -> InfraIngestionBatchItem:
    return InfraIngestionBatchItem(
        id=batch.id,
        organization_id=batch.organization_id,
        uploaded_by_user_id=batch.uploaded_by_user_id,
        committed_by_user_id=batch.committed_by_user_id,
        filename=batch.filename,
        file_format=batch.file_format,
        file_checksum_sha256=batch.file_checksum_sha256,
        source_type=batch.source_type,  # type: ignore[arg-type]
        source_name=batch.source_name,
        source_organization=batch.source_organization,
        epistemic_classification=batch.epistemic_classification,  # type: ignore[arg-type]
        is_synthetic=batch.is_synthetic,
        status=batch.status,
        column_mapping=dict(batch.column_mapping or {}),
        total_records=batch.total_records,
        valid_records=batch.valid_records,
        invalid_records=batch.invalid_records,
        duplicate_records=batch.duplicate_records,
        conflict_records=batch.conflict_records,
        imported_records=batch.imported_records,
        updated_records=batch.updated_records,
        rejected_records=batch.rejected_records,
        skipped_protected_records=batch.skipped_protected_records,
        created_at=batch.created_at,
        committed_at=batch.committed_at,
    )


def _to_rejection_item(rej: InfraIngestionRejection) -> InfraIngestionRejectionItem:
    return InfraIngestionRejectionItem(
        id=rej.id,
        row_index=rej.row_index,
        external_identifier=rej.external_identifier,
        facility_name=rej.facility_name,
        error_code=rej.error_code,
        error_reason=rej.error_reason,
        raw_row=dict(rej.raw_row_json or {}),
        created_at=rej.created_at,
    )


def upload_and_validate_infra_dataset(
    session: Session,
    *,
    settings: Settings,
    actor: User,
    filename: str,
    raw_bytes: bytes,
    source_type: str,
    source_name: str,
    source_organization: str | None = None,
    source_url: str | None = None,
    collection_date: date | None = None,
    publication_date: date | None = None,
    epistemic_classification: str = "user_submitted",
    default_category_code: str | None = None,
    default_facility_type_code: str | None = None,
    organization_id: uuid.UUID | None = None,
    column_mapping: dict[str, str] | None = None,
    is_synthetic: bool = False,
    idempotency_key: str | None = None,
    ip_address: str | None = None,
) -> InfraIngestionBatchDetailResponse:
    """Upload, parse, map, validate, preview, and stage infra rows without mutating facilities."""
    if not raw_bytes:
        raise AppError(
            code="EMPTY_FILE",
            message="Uploaded infrastructure file is empty.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    max_bytes = settings.geo_max_upload_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"File exceeds max upload limit ({settings.geo_max_upload_mb} MB).",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    if source_type not in VALID_SOURCE_TYPES:
        raise AppError(
            code="INVALID_SOURCE_TYPE",
            message=f"Invalid source_type '{source_type}'.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if epistemic_classification not in VALID_EPISTEMIC:
        raise AppError(
            code="INVALID_EPISTEMIC_CLASSIFICATION",
            message=f"Invalid epistemic_classification '{epistemic_classification}'.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    global_actor = is_platform_global_actor(actor)
    if global_actor:
        target_org_id = organization_id
    else:
        if actor.organization_id is None:
            raise AppError(
                code="ORGANIZATION_REQUIRED",
                message="Account must belong to an organization to upload datasets.",
                status_code=403,
            )
        if organization_id is not None and organization_id != actor.organization_id:
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message="Cannot upload datasets into another organization.",
                status_code=403,
            )
        target_org_id = actor.organization_id

    if idempotency_key and idempotency_key.strip():
        existing_batch = session.scalar(
            select(InfraIngestionBatch).where(
                InfraIngestionBatch.idempotency_key == idempotency_key.strip(),
                InfraIngestionBatch.organization_id == target_org_id
                if target_org_id is not None
                else InfraIngestionBatch.organization_id.is_(None),
            )
        )
        if existing_batch is not None:
            return get_infra_batch_detail(session, actor, existing_batch.id)

    file_format = _detect_format(filename)
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    rows, headers = _parse_dataset_rows(raw_bytes, file_format, filename)
    if not rows:
        raise AppError(
            code="EMPTY_DATASET",
            message="Dataset contains zero data records.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    mapping = column_mapping or {}

    # Preload active taxonomy categories and types cleanly
    all_cats = session.scalars(
        select(InfrastructureCategory).where(InfrastructureCategory.is_active.is_(True))
    ).all()
    cats_by_code = {c.code.lower(): c for c in all_cats}
    cats_by_name = {c.name.lower(): c for c in all_cats}
    all_types = session.scalars(
        select(InfrastructureFacilityType).where(InfrastructureFacilityType.is_active.is_(True))
    ).all()
    types_by_cat_and_code: dict[tuple[uuid.UUID, str], InfrastructureFacilityType] = {
        (t.category_id, t.code.lower()): t for t in all_types
    }
    types_by_cat_and_name: dict[tuple[uuid.UUID, str], InfrastructureFacilityType] = {
        (t.category_id, t.name.lower()): t for t in all_types
    }

    staged_records: list[dict[str, Any]] = []
    preview_rows: list[dict[str, Any]] = []
    rejections: list[dict[str, Any]] = []
    seen_ext_ids: set[str] = set()
    duplicate_records = 0

    for idx, row in enumerate(rows):
        facility_name = _extract_field(row, "facility_name", mapping)
        ext_id = _extract_field(row, "external_identifier", mapping)

        def _reject(
            code: str,
            reason: str,
            *,
            row_idx: int = idx,
            row_ext_id: str | None = ext_id,
            row_fac_name: str | None = facility_name,
            raw: dict[str, Any] = row,
        ) -> None:
            rejections.append(
                {
                    "row_index": row_idx,
                    "external_identifier": row_ext_id,
                    "facility_name": row_fac_name,
                    "error_code": code,
                    "error_reason": reason,
                    "raw_row": raw,
                }
            )
            if len(preview_rows) < 50:
                preview_rows.append(
                    {
                        "row_index": row_idx,
                        "status": "rejected",
                        "facility_name": row_fac_name or "—",
                        "external_identifier": row_ext_id,
                        "error_code": code,
                        "reason": reason,
                    }
                )

        if not facility_name:
            _reject("MISSING_FACILITY_NAME", "Row is missing facility_name.")
            continue

        if ext_id:
            if ext_id in seen_ext_ids:
                duplicate_records += 1
                _reject(
                    "DUPLICATE_EXTERNAL_IDENTIFIER",
                    f"Duplicate external_identifier '{ext_id}' inside file.",
                )
                continue
            seen_ext_ids.add(ext_id)

        raw_cat = _extract_field(row, "category_code", mapping) or default_category_code
        if not raw_cat:
            _reject(
                "MISSING_CATEGORY",
                "Row lacks category_code and no default_category_code was specified.",
            )
            continue
        cat = cats_by_code.get(raw_cat.lower()) or cats_by_name.get(raw_cat.lower())
        if cat is None:
            _reject("UNKNOWN_CATEGORY", f"Unknown infrastructure category '{raw_cat}'.")
            continue

        raw_type = _extract_field(row, "facility_type_code", mapping) or default_facility_type_code
        if not raw_type:
            _reject(
                "MISSING_FACILITY_TYPE",
                "Row lacks facility_type_code and no default was specified.",
            )
            continue
        ftype = types_by_cat_and_code.get((cat.id, raw_type.lower())) or types_by_cat_and_name.get(
            (cat.id, raw_type.lower())
        )
        if ftype is None:
            _reject(
                "INVALID_FACILITY_TYPE",
                f"Facility type '{raw_type}' does not exist under category '{cat.code}'.",
            )
            continue

        # Geographic lookup + access check
        geo_entity: GeographicEntity | None = None
        raw_geo_uuid = _extract_field(row, "geographic_entity_id", mapping)
        raw_geo_lgd = _extract_field(row, "geographic_lgd_code", mapping)
        if raw_geo_uuid:
            try:
                geo_entity = session.get(GeographicEntity, uuid.UUID(raw_geo_uuid))
            except ValueError:
                _reject("INVALID_GEO_ID", f"Invalid geographic_entity_id UUID '{raw_geo_uuid}'.")
                continue
        elif raw_geo_lgd:
            geo_scope_filter = (
                or_(
                    GeographicEntity.organization_id == target_org_id,
                    GeographicEntity.organization_id.is_(None),
                )
                if target_org_id is not None
                else GeographicEntity.organization_id.is_(None)
            )
            geo_entity = session.scalar(
                select(GeographicEntity).where(
                    GeographicEntity.lgd_code == raw_geo_lgd,
                    GeographicEntity.is_active.is_(True),
                    GeographicEntity.is_synthetic.is_(is_synthetic),
                    geo_scope_filter,
                )
            )
        if geo_entity is None:
            _reject(
                "MISSING_GEO_REFERENCE",
                (
                    "Could not resolve an accessible geographic entity via "
                    "geographic_entity_id or geographic_lgd_code."
                ),
            )
            continue
        try:
            ensure_geo_entity_accessible(session, actor, geo_entity)
        except AppError as exc:
            _reject(exc.code, exc.message)
            continue

        # Coordinate validation
        raw_lat = _extract_field(row, "latitude", mapping)
        raw_lng = _extract_field(row, "longitude", mapping)
        lat: float | None = None
        lng: float | None = None
        if (raw_lat is not None) != (raw_lng is not None):
            _reject(
                "INCOMPLETE_COORDINATES", "Both latitude and longitude must be provided together."
            )
            continue
        if raw_lat is not None and raw_lng is not None:
            try:
                lat = float(raw_lat)
                lng = float(raw_lng)
            except ValueError:
                _reject("INVALID_COORDINATES", f"Non-numeric coordinates ({raw_lat}, {raw_lng}).")
                continue
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
                _reject(
                    "COORDINATES_OUT_OF_RANGE", f"Coordinates ({lat}, {lng}) exceed WGS84 bounds."
                )
                continue

        op_status = (_extract_field(row, "operational_status", mapping) or "unknown").lower()
        if op_status not in VALID_OP_STATUS:
            _reject("INVALID_OPERATIONAL_STATUS", f"Unsupported operational_status '{op_status}'.")
            continue

        phys_cond = (_extract_field(row, "physical_condition", mapping) or "not_assessed").lower()
        if phys_cond not in VALID_CONDITION:
            _reject("INVALID_PHYSICAL_CONDITION", f"Unsupported physical_condition '{phys_cond}'.")
            continue

        ownership = (_extract_field(row, "ownership_type", mapping) or "unknown").lower()
        if ownership not in VALID_OWNERSHIP:
            _reject("INVALID_OWNERSHIP_TYPE", f"Unsupported ownership_type '{ownership}'.")
            continue

        est_year: int | None = None
        raw_year = _extract_field(row, "establishment_year", mapping)
        if raw_year is not None:
            try:
                est_year = int(raw_year)
                if not (1800 <= est_year <= 2100):
                    raise ValueError("year bounds")
            except ValueError:
                _reject("INVALID_ESTABLISHMENT_YEAR", f"Invalid establishment_year '{raw_year}'.")
                continue

        # Capacity metrics directly from row columns matching category schema keys or mapped aliases
        metric_inputs: list[CapacityMetricInput] = []
        schema_defs = cat.capacity_metrics_schema or []
        bad_metric_err: str | None = None
        for mdef in schema_defs:
            mkey = str(mdef["key"])
            val_str = _extract_field(row, mkey, mapping)
            if val_str is None:
                continue
            vtype = mdef.get("value_type", "number")
            if vtype in {"integer", "number"}:
                try:
                    num = float(val_str)
                except ValueError:
                    bad_metric_err = f"Non-numeric capacity metric '{mkey}': '{val_str}'."
                    break
                metric_inputs.append(CapacityMetricInput(metric_key=mkey, numeric_value=num))
            else:
                metric_inputs.append(CapacityMetricInput(metric_key=mkey, text_value=val_str))
        if bad_metric_err:
            _reject("INVALID_CAPACITY_VALUE", bad_metric_err)
            continue

        try:
            normalized_metrics = validate_and_normalize_capacity_metrics(metric_inputs, cat)
            validated_attrs = validate_facility_attributes({}, cat, ftype)
        except AppError as exc:
            _reject(exc.code, exc.message)
            continue

        staged_entry = {
            "row_index": idx,
            "facility_name": facility_name,
            "category_id": str(cat.id),
            "category_code": cat.code,
            "facility_type_id": str(ftype.id),
            "facility_type_code": ftype.code,
            "geographic_entity_id": str(geo_entity.id),
            "geographic_entity_name": geo_entity.official_name,
            "latitude": lat,
            "longitude": lng,
            "address": _extract_field(row, "address", mapping),
            "description": _extract_field(row, "description", mapping),
            "ownership_type": ownership,
            "managing_authority": _extract_field(row, "managing_authority", mapping),
            "establishment_year": est_year,
            "external_identifier": ext_id,
            "operational_status": op_status,
            "physical_condition": phys_cond,
            "attributes": validated_attrs,
            "metrics": [
                {
                    **m,
                    "measurement_date": (
                        m["measurement_date"].isoformat() if m.get("measurement_date") else None
                    ),
                }
                for m in normalized_metrics
            ],
            "raw_row": row,
        }
        staged_records.append(staged_entry)
        if len(preview_rows) < 50:
            preview_rows.append(
                {
                    "row_index": idx,
                    "status": "valid",
                    "facility_name": facility_name,
                    "category_code": cat.code,
                    "facility_type_code": ftype.code,
                    "geographic_entity": geo_entity.official_name,
                    "external_identifier": ext_id,
                    "operational_status": op_status,
                    "physical_condition": phys_cond,
                }
            )

    batch = InfraIngestionBatch(
        id=uuid.uuid4(),
        organization_id=target_org_id,
        uploaded_by_user_id=actor.id,
        filename=Path(filename).name[:255],
        file_format=file_format,
        file_checksum_sha256=checksum,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
        source_type=source_type,
        source_name=source_name.strip(),
        source_organization=source_organization,
        source_url=source_url,
        collection_date=collection_date,
        publication_date=publication_date,
        epistemic_classification=epistemic_classification,
        is_synthetic=is_synthetic,
        status="validated" if not rejections else "validated_with_errors",
        column_mapping=mapping,
        total_records=len(rows),
        valid_records=len(staged_records),
        invalid_records=len(rejections),
        duplicate_records=duplicate_records,
        rejected_records=len(rejections),
        preview_rows_json=preview_rows,
        staged_records_json=staged_records,
        summary_json={"detected_columns": headers},
    )
    session.add(batch)
    session.flush()

    for rej in rejections:
        session.add(
            InfraIngestionRejection(
                batch_id=batch.id,
                row_index=rej["row_index"],
                external_identifier=rej["external_identifier"],
                facility_name=rej["facility_name"],
                error_code=rej["error_code"],
                error_reason=rej["error_reason"],
                raw_row_json=rej["raw_row"],
            )
        )

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.ingestion_validated",
        resource_type="infra_ingestion_batch",
        resource_id=str(batch.id),
        details={
            "filename": batch.filename,
            "format": file_format,
            "total": len(rows),
            "valid": len(staged_records),
            "rejected": len(rejections),
        },
        ip_address=ip_address,
    )
    session.commit()
    return get_infra_batch_detail(session, actor, batch.id)


def commit_infra_ingestion_batch(
    session: Session,
    *,
    actor: User,
    batch_id: uuid.UUID,
    ip_address: str | None = None,
) -> InfraIngestionBatchDetailResponse:
    """Commit validated infrastructure batch idempotently without overwriting verified conflicts."""
    batch = session.get(InfraIngestionBatch, batch_id)
    if batch is None:
        raise AppError(
            code="BATCH_NOT_FOUND", message="Ingestion batch not found.", status_code=404
        )

    if not is_platform_global_actor(actor):
        if batch.organization_id != actor.organization_id:
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message="Cannot commit ingestion batches belonging to another organization.",
                status_code=403,
            )

    # Idempotent retry guard
    if batch.status == "committed":
        return get_infra_batch_detail(session, actor, batch.id)

    if not batch.staged_records_json:
        raise AppError(
            code="NO_VALID_RECORDS_TO_COMMIT",
            message="Batch contains zero valid records to commit.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    imported = 0
    conflicts = 0
    skipped_protected = 0
    method_map = {"csv": "bulk_csv", "xlsx": "bulk_xlsx", "geojson": "bulk_geojson"}
    ingestion_method = method_map.get(batch.file_format, "bulk_csv")

    for rec in batch.staged_records_json:
        ext_id = rec.get("external_identifier")
        target_org = batch.organization_id
        existing: Facility | None = None
        if ext_id:
            existing = session.scalar(
                select(Facility).where(
                    Facility.organization_id == target_org
                    if target_org is not None
                    else Facility.organization_id.is_(None),
                    Facility.is_synthetic.is_(batch.is_synthetic),
                    Facility.external_identifier == ext_id,
                    Facility.is_active.is_(True),
                )
            )

        if existing is not None:
            # Never silently overwrite or merge conflicting facilities; preserve source conflict
            diff_parts: list[str] = []
            if (
                rec["operational_status"] != "unknown"
                and rec["operational_status"] != existing.operational_status
            ):
                diff_parts.append(
                    f"operational_status: existing='{existing.operational_status}' "
                    f"vs incoming='{rec['operational_status']}'"
                )
            if (
                rec["physical_condition"] != "not_assessed"
                and rec["physical_condition"] != existing.physical_condition
            ):
                diff_parts.append(
                    f"physical_condition: existing='{existing.physical_condition}' "
                    f"vs incoming='{rec['physical_condition']}'"
                )
            is_conflicting = len(diff_parts) > 0 or existing.verification_status == "verified"
            conflict_note = (
                "; ".join(diff_parts)
                if diff_parts
                else (
                    "Duplicate external_identifier against existing facility; "
                    "preserved as separate source observation."
                )
            )
            session.add(
                FacilityProvenanceRecord(
                    facility_id=existing.id,
                    organization_id=target_org,
                    source_type=batch.source_type,
                    source_name=batch.source_name,
                    source_organization=batch.source_organization,
                    source_url=batch.source_url,
                    collection_date=batch.collection_date,
                    publication_date=batch.publication_date,
                    ingestion_method=ingestion_method,
                    external_identifier=ext_id,
                    source_checksum=batch.file_checksum_sha256,
                    import_batch_id=batch.id,
                    epistemic_classification=batch.epistemic_classification,
                    verification_status="pending_verification",
                    is_conflicting=is_conflicting,
                    conflict_notes=conflict_note,
                    observed_payload={
                        "facility_name": rec["facility_name"],
                        "operational_status": rec["operational_status"],
                        "physical_condition": rec["physical_condition"],
                        "metrics": rec.get("metrics", []),
                    },
                    created_by=actor.id,
                )
            )
            session.flush()
            _sync_facility_quality(session, existing)
            conflicts += 1
            skipped_protected += 1
            continue

        lat = rec.get("latitude")
        lng = rec.get("longitude")
        point_wkb = (
            from_shape(Point(lng, lat), srid=4326) if lat is not None and lng is not None else None
        )
        now = datetime.now(UTC)

        facility = Facility(
            id=uuid.uuid4(),
            organization_id=target_org,
            geographic_entity_id=uuid.UUID(rec["geographic_entity_id"]),
            category_id=uuid.UUID(rec["category_id"]),
            facility_type_id=uuid.UUID(rec["facility_type_id"]),
            facility_name=rec["facility_name"],
            normalized_name=normalize_geo_name(rec["facility_name"]),
            description=rec.get("description"),
            latitude=lat,
            longitude=lng,
            location_geom=point_wkb,
            address=rec.get("address"),
            ownership_type=rec.get("ownership_type", "unknown"),
            managing_authority=rec.get("managing_authority"),
            establishment_year=rec.get("establishment_year"),
            external_identifier=ext_id,
            operational_status=rec.get("operational_status", "unknown"),
            operational_updated_at=now
            if rec.get("operational_status", "unknown") != "unknown"
            else None,
            physical_condition=rec.get("physical_condition", "not_assessed"),
            condition_assessed_at=now
            if rec.get("physical_condition", "not_assessed") != "not_assessed"
            else None,
            attributes_json=rec.get("attributes", {}),
            verification_status="pending_verification",
            epistemic_classification=batch.epistemic_classification,
            is_synthetic=batch.is_synthetic,
            is_active=True,
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(facility)
        session.flush()

        prov = FacilityProvenanceRecord(
            id=uuid.uuid4(),
            facility_id=facility.id,
            organization_id=target_org,
            source_type=batch.source_type,
            source_name=batch.source_name,
            source_organization=batch.source_organization,
            source_url=batch.source_url,
            collection_date=batch.collection_date,
            publication_date=batch.publication_date,
            ingestion_method=ingestion_method,
            external_identifier=ext_id,
            source_checksum=batch.file_checksum_sha256,
            import_batch_id=batch.id,
            epistemic_classification=batch.epistemic_classification,
            verification_status="pending_verification",
            is_conflicting=False,
            observed_payload={
                "operational_status": facility.operational_status,
                "physical_condition": facility.physical_condition,
            },
            created_by=actor.id,
        )
        session.add(prov)
        session.flush()

        for m in rec.get("metrics", []):
            session.add(
                FacilityCapacityMetric(
                    facility_id=facility.id,
                    metric_key=m["metric_key"],
                    metric_label=m["metric_label"],
                    numeric_value=m.get("numeric_value"),
                    text_value=m.get("text_value"),
                    unit=m.get("unit"),
                    provenance_record_id=prov.id,
                    created_by=actor.id,
                )
            )

        raw = rec.get("raw_row") or {}
        if raw.get("households_served") or raw.get("population_served"):
            try:
                hh = int(raw["households_served"]) if raw.get("households_served") else None
                pop = int(raw["population_served"]) if raw.get("population_served") else None
                if hh is not None or pop is not None:
                    session.add(
                        FacilityServiceCoverage(
                            facility_id=facility.id,
                            households_served=hh,
                            population_served=pop,
                            coverage_basis="reported",
                            source_name=batch.source_name,
                            provenance_record_id=prov.id,
                            created_by=actor.id,
                        )
                    )
            except ValueError:
                pass

        _sync_facility_quality(session, facility)
        record_facility_history(
            session,
            facility_id=facility.id,
            change_type="created",
            previous_values={},
            new_values={
                "facility_name": facility.facility_name,
                "category_code": rec["category_code"],
                "operational_status": facility.operational_status,
                "physical_condition": facility.physical_condition,
            },
            changed_by=actor.id,
            reason=f"Imported from batch {batch.filename}",
            provenance_record_id=prov.id,
        )
        imported += 1

    batch.status = "committed"
    batch.committed_by_user_id = actor.id
    batch.committed_at = datetime.now(UTC)
    batch.imported_records = imported
    batch.conflict_records = conflicts
    batch.skipped_protected_records = skipped_protected

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="infra.ingestion_committed",
        resource_type="infra_ingestion_batch",
        resource_id=str(batch.id),
        details={
            "filename": batch.filename,
            "imported_records": imported,
            "conflict_records": conflicts,
            "skipped_protected_records": skipped_protected,
        },
        ip_address=ip_address,
    )
    session.commit()
    return get_infra_batch_detail(session, actor, batch.id)


def list_infra_batches(
    session: Session, actor: User, *, page: int = 1, page_size: int = 20
) -> PaginatedInfraBatchesResponse:
    stmt = select(InfraIngestionBatch)
    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            stmt = stmt.where(InfraIngestionBatch.organization_id == actor.organization_id)
        else:
            stmt = stmt.where(InfraIngestionBatch.organization_id.is_(None))
    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    offset = (page - 1) * page_size
    rows = session.scalars(
        stmt.order_by(InfraIngestionBatch.created_at.desc()).offset(offset).limit(page_size)
    ).all()
    items = [_to_batch_item(b) for b in rows]
    return PaginatedInfraBatchesResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )


def get_infra_batch_detail(
    session: Session, actor: User, batch_id: uuid.UUID
) -> InfraIngestionBatchDetailResponse:
    batch = session.get(InfraIngestionBatch, batch_id)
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
    rejections = session.scalars(
        select(InfraIngestionRejection)
        .where(InfraIngestionRejection.batch_id == batch.id)
        .order_by(InfraIngestionRejection.row_index.asc())
        .limit(200)
    ).all()
    return InfraIngestionBatchDetailResponse(
        batch=_to_batch_item(batch),
        preview_rows=list(batch.preview_rows_json or []),
        rejections=[_to_rejection_item(r) for r in rejections],
        detected_columns=list((batch.summary_json or {}).get("detected_columns", [])),
    )
