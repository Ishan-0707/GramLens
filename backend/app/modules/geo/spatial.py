"""Pure spatial, CRS, LGD validation, and geometry normalization utilities."""

import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from pyproj import Transformer
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform as shapely_transform
from shapely.validation import explain_validity, make_valid

ADMIN_LEVEL_RANK: dict[str, int] = {
    "country": 0,
    "state": 1,
    "district": 2,
    "sub_district": 3,
    "block": 4,
    "gram_panchayat": 5,
    "village": 6,
}

EPISTEMIC_RANK: dict[str, int] = {
    "verified": 5,
    "official_outdated": 4,
    "estimated": 3,
    "user_submitted": 2,
    "synthetic_fixture": 1,
    "unavailable": 0,
}

DEFAULT_CONFIDENCE_BY_TIER: dict[str, float] = {
    "verified": 0.90,
    "official_outdated": 0.68,
    "estimated": 0.55,
    "user_submitted": 0.50,
    "synthetic_fixture": 0.40,
    "unavailable": 0.10,
}

DEFAULT_VERIFICATION_BY_TIER: dict[str, str] = {
    "verified": "verified",
    "official_outdated": "verified",
    "estimated": "unverified",
    "user_submitted": "unverified",
    "synthetic_fixture": "unverified",
    "unavailable": "unverified",
}

_WHITESPACE_RE = re.compile(r"\s+")
_LGD_DIGITS_RE = re.compile(r"^\d{1,32}$")


@lru_cache(maxsize=1)
def _transformer_4326_to_7755() -> Transformer:
    """Metric India equal-area projection (WGS 84 / India NSF LCC) for accurate area calculation."""
    return Transformer.from_crs("EPSG:4326", "EPSG:7755", always_xy=True)


def normalize_geo_name(name: str) -> str:
    """Produce a normalized searchable string without mutating display spelling."""
    normalized = unicodedata.normalize("NFKC", name or "").strip().lower()
    return _WHITESPACE_RE.sub(" ", normalized)


def validate_lgd_code(raw_value: Any) -> tuple[str | None, str, str | None]:
    """Validate and normalize an LGD identifier while preserving leading zeros.

    Never fabricates an identifier: absent values become (None, 'unavailable', None).
    """
    if raw_value is None:
        return None, "unavailable", None

    if isinstance(raw_value, bool):
        return None, "unavailable", "Boolean value is not a valid LGD identifier."

    if isinstance(raw_value, float):
        if math.isnan(raw_value) or math.isinf(raw_value):
            return None, "unavailable", None
        if raw_value.is_integer():
            text = str(int(raw_value))
        else:
            return None, "unavailable", f"Invalid fractional LGD code '{raw_value}'."
    elif isinstance(raw_value, int):
        text = str(raw_value)
    else:
        text = str(raw_value).strip()

    if not text or text.lower() in {"none", "null", "nan", "na", "n/a", "unavailable"}:
        return None, "unavailable", None

    if not _LGD_DIGITS_RE.match(text):
        return (
            None,
            "unavailable",
            f"LGD identifier '{text}' must be 1-32 ASCII digits preserving leading zeros.",
        )

    return text, "available", None


def compute_area_sq_km(geom_4326: BaseGeometry) -> float | None:
    """Compute geodesic/equal-area sq km in EPSG:7755 from an EPSG:4326 polygon."""
    if geom_4326 is None or geom_4326.is_empty:
        return None
    if not isinstance(geom_4326, (Polygon, MultiPolygon)):
        return None
    projected = shapely_transform(_transformer_4326_to_7755().transform, geom_4326)
    area_m2 = float(projected.area)
    if area_m2 <= 0:
        return None
    return round(area_m2 / 1_000_000.0, 6)


def _extract_polygonal(geom: BaseGeometry) -> MultiPolygon | None:
    """Extract only polygonal components and coerce them into a MultiPolygon."""
    if geom is None or geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return None if geom.is_empty else MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        polys = [p for p in geom.geoms if isinstance(p, Polygon) and not p.is_empty]
        return MultiPolygon(polys) if polys else None
    if hasattr(geom, "geoms"):
        polys: list[Polygon] = []
        for sub in geom.geoms:
            if isinstance(sub, Polygon) and not sub.is_empty:
                polys.append(sub)
            elif isinstance(sub, MultiPolygon):
                polys.extend(p for p in sub.geoms if isinstance(p, Polygon) and not p.is_empty)
        return MultiPolygon(polys) if polys else None
    return None


@dataclass
class ProcessedGeometryResult:
    boundary: MultiPolygon | None
    boundary_simplified: MultiPolygon | None
    source_raw: BaseGeometry | None
    centroid: Point | None
    area_sq_km: float | None
    geometry_status: str
    repair_note: str | None = None
    error_code: str | None = None
    error_message: str | None = None


def process_geometry(
    geom: BaseGeometry | None,
    *,
    allow_repair: bool = True,
    simplify_tolerance_deg: float = 0.001,
) -> ProcessedGeometryResult:
    """Validate, optionally repair via Shapely make_valid, simplify, and derive centroid/area."""
    if geom is None:
        return ProcessedGeometryResult(
            boundary=None,
            boundary_simplified=None,
            source_raw=None,
            centroid=None,
            area_sq_km=None,
            geometry_status="missing",
        )

    if geom.is_empty:
        return ProcessedGeometryResult(
            boundary=None,
            boundary_simplified=None,
            source_raw=None,
            centroid=None,
            area_sq_km=None,
            geometry_status="invalid",
            error_code="EMPTY_GEOMETRY",
            error_message="Feature contains an empty geometry.",
        )

    if isinstance(geom, Point):
        if not (-180.0 <= geom.x <= 180.0 and -90.0 <= geom.y <= 90.0):
            return ProcessedGeometryResult(
                boundary=None,
                boundary_simplified=None,
                source_raw=None,
                centroid=None,
                area_sq_km=None,
                geometry_status="invalid",
                error_code="COORDINATES_OUT_OF_RANGE",
                error_message="Point centroid coordinates fall outside WGS84 bounds.",
            )
        return ProcessedGeometryResult(
            boundary=None,
            boundary_simplified=None,
            source_raw=geom,
            centroid=Point(geom.x, geom.y),
            area_sq_km=None,
            geometry_status="missing",
            repair_note="Only centroid Point supplied; polygon boundary missing.",
        )

    if not isinstance(geom, (Polygon, MultiPolygon)):
        return ProcessedGeometryResult(
            boundary=None,
            boundary_simplified=None,
            source_raw=None,
            centroid=None,
            area_sq_km=None,
            geometry_status="invalid",
            error_code="UNEXPECTED_GEOMETRY_TYPE",
            error_message=f"Expected Polygon/MultiPolygon boundary, got '{geom.geom_type}'.",
        )

    raw_multipoly = _extract_polygonal(geom)
    repair_note: str | None = None
    geometry_status = "valid"
    source_raw_preserved: BaseGeometry | None = None

    if not geom.is_valid:
        validity_reason = explain_validity(geom)
        if not allow_repair:
            return ProcessedGeometryResult(
                boundary=None,
                boundary_simplified=None,
                source_raw=None,
                centroid=None,
                area_sq_km=None,
                geometry_status="invalid",
                error_code="INVALID_GEOMETRY",
                error_message=f"Invalid geometry: {validity_reason}",
            )
        repaired = make_valid(geom)
        multipoly = _extract_polygonal(repaired)
        if multipoly is None or not multipoly.is_valid or multipoly.area <= 0:
            return ProcessedGeometryResult(
                boundary=None,
                boundary_simplified=None,
                source_raw=None,
                centroid=None,
                area_sq_km=None,
                geometry_status="invalid",
                error_code="UNREPAIRABLE_GEOMETRY",
                error_message=f"Geometry remained invalid after repair ({validity_reason}).",
            )
        source_raw_preserved = raw_multipoly or geom
        geometry_status = "repaired"
        repair_note = f"Repaired invalid geometry via shapely.make_valid ({validity_reason})."
    else:
        multipoly = raw_multipoly

    if multipoly is None or multipoly.is_empty:
        return ProcessedGeometryResult(
            boundary=None,
            boundary_simplified=None,
            source_raw=None,
            centroid=None,
            area_sq_km=None,
            geometry_status="invalid",
            error_code="EMPTY_GEOMETRY",
            error_message="Boundary polygon has no usable area.",
        )

    minx, miny, maxx, maxy = multipoly.bounds
    if not (
        -180.0 <= minx <= 180.0
        and -180.0 <= maxx <= 180.0
        and -90.0 <= miny <= 90.0
        and -90.0 <= maxy <= 90.0
    ):
        return ProcessedGeometryResult(
            boundary=None,
            boundary_simplified=None,
            source_raw=None,
            centroid=None,
            area_sq_km=None,
            geometry_status="invalid",
            error_code="COORDINATES_OUT_OF_RANGE",
            error_message=(
                "Boundary coordinates fall outside valid WGS84 range (-180..180, -90..90)."
            ),
        )

    area_km2 = compute_area_sq_km(multipoly)
    if area_km2 is None or area_km2 <= 0:
        return ProcessedGeometryResult(
            boundary=None,
            boundary_simplified=None,
            source_raw=None,
            centroid=None,
            area_sq_km=None,
            geometry_status="invalid",
            error_code="ZERO_AREA_GEOMETRY",
            error_message="Polygon area must be strictly positive.",
        )

    simplified_raw = multipoly.simplify(simplify_tolerance_deg, preserve_topology=True)
    simplified = _extract_polygonal(simplified_raw) or multipoly
    centroid = multipoly.centroid
    if centroid.is_empty or not multipoly.contains(centroid):
        centroid = multipoly.representative_point()

    return ProcessedGeometryResult(
        boundary=multipoly,
        boundary_simplified=simplified,
        source_raw=source_raw_preserved,
        centroid=centroid,
        area_sq_km=area_km2,
        geometry_status=geometry_status,
        repair_note=repair_note,
    )
