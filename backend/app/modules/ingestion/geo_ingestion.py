"""Reusable Phase 3 geographic ingestion pipeline (GeoJSON, Shapefile zip, GeoPackage)."""

import hashlib
import json
import math
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from fastapi import status
from geoalchemy2.shape import from_shape
from shapely.geometry.base import BaseGeometry
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AppError
from app.models.auth import Organization, User
from app.models.geo import (
    DataSource,
    GeographicAlias,
    GeographicEntity,
    GeoIngestionBatch,
    GeoIngestionRejection,
)
from app.modules.auth.service import record_audit_log
from app.modules.geo.schemas import GeoIngestionBatchDetailResponse, GeoIngestionRejectionItem
from app.modules.geo.service import is_platform_global_actor, to_batch_item
from app.modules.geo.spatial import (
    ADMIN_LEVEL_RANK,
    DEFAULT_CONFIDENCE_BY_TIER,
    DEFAULT_VERIFICATION_BY_TIER,
    EPISTEMIC_RANK,
    ProcessedGeometryResult,
    normalize_geo_name,
    process_geometry,
    validate_lgd_code,
)

SUPPORTED_EXTENSIONS = {
    ".geojson": "geojson",
    ".json": "geojson",
    ".zip": "shapefile",
    ".gpkg": "geopackage",
}

NAME_CANDIDATES = (
    "official_name",
    "official_n",
    "name",
    "village_name",
    "village_na",
    "vil_name",
    "gp_name",
    "block_name",
    "subdistrict_name",
    "district_name",
    "district_n",
    "state_name",
    "dtname",
    "stname",
    "sdtname",
)
LEVEL_CANDIDATES = ("admin_level", "admin_leve", "level", "entity_level", "admin_type")
LABEL_CANDIDATES = ("local_level_label", "local_leve", "level_label", "sub_type")
LGD_CANDIDATES = (
    "lgd_code",
    "lgd",
    "lgdcode",
    "village_lgd",
    "village_lg",
    "gp_lgd",
    "block_lgd",
    "district_lgd",
    "district_l",
    "state_lgd",
)
CENSUS_CANDIDATES = ("census_code", "census_cod", "census_2011_code", "cen_code", "vcode", "shrid")
EXT_CODE_CANDIDATES = ("external_source_code", "external_s", "source_id", "ext_code")
PARENT_LGD_CANDIDATES = ("parent_lgd_code", "parent_lgd", "parent_cod", "parent_code")
ALIAS_CANDIDATES = ("aliases", "alt_names", "alias")
AREA_CANDIDATES = ("area_sq_km", "area_km2", "reported_area_sq_km")
REF_CANDIDATES = ("source_record_ref", "source_rec", "record_ref")
DATE_CANDIDATES = ("effective_date", "effective_", "vintage_date")

_IGNORED_PROP_KEYS = {
    "geometry",
    *NAME_CANDIDATES,
    *LEVEL_CANDIDATES,
    *LABEL_CANDIDATES,
    *LGD_CANDIDATES,
    *CENSUS_CANDIDATES,
    *EXT_CODE_CANDIDATES,
    *PARENT_LGD_CANDIDATES,
    *ALIAS_CANDIDATES,
}


def _clean_scalar(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    if pd.isna(val) if not isinstance(val, (list, dict, tuple, BaseGeometry)) else False:
        return None
    return val


def _pick_column_value(props: dict[str, Any], candidates: tuple[str, ...]) -> Any:
    lowered = {str(k).lower(): v for k, v in props.items()}
    for key in candidates:
        if key in lowered:
            val = _clean_scalar(lowered[key])
            if val is not None and str(val).strip() != "":
                return val
    return None


def _parse_aliases(raw_aliases: Any, official_name: str) -> list[str]:
    if raw_aliases is None:
        return []
    if isinstance(raw_aliases, (list, tuple)):
        candidates = [str(item).strip() for item in raw_aliases]
    else:
        text = str(raw_aliases).strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                candidates = (
                    [str(item).strip() for item in parsed] if isinstance(parsed, list) else []
                )
            except json.JSONDecodeError:
                candidates = [part.strip() for part in text.replace(";", ",").split(",")]
        else:
            candidates = [part.strip() for part in text.replace(";", ",").split(",")]

    norm_official = normalize_geo_name(official_name)
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in candidates:
        norm = normalize_geo_name(item)
        if item and norm and norm != norm_official and norm not in seen:
            seen.add(norm)
            cleaned.append(item[:200])
    return cleaned


def _parse_date(val: Any) -> date | None:
    if val is None:
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    text = str(val).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _sanitize_props_for_json(props: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in props.items():
        if k == "geometry":
            continue
        cleaned = _clean_scalar(v)
        if cleaned is None:
            continue
        if isinstance(cleaned, (datetime, date)):
            out[str(k)] = cleaned.isoformat()
        elif isinstance(cleaned, (str, int, float, bool, list, dict)):
            out[str(k)] = cleaned
        else:
            out[str(k)] = str(cleaned)
    return out


def _detect_format(filename: str) -> str:
    lower = Path(filename).name.lower()
    for ext, fmt in SUPPORTED_EXTENSIONS.items():
        if lower.endswith(ext):
            return fmt
    raise AppError(
        code="UNSUPPORTED_GEO_FORMAT",
        message=(
            "Unsupported geographic file format. Allowed: .geojson, .json, .zip (Shapefile), .gpkg."
        ),
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
    )


def _load_geodataframe(
    *,
    raw_bytes: bytes,
    filename: str,
    file_format: str,
    max_bytes: int,
    source_crs_override: str | None,
) -> tuple[gpd.GeoDataFrame, str]:
    """Load vector features from GeoJSON, zipped Shapefile, or GeoPackage safely."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        target_file: Path

        if file_format == "shapefile":
            zip_path = tmp_path / "upload.zip"
            zip_path.write_bytes(raw_bytes)
            if not zipfile.is_zipfile(zip_path):
                raise AppError(
                    code="INVALID_SHAPEFILE_ARCHIVE",
                    message="Uploaded .zip is not a valid ZIP archive.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            with zipfile.ZipFile(zip_path, "r") as zf:
                total_uncompressed = 0
                for member in zf.infolist():
                    member_path = Path(member.filename)
                    if member_path.is_absolute() or ".." in member_path.parts:
                        raise AppError(
                            code="UNSAFE_ARCHIVE_PATH",
                            message=f"Unsafe path entry inside ZIP archive: {member.filename}",
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        )
                    total_uncompressed += member.file_size
                    if total_uncompressed > max_bytes * 5:
                        raise AppError(
                            code="ARCHIVE_TOO_LARGE",
                            message="Uncompressed Shapefile archive exceeds safety limit.",
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        )
                zf.extractall(tmp_path)

            all_files = [p for p in tmp_path.rglob("*") if p.is_file() and p.name != "upload.zip"]
            shp_files = [p for p in all_files if p.suffix.lower() == ".shp"]
            if not shp_files:
                raise AppError(
                    code="INVALID_SHAPEFILE_ARCHIVE",
                    message="Shapefile archive is missing required .shp geometry file.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            shp_path = shp_files[0]
            stem = shp_path.with_suffix("")
            missing_companions = [
                ext
                for ext in (".shx", ".dbf")
                if not Path(f"{stem}{ext}").exists()
                and not any(
                    p.parent == shp_path.parent
                    and p.stem == shp_path.stem
                    and p.suffix.lower() == ext
                    for p in all_files
                )
            ]
            if missing_companions:
                raise AppError(
                    code="INVALID_SHAPEFILE_ARCHIVE",
                    message=(
                        "Shapefile archive is missing required companion file(s): "
                        f"{', '.join(missing_companions)}"
                    ),
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            has_prj = any(
                p.parent == shp_path.parent
                and p.stem == shp_path.stem
                and p.suffix.lower() == ".prj"
                for p in all_files
            )
            if not has_prj and not (source_crs_override and source_crs_override.strip()):
                raise AppError(
                    code="MISSING_CRS",
                    message=(
                        "Shapefile archive lacks a .prj projection file and no source_crs "
                        "override was specified."
                    ),
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            target_file = shp_path
        else:
            ext = ".geojson" if file_format == "geojson" else ".gpkg"
            target_file = tmp_path / f"upload{ext}"
            target_file.write_bytes(raw_bytes)

        try:
            gdf = gpd.read_file(target_file)
        except Exception as exc:
            raise AppError(
                code="MALFORMED_GEO_FILE",
                message=f"Could not parse geographic dataset '{filename}': {exc}",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

    if source_crs_override and source_crs_override.strip():
        override_crs = source_crs_override.strip()
        try:
            if gdf.crs is None:
                gdf = gdf.set_crs(override_crs, allow_override=True)
            detected_crs = override_crs
        except Exception as exc:
            raise AppError(
                code="INVALID_CRS",
                message=f"Invalid source_crs '{override_crs}': {exc}",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc
    else:
        if gdf.crs is None:
            raise AppError(
                code="MISSING_CRS",
                message="Dataset has no detectable Coordinate Reference System (CRS).",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        detected_crs = str(gdf.crs.to_string() or gdf.crs)

    try:
        if str(gdf.crs).upper() != "EPSG:4326":
            gdf = gdf.to_crs("EPSG:4326")
    except Exception as exc:
        raise AppError(
            code="CRS_REPROJECTION_FAILED",
            message=f"Failed to reproject dataset from '{detected_crs}' to EPSG:4326: {exc}",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        ) from exc

    return gdf, detected_crs


@dataclass
class _CandidateRecord:
    row_index: int
    official_name: str
    normalized_name: str
    admin_level: str
    local_level_label: str | None
    lgd_code: str | None
    lgd_status: str
    census_code: str | None
    external_source_code: str | None
    parent_lgd_code: str | None
    parent_uuid: uuid.UUID | None
    aliases: list[str]
    supplied_area_sq_km: float | None
    source_record_ref: str | None
    effective_date: date | None
    geometry_result: ProcessedGeometryResult
    properties_json: dict[str, Any]
    raw_properties: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


@dataclass
class _PendingRejection:
    row_index: int
    source_identifier: str | None
    official_name: str | None
    admin_level: str | None
    rejection_code: str
    rejection_reason: str
    raw_properties: dict[str, Any]


def ingest_geographic_dataset(
    session: Session,
    *,
    settings: Settings,
    actor: User,
    filename: str,
    raw_bytes: bytes,
    data_source_code: str,
    mode: str = "validate_only",
    default_admin_level: str | None = None,
    default_parent_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
    epistemic_tier: str | None = None,
    is_synthetic: bool = False,
    allow_geometry_repair: bool = True,
    source_crs_override: str | None = None,
    source_publication_date: date | None = None,
    ip_address: str | None = None,
) -> GeoIngestionBatchDetailResponse:
    """Validate and optionally commit an administrative geography dataset with full provenance."""
    if mode not in {"validate_only", "commit"}:
        raise AppError(
            code="INVALID_INGESTION_MODE",
            message="mode must be either 'validate_only' or 'commit'.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    max_bytes = settings.geo_max_upload_mb * 1024 * 1024
    if not raw_bytes:
        raise AppError(
            code="EMPTY_FILE",
            message="Uploaded geographic file is empty.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    if len(raw_bytes) > max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"File exceeds maximum allowed size of {settings.geo_max_upload_mb} MB.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    # Organization scope check
    global_actor = is_platform_global_actor(actor)
    target_org_id: uuid.UUID | None
    if global_actor:
        target_org_id = organization_id
        if target_org_id is not None and session.get(Organization, target_org_id) is None:
            raise AppError(
                code="ORGANIZATION_NOT_FOUND",
                message="Target organization was not found.",
                status_code=404,
            )
    else:
        if actor.organization_id is None:
            raise AppError(
                code="ORGANIZATION_REQUIRED",
                message=(
                    "Your account must belong to an organization before importing geographic "
                    "datasets."
                ),
                status_code=403,
            )
        if organization_id is not None and organization_id != actor.organization_id:
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message="You cannot import geographic datasets into another organization.",
                status_code=403,
            )
        target_org_id = actor.organization_id

    data_source = session.scalar(
        select(DataSource).where(DataSource.code == data_source_code.strip())
    )
    if data_source is None:
        raise AppError(
            code="UNKNOWN_DATA_SOURCE",
            message=(
                f"Unknown data_source_code '{data_source_code}'. "
                "Register or choose a seeded data source."
            ),
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    if default_admin_level and default_admin_level not in ADMIN_LEVEL_RANK:
        raise AppError(
            code="INVALID_ADMIN_LEVEL",
            message=f"Unsupported default_admin_level '{default_admin_level}'.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    effective_synthetic = is_synthetic or data_source.code == "synthetic_test_fixture"
    if effective_synthetic:
        effective_tier = "synthetic_fixture"
    else:
        effective_tier = (epistemic_tier or data_source.default_epistemic_tier).strip()
        if effective_tier not in EPISTEMIC_RANK:
            raise AppError(
                code="INVALID_EPISTEMIC_TIER",
                message=f"Unsupported epistemic_tier '{effective_tier}'.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if effective_tier == "verified" and not data_source.is_official:
            effective_tier = "user_submitted"

    file_format = _detect_format(filename)
    checksum = hashlib.sha256(raw_bytes).hexdigest()

    gdf, detected_crs = _load_geodataframe(
        raw_bytes=raw_bytes,
        filename=filename,
        file_format=file_format,
        max_bytes=max_bytes,
        source_crs_override=source_crs_override,
    )

    total_records = len(gdf)
    if total_records == 0:
        raise AppError(
            code="EMPTY_DATASET",
            message="Geographic dataset contains zero feature records.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    candidates: list[_CandidateRecord] = []
    rejections: list[_PendingRejection] = []
    warnings: list[str] = []

    duplicate_records = 0
    missing_identifiers = 0
    missing_parents = 0
    invalid_geometries = 0
    repaired_geometries = 0
    seen_batch_lgd: set[tuple[str, str]] = set()
    seen_batch_ext: set[tuple[str, str]] = set()

    for idx, row in enumerate(gdf.itertuples(index=False), start=0):
        row_dict = row._asdict() if hasattr(row, "_asdict") else dict(gdf.iloc[idx])
        raw_props = _sanitize_props_for_json(row_dict)

        raw_name = _pick_column_value(row_dict, NAME_CANDIDATES)
        official_name = str(raw_name).strip() if raw_name is not None else ""

        raw_level = _pick_column_value(row_dict, LEVEL_CANDIDATES) or default_admin_level
        admin_level = str(raw_level).strip().lower() if raw_level is not None else ""

        raw_lgd = _pick_column_value(row_dict, LGD_CANDIDATES)
        lgd_code, lgd_status, lgd_err = validate_lgd_code(raw_lgd)

        if not official_name:
            rejections.append(
                _PendingRejection(
                    row_index=idx,
                    source_identifier=lgd_code,
                    official_name=None,
                    admin_level=admin_level or None,
                    rejection_code="MISSING_NAME",
                    rejection_reason="Feature is missing an administrative entity name.",
                    raw_properties=raw_props,
                )
            )
            continue

        if admin_level not in ADMIN_LEVEL_RANK:
            rejections.append(
                _PendingRejection(
                    row_index=idx,
                    source_identifier=lgd_code,
                    official_name=official_name,
                    admin_level=admin_level or None,
                    rejection_code="INVALID_ADMIN_LEVEL",
                    rejection_reason=(
                        f"Missing or unsupported admin_level '{admin_level}'. "
                        f"Expected one of: {', '.join(ADMIN_LEVEL_RANK.keys())}."
                    ),
                    raw_properties=raw_props,
                )
            )
            continue

        if lgd_err is not None:
            rejections.append(
                _PendingRejection(
                    row_index=idx,
                    source_identifier=str(raw_lgd),
                    official_name=official_name,
                    admin_level=admin_level,
                    rejection_code="INVALID_LGD_IDENTIFIER",
                    rejection_reason=lgd_err,
                    raw_properties=raw_props,
                )
            )
            continue

        if lgd_code is None:
            missing_identifiers += 1

        raw_ext = _pick_column_value(row_dict, EXT_CODE_CANDIDATES)
        ext_code = str(raw_ext).strip() if raw_ext is not None else None

        if lgd_code is not None:
            dedup_key = (admin_level, lgd_code)
            if dedup_key in seen_batch_lgd:
                duplicate_records += 1
                rejections.append(
                    _PendingRejection(
                        row_index=idx,
                        source_identifier=lgd_code,
                        official_name=official_name,
                        admin_level=admin_level,
                        rejection_code="DUPLICATE_LGD_IN_BATCH",
                        rejection_reason=(
                            f"Duplicate LGD '{lgd_code}' at level '{admin_level}' inside batch."
                        ),
                        raw_properties=raw_props,
                    )
                )
                continue
            seen_batch_lgd.add(dedup_key)
        elif ext_code:
            ext_key = (admin_level, ext_code)
            if ext_key in seen_batch_ext:
                duplicate_records += 1
                rejections.append(
                    _PendingRejection(
                        row_index=idx,
                        source_identifier=ext_code,
                        official_name=official_name,
                        admin_level=admin_level,
                        rejection_code="DUPLICATE_SOURCE_ID_IN_BATCH",
                        rejection_reason=(
                            f"Duplicate source ID '{ext_code}' at level '{admin_level}' in batch."
                        ),
                        raw_properties=raw_props,
                    )
                )
                continue
            seen_batch_ext.add(ext_key)

        raw_parent_lgd = _pick_column_value(row_dict, PARENT_LGD_CANDIDATES)
        parent_lgd_code, _, parent_lgd_err = validate_lgd_code(raw_parent_lgd)
        if parent_lgd_err is not None:
            missing_parents += 1
            rejections.append(
                _PendingRejection(
                    row_index=idx,
                    source_identifier=lgd_code or ext_code,
                    official_name=official_name,
                    admin_level=admin_level,
                    rejection_code="INVALID_PARENT_LGD",
                    rejection_reason=f"Invalid parent LGD identifier: {parent_lgd_err}",
                    raw_properties=raw_props,
                )
            )
            continue

        raw_parent_uuid = _clean_scalar(row_dict.get("parent_id"))
        parent_uuid: uuid.UUID | None = default_parent_id
        if raw_parent_uuid is not None:
            try:
                parent_uuid = uuid.UUID(str(raw_parent_uuid))
            except ValueError:
                missing_parents += 1
                rejections.append(
                    _PendingRejection(
                        row_index=idx,
                        source_identifier=lgd_code,
                        official_name=official_name,
                        admin_level=admin_level,
                        rejection_code="INVALID_PARENT_UUID",
                        rejection_reason=f"Invalid parent_id UUID '{raw_parent_uuid}'.",
                        raw_properties=raw_props,
                    )
                )
                continue

        geom = row_dict.get("geometry")
        geom_res = process_geometry(
            geom,
            allow_repair=allow_geometry_repair,
            simplify_tolerance_deg=settings.geo_simplify_tolerance_deg,
        )
        if geom_res.error_code is not None:
            invalid_geometries += 1
            rejections.append(
                _PendingRejection(
                    row_index=idx,
                    source_identifier=lgd_code or ext_code,
                    official_name=official_name,
                    admin_level=admin_level,
                    rejection_code=geom_res.error_code,
                    rejection_reason=geom_res.error_message or "Invalid geometry.",
                    raw_properties=raw_props,
                )
            )
            continue

        if geom_res.geometry_status == "repaired":
            repaired_geometries += 1
            if geom_res.repair_note:
                warnings.append(f"Row {idx} ({official_name}): {geom_res.repair_note}")

        raw_area = _pick_column_value(row_dict, AREA_CANDIDATES)
        supplied_area: float | None = None
        if raw_area is not None:
            try:
                supplied_area = float(raw_area)
            except (TypeError, ValueError):
                supplied_area = None

        if supplied_area is not None and supplied_area > 0.1 and geom_res.area_sq_km is not None:
            rel_diff = abs(supplied_area - geom_res.area_sq_km) / supplied_area
            if rel_diff > 0.50:
                warnings.append(
                    f"Row {idx} ({official_name}): supplied area {supplied_area:.2f} sq km differs "
                    f"from EPSG:7755 geometry area {geom_res.area_sq_km:.2f} km2 by {rel_diff:.0%}."
                )

        raw_census = _pick_column_value(row_dict, CENSUS_CANDIDATES)
        census_code = str(raw_census).strip() if raw_census is not None else None
        raw_label = _pick_column_value(row_dict, LABEL_CANDIDATES)
        local_level_label = str(raw_label).strip() if raw_label is not None else None
        raw_aliases = _pick_column_value(row_dict, ALIAS_CANDIDATES)
        aliases = _parse_aliases(raw_aliases, official_name)
        raw_ref = _pick_column_value(row_dict, REF_CANDIDATES)
        source_record_ref = str(raw_ref).strip() if raw_ref is not None else f"row:{idx}"
        eff_date = (
            _parse_date(_pick_column_value(row_dict, DATE_CANDIDATES)) or source_publication_date
        )

        extra_props = {k: v for k, v in raw_props.items() if k.lower() not in _IGNORED_PROP_KEYS}

        candidates.append(
            _CandidateRecord(
                row_index=idx,
                official_name=official_name,
                normalized_name=normalize_geo_name(official_name),
                admin_level=admin_level,
                local_level_label=local_level_label,
                lgd_code=lgd_code,
                lgd_status=lgd_status,
                census_code=census_code,
                external_source_code=ext_code,
                parent_lgd_code=parent_lgd_code,
                parent_uuid=parent_uuid,
                aliases=aliases,
                supplied_area_sq_km=supplied_area,
                source_record_ref=source_record_ref,
                effective_date=eff_date,
                geometry_result=geom_res,
                properties_json=extra_props,
                raw_properties=raw_props,
            )
        )

    # Process from broadest admin level to finest so parents in the same file resolve first
    candidates.sort(key=lambda c: (ADMIN_LEVEL_RANK[c.admin_level], c.row_index))

    batch = GeoIngestionBatch(
        id=uuid.uuid4(),
        organization_id=target_org_id,
        uploaded_by_user_id=actor.id,
        data_source_id=data_source.id,
        filename=Path(filename).name[:255],
        file_format=file_format,
        file_checksum_sha256=checksum,
        source_crs=detected_crs,
        source_publication_date=source_publication_date,
        mode=mode,
        status="validated",
        epistemic_tier=effective_tier,
        is_synthetic=effective_synthetic,
        total_records=total_records,
    )
    session.add(batch)
    session.flush()

    imported_records = 0
    updated_records = 0
    skipped_lower_quality = 0
    valid_after_parent_check = 0

    def _find_parent(
        cand: _CandidateRecord,
    ) -> tuple[GeographicEntity | None, str | None, str | None]:
        scope_cond = (
            or_(
                GeographicEntity.organization_id == target_org_id,
                GeographicEntity.organization_id.is_(None),
            )
            if target_org_id is not None
            else GeographicEntity.organization_id.is_(None)
        )

        if cand.parent_uuid is not None:
            parent = session.scalar(
                select(GeographicEntity).where(
                    GeographicEntity.id == cand.parent_uuid,
                    GeographicEntity.is_active.is_(True),
                    scope_cond,
                )
            )
            if parent is None:
                return (
                    None,
                    "MISSING_PARENT",
                    f"Referenced parent_id '{cand.parent_uuid}' not found in scope.",
                )
            if ADMIN_LEVEL_RANK[parent.admin_level] >= ADMIN_LEVEL_RANK[cand.admin_level]:
                return (
                    None,
                    "INVALID_HIERARCHY_ORDER",
                    f"Parent level '{parent.admin_level}' cannot contain '{cand.admin_level}'.",
                )
            return parent, None, None

        if cand.parent_lgd_code is not None:
            parent = session.scalar(
                select(GeographicEntity)
                .where(
                    GeographicEntity.lgd_code == cand.parent_lgd_code,
                    GeographicEntity.is_active.is_(True),
                    GeographicEntity.is_synthetic.is_(effective_synthetic),
                    scope_cond,
                )
                .order_by(GeographicEntity.hierarchy_depth.asc())
            )
            if parent is None:
                return (
                    None,
                    "MISSING_PARENT",
                    f"Referenced parent_lgd_code '{cand.parent_lgd_code}' does not exist.",
                )
            if ADMIN_LEVEL_RANK[parent.admin_level] >= ADMIN_LEVEL_RANK[cand.admin_level]:
                return (
                    None,
                    "INVALID_HIERARCHY_ORDER",
                    (
                        f"Parent '{parent.official_name}' ({parent.admin_level}) "
                        f"cannot contain '{cand.admin_level}'."
                    ),
                )
            return parent, None, None

        return None, None, None

    # Track in-batch validated parent LGD codes when running validate_only (no DB writes)
    simulated_batch_parents: dict[str, str] = {}

    for cand in candidates:
        parent_entity, p_err_code, p_err_msg = _find_parent(cand)

        if (
            p_err_code == "MISSING_PARENT"
            and mode == "validate_only"
            and cand.parent_lgd_code
            and cand.parent_lgd_code in simulated_batch_parents
        ):
            parent_lvl = simulated_batch_parents[cand.parent_lgd_code]
            if ADMIN_LEVEL_RANK[parent_lvl] >= ADMIN_LEVEL_RANK[cand.admin_level]:
                p_err_code = "INVALID_HIERARCHY_ORDER"
                p_err_msg = f"Parent level '{parent_lvl}' cannot contain '{cand.admin_level}'."
            else:
                p_err_code = None
                p_err_msg = None

        if p_err_code is not None:
            missing_parents += 1
            rejections.append(
                _PendingRejection(
                    row_index=cand.row_index,
                    source_identifier=cand.lgd_code or cand.external_source_code,
                    official_name=cand.official_name,
                    admin_level=cand.admin_level,
                    rejection_code=p_err_code,
                    rejection_reason=p_err_msg or "Parent validation failed.",
                    raw_properties=cand.raw_properties,
                )
            )
            continue

        valid_after_parent_check += 1
        if cand.lgd_code:
            simulated_batch_parents[cand.lgd_code] = cand.admin_level

        if mode == "validate_only":
            continue

        # Lookup existing record in (org, is_synthetic, admin_level, identifier)
        org_match = (
            GeographicEntity.organization_id == target_org_id
            if target_org_id is not None
            else GeographicEntity.organization_id.is_(None)
        )
        existing: GeographicEntity | None = None
        if cand.lgd_code is not None:
            existing = session.scalar(
                select(GeographicEntity).where(
                    org_match,
                    GeographicEntity.is_synthetic.is_(effective_synthetic),
                    GeographicEntity.admin_level == cand.admin_level,
                    GeographicEntity.lgd_code == cand.lgd_code,
                    GeographicEntity.is_active.is_(True),
                )
            )
        elif cand.external_source_code is not None:
            existing = session.scalar(
                select(GeographicEntity).where(
                    org_match,
                    GeographicEntity.is_synthetic.is_(effective_synthetic),
                    GeographicEntity.admin_level == cand.admin_level,
                    GeographicEntity.external_source_code == cand.external_source_code,
                    GeographicEntity.is_active.is_(True),
                )
            )

        incoming_conf = DEFAULT_CONFIDENCE_BY_TIER.get(effective_tier, 0.5)
        incoming_verif = DEFAULT_VERIFICATION_BY_TIER.get(effective_tier, "unverified")

        if existing is not None:
            existing_rank = EPISTEMIC_RANK.get(existing.epistemic_tier, 0)
            incoming_rank = EPISTEMIC_RANK.get(effective_tier, 0)
            if existing.verification_status == "verified" and incoming_rank < existing_rank:
                skipped_lower_quality += 1
                rejections.append(
                    _PendingRejection(
                        row_index=cand.row_index,
                        source_identifier=cand.lgd_code or cand.external_source_code,
                        official_name=cand.official_name,
                        admin_level=cand.admin_level,
                        rejection_code="PROTECTED_VERIFIED_RECORD",
                        rejection_reason=(
                            f"Existing verified record ({existing.epistemic_tier}) cannot be "
                            f"overwritten by lower-quality source ({effective_tier})."
                        ),
                        raw_properties=cand.raw_properties,
                    )
                )
                continue

        g = cand.geometry_result
        area_val = g.area_sq_km if g.area_sq_km is not None else cand.supplied_area_sq_km
        area_src = (
            "calculated_epsg7755"
            if g.area_sq_km is not None
            else ("supplied" if cand.supplied_area_sq_km is not None else "unavailable")
        )

        boundary_wkb = from_shape(g.boundary, srid=4326) if g.boundary is not None else None
        simplified_wkb = (
            from_shape(g.boundary_simplified, srid=4326)
            if g.boundary_simplified is not None
            else None
        )
        raw_wkb = from_shape(g.source_raw, srid=4326) if g.source_raw is not None else None
        centroid_wkb = from_shape(g.centroid, srid=4326) if g.centroid is not None else None

        if existing is None:
            entity_id = uuid.uuid4()
            parent_id = parent_entity.id if parent_entity else None
            depth = (parent_entity.hierarchy_depth + 1) if parent_entity else 0
            path = (
                f"{parent_entity.hierarchy_path}/{entity_id}"
                if parent_entity and parent_entity.hierarchy_path
                else str(entity_id)
            )
            state_id = (
                entity_id
                if cand.admin_level == "state"
                else (parent_entity.state_id if parent_entity else None)
            )
            district_id = (
                entity_id
                if cand.admin_level == "district"
                else (parent_entity.district_id if parent_entity else None)
            )

            entity = GeographicEntity(
                id=entity_id,
                organization_id=target_org_id,
                admin_level=cand.admin_level,
                local_level_label=cand.local_level_label,
                official_name=cand.official_name,
                normalized_name=cand.normalized_name,
                lgd_code=cand.lgd_code,
                lgd_status=cand.lgd_status,
                census_code=cand.census_code,
                external_source_code=cand.external_source_code,
                parent_id=parent_id,
                state_id=state_id,
                district_id=district_id,
                hierarchy_depth=depth,
                hierarchy_path=path,
                aliases_json=cand.aliases,
                source_crs=detected_crs,
                boundary_geom=boundary_wkb,
                boundary_simplified_geom=simplified_wkb,
                source_raw_geom=raw_wkb,
                centroid_geom=centroid_wkb,
                area_sq_km=area_val,
                area_source=area_src,
                geometry_status=g.geometry_status,
                geometry_repair_note=g.repair_note,
                data_source_id=data_source.id,
                ingestion_batch_id=batch.id,
                source_record_ref=cand.source_record_ref,
                epistemic_tier=effective_tier,
                verification_status=incoming_verif,
                confidence_score=incoming_conf,
                effective_date=cand.effective_date,
                is_synthetic=effective_synthetic,
                is_active=True,
                properties_json=cand.properties_json,
            )
            session.add(entity)
            session.flush()

            for alias in cand.aliases:
                session.add(
                    GeographicAlias(
                        entity_id=entity.id,
                        alias_name=alias,
                        normalized_alias=normalize_geo_name(alias),
                        alias_type="spelling_variant",
                        source_name=data_source.name,
                    )
                )
            imported_records += 1
        else:
            existing.official_name = cand.official_name
            existing.normalized_name = cand.normalized_name
            if cand.local_level_label is not None:
                existing.local_level_label = cand.local_level_label
            if cand.census_code is not None:
                existing.census_code = cand.census_code
            if parent_entity is not None:
                existing.parent_id = parent_entity.id
                existing.hierarchy_depth = parent_entity.hierarchy_depth + 1
                existing.hierarchy_path = (
                    f"{parent_entity.hierarchy_path}/{existing.id}"
                    if parent_entity.hierarchy_path
                    else str(existing.id)
                )
                existing.state_id = (
                    parent_entity.state_id if existing.admin_level != "state" else existing.id
                )
                existing.district_id = (
                    parent_entity.district_id if existing.admin_level != "district" else existing.id
                )
            if boundary_wkb is not None:
                existing.boundary_geom = boundary_wkb
                existing.boundary_simplified_geom = simplified_wkb
                existing.source_raw_geom = raw_wkb
                existing.geometry_status = g.geometry_status
                existing.geometry_repair_note = g.repair_note
            if centroid_wkb is not None:
                existing.centroid_geom = centroid_wkb
            if area_val is not None:
                existing.area_sq_km = area_val
                existing.area_source = area_src
            existing.source_crs = detected_crs
            existing.data_source_id = data_source.id
            existing.ingestion_batch_id = batch.id
            existing.source_record_ref = cand.source_record_ref
            existing.epistemic_tier = effective_tier
            existing.verification_status = incoming_verif
            existing.confidence_score = incoming_conf
            existing.effective_date = cand.effective_date

            merged_aliases = list(dict.fromkeys([*(existing.aliases_json or []), *cand.aliases]))
            existing.aliases_json = merged_aliases
            existing_norms = {
                a.normalized_alias
                for a in session.scalars(
                    select(GeographicAlias).where(GeographicAlias.entity_id == existing.id)
                ).all()
            }
            for alias in cand.aliases:
                norm_alias = normalize_geo_name(alias)
                if norm_alias not in existing_norms:
                    existing_norms.add(norm_alias)
                    session.add(
                        GeographicAlias(
                            entity_id=existing.id,
                            alias_name=alias,
                            normalized_alias=norm_alias,
                            alias_type="spelling_variant",
                            source_name=data_source.name,
                        )
                    )
            session.flush()
            updated_records += 1

    # Persist all rejections
    for rej in rejections:
        session.add(
            GeoIngestionRejection(
                batch_id=batch.id,
                row_index=rej.row_index,
                source_identifier=rej.source_identifier,
                official_name=rej.official_name,
                admin_level=rej.admin_level,
                rejection_code=rej.rejection_code,
                rejection_reason=rej.rejection_reason,
                raw_properties=rej.raw_properties,
            )
        )

    rejected_count = len(rejections)
    batch.valid_records = valid_after_parent_check
    batch.invalid_records = rejected_count
    batch.duplicate_records = duplicate_records
    batch.missing_identifiers = missing_identifiers
    batch.missing_parents = missing_parents
    batch.invalid_geometries = invalid_geometries
    batch.repaired_geometries = repaired_geometries
    batch.imported_records = imported_records
    batch.updated_records = updated_records
    batch.rejected_records = rejected_count
    batch.skipped_lower_quality = skipped_lower_quality
    batch.completed_at = datetime.now(UTC)
    if mode == "validate_only":
        batch.status = "validated" if rejected_count == 0 else "validated_with_errors"
    else:
        batch.status = "completed" if rejected_count == 0 else "completed_with_errors"

    batch.summary_json = {
        "warnings": warnings[:100],
        "epsg_storage": "EPSG:4326",
        "epsg_area": "EPSG:7755",
        "is_synthetic": effective_synthetic,
        "pilot_district_status": "NOT_DECIDED",
    }

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="geo.ingestion_validated" if mode == "validate_only" else "geo.ingestion_committed",
        resource_type="geo_ingestion_batch",
        resource_id=str(batch.id),
        details={
            "filename": batch.filename,
            "file_format": batch.file_format,
            "data_source_code": data_source.code,
            "organization_id": str(target_org_id) if target_org_id else None,
            "mode": mode,
            "status": batch.status,
            "total_records": total_records,
            "valid_records": valid_after_parent_check,
            "imported_records": imported_records,
            "updated_records": updated_records,
            "rejected_records": rejected_count,
            "is_synthetic": effective_synthetic,
        },
        ip_address=ip_address,
    )

    session.commit()
    session.refresh(batch)

    persisted_rejections = session.scalars(
        select(GeoIngestionRejection)
        .where(GeoIngestionRejection.batch_id == batch.id)
        .order_by(GeoIngestionRejection.row_index.asc())
        .limit(200)
    ).all()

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
            for rej in persisted_rejections
        ],
    )
