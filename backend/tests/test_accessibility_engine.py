"""Pure unit tests for Phase 6 geodesic distances, speed models, Dijkstra, and E2SFCA."""

import uuid
from types import SimpleNamespace

from app.modules.accessibility.methodology_seed import DEFAULT_ACCESSIBILITY_METHODOLOGY
from app.modules.accessibility.routing_engine import (
    build_explainability_payload,
    build_road_graph,
    build_service_area_polygon,
    compute_segment_speed_kmh,
    decay_weight,
    geodesic_distance_m,
)


def test_geodesic_distance_and_mode_season_speed_assumptions() -> None:
    d = geodesic_distance_m(78.02, 20.02, 78.035, 20.035)
    assert 2200.0 < d < 2400.0

    modes_cfg = DEFAULT_ACCESSIBILITY_METHODOLOGY["travel_modes_json"]
    dry_paved = compute_segment_speed_kmh(
        travel_mode="motorized",
        season_mode="dry",
        road_class="mdr",
        surface_type="paved",
        physical_condition="good",
        monsoon_passable=True,
        allowed_modes=["walking", "cycling", "motorized"],
        travel_modes_config=modes_cfg,
    )
    monsoon_paved = compute_segment_speed_kmh(
        travel_mode="motorized",
        season_mode="monsoon",
        road_class="mdr",
        surface_type="paved",
        physical_condition="good",
        monsoon_passable=True,
        allowed_modes=["walking", "cycling", "motorized"],
        travel_modes_config=modes_cfg,
    )
    assert dry_paved is not None and monsoon_paved is not None
    assert dry_paved > monsoon_paved

    # Seasonal track closed to motorized vehicles during monsoon
    monsoon_blocked = compute_segment_speed_kmh(
        travel_mode="motorized",
        season_mode="monsoon",
        road_class="track",
        surface_type="earthen",
        physical_condition="poor",
        monsoon_passable=False,
        allowed_modes=["walking", "cycling", "motorized"],
        travel_modes_config=modes_cfg,
    )
    assert monsoon_blocked is None


def test_shortest_path_disconnected_components_and_service_area_polygon() -> None:
    j1, j2, j3, j4 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    junctions = [SimpleNamespace(id=j) for j in (j1, j2, j3, j4)]
    j_xy = {
        j1: (78.02, 20.02),
        j2: (78.035, 20.035),
        j3: (78.042, 20.042),
        j4: (78.15, 20.15),
    }

    s1, s2, s3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    segments = [
        SimpleNamespace(
            id=s1,
            source_junction_id=j1,
            target_junction_id=j2,
            length_m=2280.0,
            road_class="mdr",
            surface_type="paved",
            physical_condition="good",
            monsoon_passable=True,
            one_way="bidirectional",
            allowed_modes_json=["walking", "cycling", "motorized"],
            is_valid_topology=True,
        ),
        SimpleNamespace(
            id=s2,
            source_junction_id=j2,
            target_junction_id=j3,
            length_m=1060.0,
            road_class="vr",
            surface_type="gravel",
            physical_condition="fair",
            monsoon_passable=True,
            one_way="forward",
            allowed_modes_json=["walking", "cycling", "motorized"],
            is_valid_topology=True,
        ),
        SimpleNamespace(
            id=s3,
            source_junction_id=j4,
            target_junction_id=j4,
            length_m=500.0,
            road_class="vr",
            surface_type="unpaved",
            physical_condition="poor",
            monsoon_passable=True,
            one_way="bidirectional",
            allowed_modes_json=["walking", "cycling", "motorized"],
            is_valid_topology=True,
        ),
    ]
    seg_coords = {
        s1: [j_xy[j1], j_xy[j2]],
        s2: [j_xy[j2], j_xy[j3]],
        s3: [j_xy[j4], (78.16, 20.16)],
    }

    graph = build_road_graph(
        junctions=junctions,
        segments=segments,
        junction_xy_lookup=j_xy,
        segment_coords_lookup=seg_coords,
        travel_mode="motorized",
        season_mode="dry",
        travel_modes_config=DEFAULT_ACCESSIBILITY_METHODOLOGY["travel_modes_json"],
    )

    # Forward path j1 -> j3 succeeds; reverse j3 -> j2 blocked by one_way="forward"; j1 -> j4 None
    fwd = graph.shortest_path(j1, j3)
    assert fwd is not None
    dist_m, t_min, geom = fwd
    assert dist_m == 3340.0
    assert t_min > 0
    assert geom is not None
    assert graph.shortest_path(j3, j2) is None
    assert graph.shortest_path(j1, j4) is None

    mp, area_km2, reach = build_service_area_polygon(
        graph=graph,
        facility_lng=78.02,
        facility_lat=20.02,
        facility_junction_id=j1,
        threshold_minutes=30.0,
    )
    assert mp is not None
    assert area_km2 is not None and area_km2 > 0
    assert j2 in reach and j3 in reach


def test_e2sfca_decay_and_explainability_16_points() -> None:
    bands = DEFAULT_ACCESSIBILITY_METHODOLOGY["e2sfca_config_json"]["decay_bands"]
    assert decay_weight(5.0, 30.0, bands) == 1.0
    assert decay_weight(15.0, 30.0, bands) == 0.68
    assert decay_weight(25.0, 30.0, bands) == 0.22
    assert decay_weight(35.0, 30.0, bands) == 0.0

    exp = build_explainability_payload(
        origin_village_id="v1",
        origin_village_name="Village East",
        destination_facility_id="f1",
        destination_facility_name="PHC Alpha",
        facility_category_code="healthcare",
        network_dataset_code="khordha_roads",
        network_dataset_version="v1",
        network_calculation_method="pgrouting_aligned_dijkstra_time_weighted",
        travel_mode="motorized",
        season_mode="dry",
        straight_line_distance_m=1500.0,
        network_distance_m=2100.0,
        estimated_travel_time_min=6.3,
        assumed_speed_kmh=20.0,
        population_reference_year=2024,
        facility_capacity_summary={"metrics": {"beds": 6}},
        calculated_at_iso="2026-12-04T00:00:00Z",
        methodology_version_code="v1.0-phase6",
        source_provenance=["OSM", "Facility Registry"],
        confidence_score=0.8,
        confidence_tier="high",
        limitations=[],
    )
    assert "1_origin_location" in exp
    assert "16_known_limitations" in exp
    assert len([k for k in exp if k[0].isdigit()]) == 16
