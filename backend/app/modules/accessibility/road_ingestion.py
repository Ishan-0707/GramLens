"""GeoJSON/vector road network ingestion, CRS validation, snapping & topology builder."""

import hashlib
import json
import math
import uuid
from datetime import date
from typing import Any

from geoalchemy2.shape import from_shape
from pyproj import Geod, Transformer
from shapely.geometry import LineString, MultiLineString, Point, shape
from shapely.ops import transform as shapely_transform
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.accessibility import (
    NetworkTopologyReport,
    RoadJunction,
    RoadNetworkDataset,
    RoadSegment,
)
from app.modules.accessibility.topology_validation import summarize_topology_validation

_WGS84_GEOD = Geod(ellps="WGS84")
_TO_7755 = Transformer.from_crs("EPSG:4326", "EPSG:7755", always_xy=True)
_TO_4326 = Transformer.from_crs("EPSG:7755", "EPSG:4326", always_xy=True)

ALLOWED_ROAD_CLASSES = {"nh", "sh", "mdr", "odr", "vr", "track", "footpath", "unknown"}
ALLOWED_SURFACES = {"paved", "gravel", "unpaved", "earthen", "unknown"}
ALLOWED_CONDITIONS = {"good", "fair", "poor", "critical", "not_assessed"}
ALLOWED_ONE_WAY = {"bidirectional", "forward", "reverse"}


def _normalize_road_class(raw: Any) -> str:
    txt = str(raw or "").strip().lower()
    aliases = {
        "national_highway": "nh",
        "trunk": "nh",
        "primary": "nh",
        "state_highway": "sh",
        "secondary": "sh",
        "major_district_road": "mdr",
        "tertiary": "mdr",
        "other_district_road": "odr",
        "village_road": "vr",
        "unclassified": "vr",
        "residential": "vr",
        "pmgsy": "vr",
        "path": "footpath",
        "footway": "footpath",
    }
    norm = aliases.get(txt, txt)
    return norm if norm in ALLOWED_ROAD_CLASSES else "unknown"


def _normalize_surface(raw: Any) -> str:
    txt = str(raw or "").strip().lower()
    aliases = {
        "asphalt": "paved",
        "concrete": "paved",
        "bituminous": "paved",
        "pucca": "paved",
        "wbm": "gravel",
        "compacted": "gravel",
        "kuchha": "unpaved",
        "dirt": "earthen",
        "mud": "earthen",
    }
    norm = aliases.get(txt, txt)
    return norm if norm in ALLOWED_SURFACES else "unknown"


def _normalize_condition(raw: Any) -> str:
    txt = str(raw or "").strip().lower()
    return txt if txt in ALLOWED_CONDITIONS else "not_assessed"


def _normalize_one_way(raw: Any) -> str:
    if isinstance(raw, bool):
        return "forward" if raw else "bidirectional"
    txt = str(raw or "").strip().lower()
    if txt in {"yes", "true", "1", "forward"}:
        return "forward"
    if txt in {"-1", "reverse"}:
        return "reverse"
    return "bidirectional"


def _parse_allowed_modes(props: dict[str, Any], road_class: str) -> list[str]:
    raw = props.get("allowed_modes")
    if isinstance(raw, list) and raw:
        valid = [str(m).strip().lower() for m in raw if m in {"walking", "cycling", "motorized"}]
        if valid:
            return valid
    if road_class == "footpath":
        return ["walking"]
    if road_class == "track":
        return ["walking", "cycling"]
    return ["walking", "cycling", "motorized"]


def _geodesic_length_m(line: LineString) -> float:
    length = float(_WGS84_GEOD.geometry_length(line))
    return round(length, 3)


def _coords_valid_wgs84(line: LineString) -> bool:
    for coord in line.coords:
        lng, lat = coord[0], coord[1]
        if (
            not isinstance(lng, (int, float))
            or not isinstance(lat, (int, float))
            or math.isnan(lng)
            or math.isnan(lat)
            or lng < -180.0
            or lng > 180.0
            or lat < -90.0
            or lat > 90.0
        ):
            return False
    return True


def _strip_z_coords(line: LineString) -> LineString:
    return LineString([(float(c[0]), float(c[1])) for c in line.coords])


def ingest_road_geojson(
    session: Session,
    *,
    raw_bytes: bytes,
    organization_id: uuid.UUID | None,
    region_entity_id: uuid.UUID | None,
    dataset_code: str,
    name: str,
    source_name: str,
    source_type: str,
    license_info: str,
    publication_date: date | None,
    epistemic_classification: str,
    snap_tolerance_meters: float,
    is_synthetic: bool,
    actor_user_id: uuid.UUID | None,
    source_crs: str = "EPSG:4326",
) -> tuple[RoadNetworkDataset, NetworkTopologyReport]:
    """Validate, reproject if needed, snap junctions, build topology, and persist road dataset."""
    payload = json.loads(raw_bytes.decode("utf-8"))
    features = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(features, list):
        raise ValueError("GeoJSON payload must contain a 'features' list.")

    crs_transformer = (
        Transformer.from_crs(source_crs, "EPSG:4326", always_xy=True)
        if source_crs.upper() != "EPSG:4326"
        else None
    )

    latest_ver = (
        session.scalar(
            select(func.max(RoadNetworkDataset.version_number)).where(
                RoadNetworkDataset.organization_id == organization_id,
                RoadNetworkDataset.dataset_code == dataset_code,
            )
        )
        or 0
    )
    next_ver = int(latest_ver) + 1

    dataset = RoadNetworkDataset(
        organization_id=organization_id,
        region_entity_id=region_entity_id,
        dataset_code=dataset_code,
        name=name,
        version_number=next_ver,
        version_label=f"v{next_ver}",
        source_name=source_name,
        source_type=source_type,
        publication_date=publication_date,
        license_info=license_info,
        source_crs=source_crs,
        snap_tolerance_meters=snap_tolerance_meters,
        epistemic_classification=epistemic_classification,
        topology_status="pending",
        is_active=True,
        is_synthetic=is_synthetic,
        created_by=actor_user_id,
    )
    session.add(dataset)
    session.flush()

    rejections: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    duplicate_count = 0
    total_input_segments = 0

    # Snapping grid bucket in EPSG:7755 meters
    tol = max(1.0, float(snap_tolerance_meters))
    junction_buckets: dict[tuple[int, int], list[dict[str, Any]]] = {}
    all_junctions: list[dict[str, Any]] = []
    snapped_endpoints = 0

    def _get_or_snap_junction(lng: float, lat: float) -> dict[str, Any]:
        nonlocal snapped_endpoints
        mx, my = _TO_7755.transform(lng, lat)
        bx, by = int(math.floor(mx / tol)), int(math.floor(my / tol))
        best: dict[str, Any] | None = None
        best_dist = tol + 1e-6

        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for cand in junction_buckets.get((bx + dx, by + dy), []):
                    dist = math.hypot(mx - cand["mx"], my - cand["my"])
                    if dist <= tol and dist < best_dist:
                        best = cand
                        best_dist = dist

        if best is not None:
            best["snap_count"] += 1
            if best_dist > 1e-4:
                snapped_endpoints += 1
            return best

        jkey = f"J{len(all_junctions) + 1:06d}"
        node = {
            "id": uuid.uuid4(),
            "junction_key": jkey,
            "lng": lng,
            "lat": lat,
            "mx": mx,
            "my": my,
            "degree": 0,
            "snap_count": 1,
            "model": None,
        }
        junction_buckets.setdefault((bx, by), []).append(node)
        all_junctions.append(node)
        return node

    staged_segments: list[dict[str, Any]] = []

    for idx, feat in enumerate(features):
        if not isinstance(feat, dict) or feat.get("geometry") is None:
            total_input_segments += 1
            rejections.append(
                {"feature_index": idx, "reason_code": "MISSING_GEOM", "reason": "Empty geometry"}
            )
            continue

        props = feat.get("properties") if isinstance(feat.get("properties"), dict) else {}
        try:
            geom = shape(feat["geometry"])
            if crs_transformer is not None:
                geom = shapely_transform(crs_transformer.transform, geom)
        except Exception as exc:  # noqa: BLE001
            total_input_segments += 1
            rejections.append(
                {
                    "feature_index": idx,
                    "reason_code": "INVALID_GEOM",
                    "reason": f"Failed geometry parse/reprojection: {type(exc).__name__}",
                }
            )
            continue

        parts: list[LineString] = []
        if isinstance(geom, LineString):
            parts = [geom]
        elif isinstance(geom, MultiLineString):
            parts = [g for g in geom.geoms if isinstance(g, LineString)]
        else:
            total_input_segments += 1
            rejections.append(
                {
                    "feature_index": idx,
                    "reason_code": "UNSUPPORTED_GEOM_TYPE",
                    "reason": f"Expected LineString/MultiLineString, got {geom.geom_type}",
                }
            )
            continue

        for sub_idx, line in enumerate(parts):
            total_input_segments += 1
            clean_line = _strip_z_coords(line)
            if clean_line.is_empty or not clean_line.is_valid or len(clean_line.coords) < 2:
                rejections.append(
                    {
                        "feature_index": idx,
                        "sub_index": sub_idx,
                        "reason_code": "INVALID_LINESTRING",
                        "reason": "LineString invalid or fewer than 2 coordinates",
                    }
                )
                continue
            if not _coords_valid_wgs84(clean_line):
                rejections.append(
                    {
                        "feature_index": idx,
                        "sub_index": sub_idx,
                        "reason_code": "OUT_OF_BOUNDS_CRS",
                        "reason": "Coordinates outside valid WGS84 range",
                    }
                )
                continue

            length_m = _geodesic_length_m(clean_line)
            if length_m < 1.0:
                rejections.append(
                    {
                        "feature_index": idx,
                        "sub_index": sub_idx,
                        "reason_code": "ZERO_LENGTH_SEGMENT",
                        "reason": f"Segment length {length_m}m < 1.0m minimum",
                    }
                )
                continue

            geom_sig = hashlib.sha256(clean_line.wkb).hexdigest()
            if geom_sig in seen_hashes:
                duplicate_count += 1
                rejections.append(
                    {
                        "feature_index": idx,
                        "sub_index": sub_idx,
                        "reason_code": "DUPLICATE_SEGMENT",
                        "reason": "Exact duplicate LineString geometry skipped",
                    }
                )
                continue
            seen_hashes.add(geom_sig)

            coords = list(clean_line.coords)
            src_node = _get_or_snap_junction(coords[0][0], coords[0][1])
            tgt_node = _get_or_snap_junction(coords[-1][0], coords[-1][1])
            if src_node["id"] == tgt_node["id"]:
                rejections.append(
                    {
                        "feature_index": idx,
                        "sub_index": sub_idx,
                        "reason_code": "SELF_LOOP_SEGMENT",
                        "reason": "Endpoints collapse within snap tolerance without loop length",
                    }
                )
                continue

            # Update segment endpoint coordinates cleanly if snapped so geometry matches junctions
            if (coords[0][0], coords[0][1]) != (src_node["lng"], src_node["lat"]) or (
                coords[-1][0],
                coords[-1][1],
            ) != (tgt_node["lng"], tgt_node["lat"]):
                coords[0] = (src_node["lng"], src_node["lat"])
                coords[-1] = (tgt_node["lng"], tgt_node["lat"])
                clean_line = LineString(coords)
                length_m = _geodesic_length_m(clean_line)

            src_node["degree"] += 1
            tgt_node["degree"] += 1

            road_class = _normalize_road_class(props.get("road_class") or props.get("highway"))
            surface = _normalize_surface(props.get("surface_type") or props.get("surface"))
            cond = _normalize_condition(props.get("physical_condition") or props.get("condition"))
            one_way = _normalize_one_way(props.get("one_way") or props.get("oneway"))
            monsoon_passable = bool(props.get("monsoon_passable", surface != "earthen"))
            seasonal_restricted = bool(props.get("seasonal_restricted", not monsoon_passable))
            has_bridge = bool(
                props.get("has_bridge_or_culvert")
                or str(props.get("bridge") or "").lower() in {"yes", "true", "1"}
            )
            width_raw = props.get("width_m") or props.get("width")
            width_val: float | None = None
            if width_raw is not None:
                try:
                    w = float(width_raw)
                    if w > 0:
                        width_val = w
                except (TypeError, ValueError):
                    width_val = None

            ext_id = props.get("external_segment_id") or props.get("id") or props.get("osm_id")
            staged_segments.append(
                {
                    "external_segment_id": str(ext_id)[:120] if ext_id is not None else None,
                    "name": str(props.get("name"))[:200] if props.get("name") else None,
                    "road_class": road_class,
                    "surface_type": surface,
                    "physical_condition": cond,
                    "width_m": width_val,
                    "length_m": length_m,
                    "one_way": one_way,
                    "has_bridge_or_culvert": has_bridge,
                    "seasonal_restricted": seasonal_restricted,
                    "monsoon_passable": monsoon_passable,
                    "allowed_modes_json": _parse_allowed_modes(props, road_class),
                    "restrictions_json": (
                        props.get("restrictions")
                        if isinstance(props.get("restrictions"), dict)
                        else {}
                    ),
                    "src_node": src_node,
                    "tgt_node": tgt_node,
                    "line": clean_line,
                    "props": props,
                }
            )

    # Connected component discovery via BFS across undirected adjacency of staged segments
    adj: dict[uuid.UUID, list[uuid.UUID]] = {n["id"]: [] for n in all_junctions}
    for s in staged_segments:
        u = s["src_node"]["id"]
        v = s["tgt_node"]["id"]
        adj[u].append(v)
        adj[v].append(u)

    node_comp: dict[uuid.UUID, int] = {}
    comp_seg_counts: dict[int, int] = {}
    comp_idx = 0
    for n in all_junctions:
        nid = n["id"]
        if nid in node_comp:
            continue
        comp_idx += 1
        queue = [nid]
        node_comp[nid] = comp_idx
        while queue:
            cur = queue.pop()
            for nb in adj.get(cur, []):
                if nb not in node_comp:
                    node_comp[nb] = comp_idx
                    queue.append(nb)

    for s in staged_segments:
        cid = node_comp[s["src_node"]["id"]]
        comp_seg_counts[cid] = comp_seg_counts.get(cid, 0) + 1

    largest_comp_segs = max(comp_seg_counts.values()) if comp_seg_counts else 0
    isolated_segments = sum(
        cnt for cid, cnt in comp_seg_counts.items() if cnt == 1 and len(comp_seg_counts) > 1
    )

    # Persist RoadJunction rows
    for n in all_junctions:
        j_model = RoadJunction(
            id=n["id"],
            dataset_id=dataset.id,
            organization_id=organization_id,
            junction_key=n["junction_key"],
            geom=from_shape(Point(n["lng"], n["lat"]), srid=4326),
            component_id=node_comp.get(n["id"], 0),
            degree=n["degree"],
            is_isolated=comp_seg_counts.get(node_comp.get(n["id"], 0), 0) <= 1,
            snap_count=n["snap_count"],
        )
        session.add(j_model)
    session.flush()

    # Persist RoadSegment rows
    for s in staged_segments:
        cid = node_comp[s["src_node"]["id"]]
        is_isolated_seg = comp_seg_counts.get(cid, 0) <= 1 and len(comp_seg_counts) > 1
        seg = RoadSegment(
            dataset_id=dataset.id,
            organization_id=organization_id,
            external_segment_id=s["external_segment_id"],
            name=s["name"],
            road_class=s["road_class"],
            surface_type=s["surface_type"],
            physical_condition=s["physical_condition"],
            width_m=s["width_m"],
            length_m=s["length_m"],
            one_way=s["one_way"],
            has_bridge_or_culvert=s["has_bridge_or_culvert"],
            seasonal_restricted=s["seasonal_restricted"],
            monsoon_passable=s["monsoon_passable"],
            allowed_modes_json=s["allowed_modes_json"],
            restrictions_json=s["restrictions_json"],
            source_junction_id=s["src_node"]["id"],
            target_junction_id=s["tgt_node"]["id"],
            component_id=cid,
            source_name=source_name,
            source_license=license_info,
            epistemic_classification=epistemic_classification,
            is_valid_topology=True,
            validation_notes=(
                "Disconnected component segment" if is_isolated_seg else "Connected topology"
            ),
            geom=from_shape(s["line"], srid=4326),
            raw_properties_json=s["props"],
            is_synthetic=is_synthetic,
        )
        session.add(seg)

    valid_cnt = len(staged_segments)
    conn_ratio = round((largest_comp_segs / valid_cnt) * 100.0, 2) if valid_cnt > 0 else 0.0
    topology_diagnostics = summarize_topology_validation(
        [segment["line"] for segment in staged_segments]
    )
    crossing_diagnostics = topology_diagnostics["crossing_diagnostics"]
    if isinstance(crossing_diagnostics, dict):
        unnoded_count = int(crossing_diagnostics.get("unnoded_crossing_count", 0))
    else:
        unnoded_count = 0
    notes: list[str] = []
    if valid_cnt == 0:
        dataset.topology_status = "failed"
        notes.append("No valid road segments passed validation.")
    elif len(comp_seg_counts) > 1 or rejections:
        dataset.topology_status = "issues_detected"
        if len(comp_seg_counts) > 1:
            notes.append(
                f"Graph has {len(comp_seg_counts)} disconnected components; "
                f"{largest_comp_segs}/{valid_cnt} segments belong to largest connected graph."
            )
        if rejections:
            notes.append(
                f"{len(rejections)} invalid/duplicate segments rejected without silent repair."
            )
    else:
        dataset.topology_status = "validated"
        notes.append("All segments form a single connected routable topology.")
    if unnoded_count > 0:
        dataset.topology_status = "issues_detected"
        notes.append(
            f"{unnoded_count} likely unnoded crossing(s) detected. "
            "These require source/field review and are not silently repaired intersections."
        )

    report = NetworkTopologyReport(
        dataset_id=dataset.id,
        organization_id=organization_id,
        total_segments=total_input_segments,
        valid_segments=valid_cnt,
        rejected_segments=len(rejections),
        duplicate_segments=duplicate_count,
        snapped_endpoints=snapped_endpoints,
        junction_count=len(all_junctions),
        connected_components_count=len(comp_seg_counts),
        largest_component_segments=largest_comp_segs,
        isolated_segments_count=isolated_segments,
        connectivity_ratio_pct=conn_ratio,
        rejections_json=rejections[:200],
        notes_json=[
            *notes,
            (
                f"Road dataset {dataset.dataset_code} version {dataset.version_label}; "
                f"source={dataset.source_name}; CRS={dataset.source_crs}; "
                f"snap_tolerance_meters={dataset.snap_tolerance_meters}"
            ),
            f"Topology diagnostics={json.dumps(topology_diagnostics, sort_keys=True)}",
        ],
        generated_by=actor_user_id,
    )
    session.add(report)
    session.flush()
    return dataset, report
