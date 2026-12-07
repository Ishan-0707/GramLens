"""Unit tests for spatial utilities, EPSG:7755 area, LGD validation, and geometry repair."""

from shapely.geometry import LineString, Point, Polygon

from app.modules.geo.spatial import (
    compute_area_sq_km,
    normalize_geo_name,
    process_geometry,
    validate_lgd_code,
)


def test_normalize_geo_name_and_lgd_code_validation() -> None:
    assert normalize_geo_name("  Karanjia   Block ") == "karanjia block"

    # Leading zeros strictly preserved as strings
    code, status, err = validate_lgd_code("00412")
    assert code == "00412"
    assert status == "available"
    assert err is None

    # Integer float coerced without losing whole digits
    code_f, status_f, err_f = validate_lgd_code(1050.0)
    assert code_f == "1050"
    assert status_f == "available"
    assert err_f is None

    # Missing/null LGD is never fabricated
    code_na, status_na, err_na = validate_lgd_code("N/A")
    assert code_na is None
    assert status_na == "unavailable"
    assert err_na is None

    # Invalid alphanumeric text flagged cleanly
    code_bad, status_bad, err_bad = validate_lgd_code("LGD-XYZ")
    assert code_bad is None
    assert status_bad == "unavailable"
    assert err_bad is not None


def test_geometry_validation_repair_and_epsg7755_area() -> None:
    valid_poly = Polygon([(78.0, 20.0), (78.05, 20.0), (78.05, 20.05), (78.0, 20.05)])
    res = process_geometry(valid_poly, allow_repair=False)
    assert res.error_code is None
    assert res.geometry_status == "valid"
    assert res.boundary is not None
    assert res.centroid is not None
    assert res.area_sq_km is not None
    assert 20.0 < res.area_sq_km < 40.0
    assert res.area_sq_km == compute_area_sq_km(valid_poly)

    # Bowtie self-intersecting polygon
    bowtie = Polygon([(78.0, 20.0), (78.05, 20.05), (78.05, 20.0), (78.0, 20.05)])
    assert not bowtie.is_valid

    rejected = process_geometry(bowtie, allow_repair=False)
    assert rejected.error_code == "INVALID_GEOMETRY"

    repaired = process_geometry(bowtie, allow_repair=True)
    assert repaired.error_code is None
    assert repaired.geometry_status == "repaired"
    assert repaired.source_raw is not None
    assert repaired.boundary is not None and repaired.boundary.is_valid
    assert repaired.repair_note is not None


def test_geometry_rejects_unexpected_lines_empty_and_out_of_bounds() -> None:
    line = LineString([(78.0, 20.0), (78.1, 20.1)])
    res_line = process_geometry(line)
    assert res_line.error_code == "UNEXPECTED_GEOMETRY_TYPE"

    empty_poly = Polygon()
    res_empty = process_geometry(empty_poly)
    assert res_empty.error_code == "EMPTY_GEOMETRY"

    oob_poly = Polygon([(190.0, 20.0), (191.0, 20.0), (191.0, 21.0), (190.0, 20.0)])
    res_oob = process_geometry(oob_poly)
    assert res_oob.error_code == "COORDINATES_OUT_OF_RANGE"

    pt = Point(78.05, 20.05)
    res_pt = process_geometry(pt)
    assert res_pt.error_code is None
    assert res_pt.geometry_status == "missing"
    assert res_pt.centroid is not None
