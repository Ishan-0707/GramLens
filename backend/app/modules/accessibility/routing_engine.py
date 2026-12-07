"""Pure deterministic shortest-path routing, isochrone service-area & E2SFCA engine."""

import heapq
import uuid
from dataclasses import dataclass
from typing import Any

from pyproj import Geod, Transformer
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import transform as shapely_transform
from shapely.ops import unary_union

_GEOD = Geod(ellps="WGS84")
_TO_7755 = Transformer.from_crs("EPSG:4326", "EPSG:7755", always_xy=True)
_TO_4326 = Transformer.from_crs("EPSG:7755", "EPSG:4326", always_xy=True)


@dataclass
class GraphEdge:
    segment_id: uuid.UUID
    src_junction_id: uuid.UUID
    dst_junction_id: uuid.UUID
    length_m: float
    travel_time_min: float
    speed_kmh: float
    coords: list[tuple[float, float]]
    road_class: str
    surface_type: str
    monsoon_passable: bool


def geodesic_distance_m(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    """Compute exact WGS84 ellipsoidal straight-line distance in meters."""
    _, _, dist = _GEOD.inv(lng1, lat1, lng2, lat2)
    return round(float(dist), 2)


def compute_segment_speed_kmh(
    *,
    travel_mode: str,
    season_mode: str,
    road_class: str,
    surface_type: str,
    physical_condition: str,
    monsoon_passable: bool,
    allowed_modes: list[str],
    travel_modes_config: dict[str, Any],
) -> float | None:
    """Resolve modeled travel speed in km/h or None when segment is impassable for mode/season."""
    if allowed_modes and travel_mode not in allowed_modes:
        return None
    if (
        season_mode == "monsoon"
        and not monsoon_passable
        and travel_mode in {"motorized", "cycling"}
    ):
        return None

    modes_cfg = travel_modes_config.get("modes", {})
    mode_cfg = modes_cfg.get(travel_mode, {})
    cond_mult_map = mode_cfg.get("condition_multiplier", {})
    cond_mult = float(cond_mult_map.get(physical_condition, 1.0))
    monsoon_mult = (
        float(mode_cfg.get("monsoon_multiplier", 0.75)) if season_mode == "monsoon" else 1.0
    )

    if travel_mode == "motorized":
        class_speeds = mode_cfg.get("by_road_class_kmh", {})
        base = float(class_speeds.get(road_class, mode_cfg.get("default_speed_kmh", 20.0)))
        if base <= 0.0:
            return None
        surf_mult_map = mode_cfg.get("by_surface_multiplier", {})
        surf_mult = float(surf_mult_map.get(surface_type, 0.75))
        eff = base * surf_mult * cond_mult * monsoon_mult
    else:
        surf_speeds = mode_cfg.get("by_surface_kmh", {})
        base = float(surf_speeds.get(surface_type, mode_cfg.get("default_speed_kmh", 4.5)))
        if base <= 0.0:
            return None
        eff = base * cond_mult * monsoon_mult

    return round(max(0.5, eff), 2)


class RoadNetworkGraph:
    """In-memory directed weighted road graph built from PostGIS junctions & segments."""

    def __init__(
        self,
        *,
        junction_coords: dict[uuid.UUID, tuple[float, float]],
        junction_metrics: dict[uuid.UUID, tuple[float, float]],
        edges_by_src: dict[uuid.UUID, list[GraphEdge]],
        all_edges: list[GraphEdge],
        travel_mode: str,
        season_mode: str,
    ) -> None:
        self.junction_coords = junction_coords
        self.junction_metrics = junction_metrics
        self.edges_by_src = edges_by_src
        self.all_edges = all_edges
        self.travel_mode = travel_mode
        self.season_mode = season_mode

    def snap_point(
        self, lng: float, lat: float, max_snap_distance_m: float
    ) -> tuple[uuid.UUID | None, float | None]:
        """Snap WGS84 coordinate to nearest active graph junction within tolerance."""
        if not self.junction_metrics:
            return None, None
        mx, my = _TO_7755.transform(lng, lat)
        best_id: uuid.UUID | None = None
        best_euclid_sq = float("inf")
        for jid, (jx, jy) in self.junction_metrics.items():
            if jid not in self.edges_by_src:
                continue
            d_sq = (mx - jx) ** 2 + (my - jy) ** 2
            if d_sq < best_euclid_sq:
                best_euclid_sq = d_sq
                best_id = jid
        if best_id is None:
            return None, None
        jlng, jlat = self.junction_coords[best_id]
        exact_m = geodesic_distance_m(lng, lat, jlng, jlat)
        if exact_m > max_snap_distance_m:
            return None, exact_m
        return best_id, exact_m

    def shortest_path(
        self,
        src_junction_id: uuid.UUID,
        dst_junction_id: uuid.UUID,
        *,
        weight_by: str = "time",
    ) -> tuple[float, float, LineString | None] | None:
        """Compute shortest path returning (network_distance_m, travel_time_min, LineString)."""
        if src_junction_id == dst_junction_id:
            lng, lat = self.junction_coords[src_junction_id]
            return 0.0, 0.0, LineString([(lng, lat), (lng, lat)])

        pq: list[tuple[float, int, uuid.UUID]] = [(0.0, 0, src_junction_id)]
        best_cost: dict[uuid.UUID, float] = {src_junction_id: 0.0}
        prev_edge: dict[uuid.UUID, tuple[uuid.UUID, GraphEdge]] = {}
        tie = 0

        while pq:
            cur_cost, _, cur = heapq.heappop(pq)
            if cur == dst_junction_id:
                break
            if cur_cost > best_cost.get(cur, float("inf")):
                continue
            for edge in self.edges_by_src.get(cur, []):
                step_w = edge.travel_time_min if weight_by == "time" else edge.length_m
                nxt_cost = cur_cost + step_w
                if nxt_cost < best_cost.get(edge.dst_junction_id, float("inf")):
                    best_cost[edge.dst_junction_id] = nxt_cost
                    prev_edge[edge.dst_junction_id] = (cur, edge)
                    tie += 1
                    heapq.heappush(pq, (nxt_cost, tie, edge.dst_junction_id))

        if dst_junction_id not in prev_edge:
            return None

        # Reconstruct path geometry & cumulative distance/time
        path_edges: list[GraphEdge] = []
        cursor = dst_junction_id
        while cursor != src_junction_id:
            parent_id, edge = prev_edge[cursor]
            path_edges.append(edge)
            cursor = parent_id
        path_edges.reverse()

        total_dist_m = round(sum(e.length_m for e in path_edges), 2)
        total_time_min = round(sum(e.travel_time_min for e in path_edges), 2)

        coords: list[tuple[float, float]] = []
        for e in path_edges:
            if not coords:
                coords.extend(e.coords)
            else:
                coords.extend(e.coords[1:])
        geom = LineString(coords) if len(coords) >= 2 else None
        return total_dist_m, total_time_min, geom

    def shortest_times_from(
        self,
        origin_junction_id: uuid.UUID,
        *,
        max_time_min: float | None = None,
    ) -> tuple[dict[uuid.UUID, float], dict[uuid.UUID, float]]:
        """Dijkstra from one origin returning (junction_id -> time_min, junction_id -> dist_m)."""
        pq: list[tuple[float, int, uuid.UUID]] = [(0.0, 0, origin_junction_id)]
        best_time: dict[uuid.UUID, float] = {origin_junction_id: 0.0}
        best_dist: dict[uuid.UUID, float] = {origin_junction_id: 0.0}
        tie = 0

        while pq:
            cur_t, _, cur = heapq.heappop(pq)
            if cur_t > best_time.get(cur, float("inf")):
                continue
            if max_time_min is not None and cur_t > max_time_min:
                break
            cur_d = best_dist[cur]
            for edge in self.edges_by_src.get(cur, []):
                nxt_t = cur_t + edge.travel_time_min
                if max_time_min is not None and nxt_t > max_time_min:
                    continue
                if nxt_t < best_time.get(edge.dst_junction_id, float("inf")):
                    best_time[edge.dst_junction_id] = nxt_t
                    best_dist[edge.dst_junction_id] = cur_d + edge.length_m
                    tie += 1
                    heapq.heappush(pq, (nxt_t, tie, edge.dst_junction_id))

        return best_time, best_dist


def build_road_graph(
    *,
    junctions: list[Any],
    segments: list[Any],
    junction_xy_lookup: dict[uuid.UUID, tuple[float, float]],
    segment_coords_lookup: dict[uuid.UUID, list[tuple[float, float]]],
    travel_mode: str,
    season_mode: str,
    travel_modes_config: dict[str, Any],
) -> RoadNetworkGraph:
    """Build directed travel-time graph over valid active segments for mode and season."""
    j_coords: dict[uuid.UUID, tuple[float, float]] = {}
    j_metrics: dict[uuid.UUID, tuple[float, float]] = {}
    for j in junctions:
        lng, lat = junction_xy_lookup[j.id]
        j_coords[j.id] = (lng, lat)
        j_metrics[j.id] = _TO_7755.transform(lng, lat)

    edges_by_src: dict[uuid.UUID, list[GraphEdge]] = {}
    all_edges: list[GraphEdge] = []

    for seg in segments:
        if not seg.is_valid_topology:
            continue
        speed = compute_segment_speed_kmh(
            travel_mode=travel_mode,
            season_mode=season_mode,
            road_class=seg.road_class,
            surface_type=seg.surface_type,
            physical_condition=seg.physical_condition,
            monsoon_passable=seg.monsoon_passable,
            allowed_modes=list(seg.allowed_modes_json or []),
            travel_modes_config=travel_modes_config,
        )
        if speed is None or speed <= 0:
            continue

        raw_coords = segment_coords_lookup[seg.id]
        # Travel time in minutes = (length_m / 1000) / speed_kmh * 60
        time_min = (float(seg.length_m) / 1000.0) / speed * 60.0

        if seg.one_way in {"bidirectional", "forward"}:
            e_fwd = GraphEdge(
                segment_id=seg.id,
                src_junction_id=seg.source_junction_id,
                dst_junction_id=seg.target_junction_id,
                length_m=float(seg.length_m),
                travel_time_min=time_min,
                speed_kmh=speed,
                coords=raw_coords,
                road_class=seg.road_class,
                surface_type=seg.surface_type,
                monsoon_passable=seg.monsoon_passable,
            )
            edges_by_src.setdefault(seg.source_junction_id, []).append(e_fwd)
            all_edges.append(e_fwd)

        if seg.one_way in {"bidirectional", "reverse"}:
            e_rev = GraphEdge(
                segment_id=seg.id,
                src_junction_id=seg.target_junction_id,
                dst_junction_id=seg.source_junction_id,
                length_m=float(seg.length_m),
                travel_time_min=time_min,
                speed_kmh=speed,
                coords=list(reversed(raw_coords)),
                road_class=seg.road_class,
                surface_type=seg.surface_type,
                monsoon_passable=seg.monsoon_passable,
            )
            edges_by_src.setdefault(seg.target_junction_id, []).append(e_rev)
            all_edges.append(e_rev)

    return RoadNetworkGraph(
        junction_coords=j_coords,
        junction_metrics=j_metrics,
        edges_by_src=edges_by_src,
        all_edges=all_edges,
        travel_mode=travel_mode,
        season_mode=season_mode,
    )


def build_service_area_polygon(
    *,
    graph: RoadNetworkGraph,
    facility_lng: float,
    facility_lat: float,
    facility_junction_id: uuid.UUID,
    threshold_minutes: float,
    buffer_m: float = 400.0,
) -> tuple[MultiPolygon | None, float | None, dict[uuid.UUID, float]]:
    """Build MultiPolygon isochrone catchment around reachable road segments within threshold."""
    reach_times, _ = graph.shortest_times_from(
        facility_junction_id, max_time_min=threshold_minutes
    )
    if not reach_times:
        return None, None, {}

    geoms_7755: list[Any] = []
    fx, fy = _TO_7755.transform(facility_lng, facility_lat)
    geoms_7755.append(Point(fx, fy).buffer(buffer_m))

    for jid, t_min in reach_times.items():
        if t_min <= threshold_minutes:
            jx, jy = graph.junction_metrics[jid]
            geoms_7755.append(Point(jx, jy).buffer(buffer_m))
        for edge in graph.edges_by_src.get(jid, []):
            if edge.dst_junction_id in reach_times and (
                reach_times[edge.dst_junction_id] <= threshold_minutes
            ):
                line_7755 = shapely_transform(
                    _TO_7755.transform, LineString(edge.coords)
                )
                geoms_7755.append(line_7755.buffer(buffer_m))

    unioned = unary_union(geoms_7755)
    area_sq_km = round(float(unioned.area) / 1_000_000.0, 4) if unioned.area > 0 else None
    poly_4326 = shapely_transform(_TO_4326.transform, unioned)

    if isinstance(poly_4326, Polygon):
        mp = MultiPolygon([poly_4326])
    elif isinstance(poly_4326, MultiPolygon):
        mp = poly_4326
    else:
        mp = None
    return mp, area_sq_km, reach_times


def decay_weight(
    travel_time_min: float, threshold_minutes: float, decay_bands: list[dict[str, Any]]
) -> float:
    """Resolve stepped distance-decay weight W(t_ij) cleanly from methodology config."""
    if threshold_minutes <= 0 or travel_time_min > threshold_minutes:
        return 0.0
    ratio = travel_time_min / threshold_minutes
    for band in sorted(decay_bands, key=lambda b: float(b.get("max_ratio", 1.0))):
        if ratio <= float(band.get("max_ratio", 1.0)):
            return float(band.get("weight", 0.0))
    return 0.0


def build_explainability_payload(
    *,
    origin_village_id: str,
    origin_village_name: str,
    destination_facility_id: str | None,
    destination_facility_name: str | None,
    facility_category_code: str,
    network_dataset_code: str | None,
    network_dataset_version: str | None,
    network_calculation_method: str,
    travel_mode: str,
    season_mode: str,
    straight_line_distance_m: float | None,
    network_distance_m: float | None,
    estimated_travel_time_min: float | None,
    assumed_speed_kmh: float | None,
    population_reference_year: int | None,
    facility_capacity_summary: dict[str, Any],
    calculated_at_iso: str,
    methodology_version_code: str,
    source_provenance: list[str],
    confidence_score: float,
    confidence_tier: str,
    limitations: list[str],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble full 16-point Section 10 accessibility traceability payload."""
    payload: dict[str, Any] = {
        "1_origin_location": {"village_id": origin_village_id, "village_name": origin_village_name},
        "2_destination_facility": {
            "facility_id": destination_facility_id,
            "facility_name": destination_facility_name,
        },
        "3_facility_category": facility_category_code,
        "4_network_dataset_version": {
            "dataset_code": network_dataset_code,
            "version": network_dataset_version,
        },
        "5_network_calculation_method": network_calculation_method,
        "6_travel_mode": {"mode": travel_mode, "season": season_mode},
        "7_distance": {
            "straight_line_distance_m": straight_line_distance_m,
            "network_distance_m": network_distance_m,
        },
        "8_travel_time_estimate_min": estimated_travel_time_min,
        "9_assumed_speed_kmh": assumed_speed_kmh,
        "10_population_reference_year": population_reference_year,
        "11_facility_capacity_inputs": facility_capacity_summary,
        "12_calculation_timestamp": calculated_at_iso,
        "13_methodology_version": methodology_version_code,
        "14_source_provenance": source_provenance,
        "15_confidence": {"score": confidence_score, "tier": confidence_tier},
        "16_known_limitations": limitations,
    }
    if extra:
        payload["details"] = extra
    return payload
