"""Defensible topology diagnostics for road-network ingestion."""

from __future__ import annotations

from collections.abc import Iterable

from shapely.geometry import LineString, Point
from shapely.ops import unary_union


def detect_unnoded_crossings(lines: Iterable[LineString]) -> dict[str, object]:
    """Detect interior line intersections that are not present as shared endpoints.

    This reports likely topology gaps but never repairs or merges source segments.
    Crossings can be true grade-separated crossings and require field/source review.
    """
    segments = [line for line in lines if isinstance(line, LineString) and line.is_valid]
    crossing_points: list[dict[str, object]] = []

    for index, left in enumerate(segments):
        for right_index in range(index + 1, len(segments)):
            right = segments[right_index]
            if not left.bounds or not right.bounds:
                continue
            if not (
                max(left.bounds[0], right.bounds[0]) <= min(left.bounds[2], right.bounds[2])
                and max(left.bounds[1], right.bounds[1]) <= min(left.bounds[3], right.bounds[3])
            ):
                continue
            intersection = left.intersection(right)
            if intersection.is_empty:
                continue
            if intersection.geom_type == "Point":
                point = intersection
                if not (
                    point.equals(Point(left.coords[0]))
                    or point.equals(Point(left.coords[-1]))
                    or point.equals(Point(right.coords[0]))
                    or point.equals(Point(right.coords[-1]))
                ):
                    crossing_points.append(
                        {
                            "left_segment": index,
                            "right_segment": right_index,
                            "longitude": float(point.x),
                            "latitude": float(point.y),
                            "status": "likely_un_noded_crossing",
                        }
                    )
            elif intersection.geom_type in {"LineString", "MultiLineString"}:
                continue

    unique_points = {
        (round(float(item["longitude"]), 8), round(float(item["latitude"]), 8))
        for item in crossing_points
    }
    return {
        "unnoded_crossing_count": len(unique_points),
        "crossings": crossing_points[:200],
        "limitation": (
            "Intersections are candidates only; bridges, underpasses and overlapping "
            "source datasets may produce false positives."
        ),
    }


def summarize_topology_validation(lines: Iterable[LineString]) -> dict[str, object]:
    segments = [line for line in lines if isinstance(line, LineString)]
    if not segments:
        return {
            "valid_segment_count": 0,
            "crossing_diagnostics": detect_unnoded_crossings([]),
            "status": "insufficient_topology",
        }

    union = unary_union(segments)
    return {
        "valid_segment_count": len(segments),
        "crossing_diagnostics": detect_unnoded_crossings(segments),
        "union_geometry_type": union.geom_type,
        "status": "validated_for_reporting",
    }
