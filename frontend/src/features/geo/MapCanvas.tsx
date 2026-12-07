import { AlertTriangle, Compass, Info, Layers, Maximize2 } from "lucide-react";
import maplibregl from "maplibre-gl";
import * as React from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { resolveBasemapConfig } from "@/features/geo/mapConfig";
import type { GeoJsonFeatureCollection } from "@/types/api";

export interface LayerVisibilityState {
  boundaries: boolean;
  centroids: boolean;
  labels: boolean;
  facilities?: boolean;
  roads?: boolean;
  serviceAreas?: boolean;
  routes?: boolean;
  gaps?: boolean;
  proposed?: boolean;
}

export interface MapCanvasProps {
  features: GeoJsonFeatureCollection | undefined;
  facilityFeatures?: GeoJsonFeatureCollection;
  roadFeatures?: GeoJsonFeatureCollection;
  serviceAreaFeatures?: GeoJsonFeatureCollection;
  routeFeatures?: GeoJsonFeatureCollection;
  gapFeatures?: GeoJsonFeatureCollection;
  proposedFeatures?: GeoJsonFeatureCollection;
  selectedEntityId: string | null;
  fitBbox: [number, number, number, number] | null;
  layers: LayerVisibilityState;
  onSelectFeatureId: (entityId: string) => void;
  onSelectFacilityId?: (facilityId: string) => void;
  onSelectProposedId?: (recommendationId: string) => void;
  onMapClickCoordinate?: (lng: number, lat: number) => void;
  onResetExtent?: () => void;
}

const INDIA_DEFAULT_CENTER: [number, number] = [78.9629, 21.5937];
const INDIA_DEFAULT_ZOOM = 4.1;
const SOURCE_ID = "gramlens-geo-entities";
const FACILITY_SOURCE_ID = "gramlens-facilities";
const ROADS_SOURCE_ID = "gramlens-roads";
const SERVICE_AREA_SOURCE_ID = "gramlens-service-areas";
const ROUTE_SOURCE_ID = "gramlens-routes";
const GAPS_SOURCE_ID = "gramlens-gaps";
const PROPOSED_SOURCE_ID = "gramlens-proposed-interventions";
const LAYER_FILL = "gramlens-boundaries-fill";
const LAYER_LINE = "gramlens-boundaries-line";
const LAYER_SELECTED = "gramlens-boundaries-selected";
const LAYER_POINTS = "gramlens-centroids-circle";
const LAYER_ROADS = "gramlens-roads-line";
const LAYER_SERVICE_AREA_FILL = "gramlens-service-areas-fill";
const LAYER_SERVICE_AREA_LINE = "gramlens-service-areas-line";
const LAYER_ROUTES = "gramlens-routes-line";
const LAYER_GAPS_FILL = "gramlens-gaps-fill";
const LAYER_GAPS_LINE = "gramlens-gaps-line";
const LAYER_GAPS_POINT = "gramlens-gaps-point";
const LAYER_PROPOSED_HALO = "gramlens-proposed-halo";
const LAYER_PROPOSED_POINT = "gramlens-proposed-point";
const LAYER_FACILITIES = "gramlens-facilities-circle";
const LAYER_LABELS = "gramlens-labels";

function ensureVectorLayers(
  map: maplibregl.Map,
  initialData: GeoJsonFeatureCollection,
  initialFacilities: GeoJsonFeatureCollection,
  initialRoads: GeoJsonFeatureCollection,
  initialServiceAreas: GeoJsonFeatureCollection,
  initialRoutes: GeoJsonFeatureCollection,
  initialGaps: GeoJsonFeatureCollection,
  initialProposed: GeoJsonFeatureCollection
): void {
  if (!map.getSource(SOURCE_ID)) {
    map.addSource(SOURCE_ID, {
      type: "geojson",
      data: initialData as unknown as GeoJSON.FeatureCollection,
    });
  }

  if (!map.getLayer(LAYER_FILL)) {
    map.addLayer({
      id: LAYER_FILL,
      type: "fill",
      source: SOURCE_ID,
      filter: ["in", ["geometry-type"], ["literal", ["Polygon", "MultiPolygon"]]],
      paint: {
        "fill-color": [
          "case",
          ["==", ["get", "is_synthetic"], true],
          "#d97706",
          "#0f766e",
        ],
        "fill-opacity": 0.22,
      },
    });
  }

  if (!map.getLayer(LAYER_LINE)) {
    map.addLayer({
      id: LAYER_LINE,
      type: "line",
      source: SOURCE_ID,
      filter: ["in", ["geometry-type"], ["literal", ["Polygon", "MultiPolygon"]]],
      paint: {
        "line-color": [
          "case",
          ["==", ["get", "is_synthetic"], true],
          "#b45309",
          "#0f766e",
        ],
        "line-width": 1.6,
      },
    });
  }

  if (!map.getLayer(LAYER_SELECTED)) {
    map.addLayer({
      id: LAYER_SELECTED,
      type: "line",
      source: SOURCE_ID,
      filter: ["==", ["get", "id"], ""],
      paint: {
        "line-color": "#0b1120",
        "line-width": 3,
      },
    });
  }

  if (!map.getLayer(LAYER_POINTS)) {
    map.addLayer({
      id: LAYER_POINTS,
      type: "circle",
      source: SOURCE_ID,
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-radius": 6,
        "circle-color": [
          "case",
          ["==", ["get", "is_synthetic"], true],
          "#d97706",
          "#2563eb",
        ],
        "circle-stroke-width": 1.5,
        "circle-stroke-color": "#ffffff",
      },
    });
  }

  if (!map.getSource(SERVICE_AREA_SOURCE_ID)) {
    map.addSource(SERVICE_AREA_SOURCE_ID, {
      type: "geojson",
      data: initialServiceAreas as unknown as GeoJSON.FeatureCollection,
    });
  }

  if (!map.getLayer(LAYER_SERVICE_AREA_FILL)) {
    map.addLayer({
      id: LAYER_SERVICE_AREA_FILL,
      type: "fill",
      source: SERVICE_AREA_SOURCE_ID,
      paint: {
        "fill-color": "#0ea5e9",
        "fill-opacity": 0.18,
      },
    });
  }

  if (!map.getLayer(LAYER_SERVICE_AREA_LINE)) {
    map.addLayer({
      id: LAYER_SERVICE_AREA_LINE,
      type: "line",
      source: SERVICE_AREA_SOURCE_ID,
      paint: {
        "line-color": "#0284c7",
        "line-width": 1.5,
      },
    });
  }

  if (!map.getSource(ROADS_SOURCE_ID)) {
    map.addSource(ROADS_SOURCE_ID, {
      type: "geojson",
      data: initialRoads as unknown as GeoJSON.FeatureCollection,
    });
  }

  if (!map.getLayer(LAYER_ROADS)) {
    map.addLayer({
      id: LAYER_ROADS,
      type: "line",
      source: ROADS_SOURCE_ID,
      paint: {
        "line-color": [
          "case",
          ["==", ["get", "monsoon_passable"], false],
          "#ea580c",
          "#475569",
        ],
        "line-width": 2,
      },
    });
  }

  if (!map.getSource(ROUTE_SOURCE_ID)) {
    map.addSource(ROUTE_SOURCE_ID, {
      type: "geojson",
      data: initialRoutes as unknown as GeoJSON.FeatureCollection,
    });
  }

  if (!map.getLayer(LAYER_ROUTES)) {
    map.addLayer({
      id: LAYER_ROUTES,
      type: "line",
      source: ROUTE_SOURCE_ID,
      paint: {
        "line-color": "#7c3aed",
        "line-width": 3.5,
      },
    });
  }

  if (!map.getLayer(LAYER_LABELS)) {
    map.addLayer({
      id: LAYER_LABELS,
      type: "symbol",
      source: SOURCE_ID,
      layout: {
        "text-field": ["coalesce", ["get", "official_name"], ""],
        "text-size": 11,
        "text-anchor": "center",
        "text-allow-overlap": false,
      },
      paint: {
        "text-color": "#0f172a",
        "text-halo-color": "#ffffff",
        "text-halo-width": 1.2,
      },
    });
  }

  if (!map.getSource(FACILITY_SOURCE_ID)) {
    map.addSource(FACILITY_SOURCE_ID, {
      type: "geojson",
      data: initialFacilities as unknown as GeoJSON.FeatureCollection,
    });
  }

  if (!map.getLayer(LAYER_FACILITIES)) {
    map.addLayer({
      id: LAYER_FACILITIES,
      type: "circle",
      source: FACILITY_SOURCE_ID,
      paint: {
        "circle-radius": 6.5,
        "circle-color": [
          "match",
          ["get", "operational_status"],
          "operational",
          "#10b981",
          "partially_operational",
          "#f59e0b",
          "temporarily_non_operational",
          "#ef4444",
          "permanently_closed",
          "#dc2626",
          "under_construction",
          "#0ea5e9",
          "#6366f1",
        ],
        "circle-stroke-width": 2,
        "circle-stroke-color": "#ffffff",
      },
    });
  }

  if (!map.getSource(GAPS_SOURCE_ID)) {
    map.addSource(GAPS_SOURCE_ID, {
      type: "geojson",
      data: initialGaps as unknown as GeoJSON.FeatureCollection,
    });
  }

  if (!map.getLayer(LAYER_GAPS_FILL)) {
    map.addLayer({
      id: LAYER_GAPS_FILL,
      type: "fill",
      source: GAPS_SOURCE_ID,
      filter: ["in", ["geometry-type"], ["literal", ["Polygon", "MultiPolygon"]]],
      paint: {
        "fill-color": [
          "match",
          ["get", "severity_band"],
          "critical",
          "#dc2626",
          "high",
          "#ea580c",
          "moderate",
          "#f59e0b",
          "low",
          "#3b82f6",
          "none",
          "#10b981",
          "#94a3b8",
        ],
        "fill-opacity": 0.35,
      },
    });
  }

  if (!map.getLayer(LAYER_GAPS_LINE)) {
    map.addLayer({
      id: LAYER_GAPS_LINE,
      type: "line",
      source: GAPS_SOURCE_ID,
      filter: ["in", ["geometry-type"], ["literal", ["Polygon", "MultiPolygon"]]],
      paint: {
        "line-color": "#334155",
        "line-width": 1.4,
      },
    });
  }

  if (!map.getLayer(LAYER_GAPS_POINT)) {
    map.addLayer({
      id: LAYER_GAPS_POINT,
      type: "circle",
      source: GAPS_SOURCE_ID,
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-radius": 7,
        "circle-color": [
          "match",
          ["get", "severity_band"],
          "critical",
          "#dc2626",
          "high",
          "#ea580c",
          "moderate",
          "#f59e0b",
          "low",
          "#3b82f6",
          "none",
          "#10b981",
          "#94a3b8",
        ],
        "circle-stroke-width": 1.8,
        "circle-stroke-color": "#ffffff",
      },
    });
  }

  if (!map.getSource(PROPOSED_SOURCE_ID)) {
    map.addSource(PROPOSED_SOURCE_ID, {
      type: "geojson",
      data: initialProposed as unknown as GeoJSON.FeatureCollection,
    });
  }

  if (!map.getLayer(LAYER_PROPOSED_HALO)) {
    map.addLayer({
      id: LAYER_PROPOSED_HALO,
      type: "circle",
      source: PROPOSED_SOURCE_ID,
      paint: {
        "circle-radius": 13,
        "circle-color": "#6366f1",
        "circle-opacity": 0.2,
        "circle-stroke-width": 1.5,
        "circle-stroke-color": "#4f46e5",
      },
    });
  }

  if (!map.getLayer(LAYER_PROPOSED_POINT)) {
    map.addLayer({
      id: LAYER_PROPOSED_POINT,
      type: "circle",
      source: PROPOSED_SOURCE_ID,
      paint: {
        "circle-radius": 7,
        "circle-color": "#4f46e5",
        "circle-stroke-width": 2.2,
        "circle-stroke-color": "#f59e0b",
      },
    });
  }
}

export function MapCanvas({
  features,
  facilityFeatures,
  roadFeatures,
  serviceAreaFeatures,
  routeFeatures,
  gapFeatures,
  proposedFeatures,
  selectedEntityId,
  fitBbox,
  layers,
  onSelectFeatureId,
  onSelectFacilityId,
  onSelectProposedId,
  onMapClickCoordinate,
  onResetExtent,
}: MapCanvasProps) {
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const mapRef = React.useRef<maplibregl.Map | null>(null);
  const [mapReady, setMapReady] = React.useState(false);
  const [mapError, setMapError] = React.useState<string | null>(null);
  const [viewport, setViewport] = React.useState({
    lng: INDIA_DEFAULT_CENTER[0],
    lat: INDIA_DEFAULT_CENTER[1],
    zoom: INDIA_DEFAULT_ZOOM,
  });

  const basemapConfig = React.useMemo(() => resolveBasemapConfig(), []);
  const latestFeaturesRef = React.useRef<GeoJsonFeatureCollection>(
    features ?? { type: "FeatureCollection", features: [], metadata: {} }
  );
  latestFeaturesRef.current =
    features ?? { type: "FeatureCollection", features: [], metadata: {} };
  const latestFacilitiesRef = React.useRef<GeoJsonFeatureCollection>(
    facilityFeatures ?? { type: "FeatureCollection", features: [], metadata: {} }
  );
  latestFacilitiesRef.current =
    facilityFeatures ?? { type: "FeatureCollection", features: [], metadata: {} };
  const latestRoadsRef = React.useRef<GeoJsonFeatureCollection>(
    roadFeatures ?? { type: "FeatureCollection", features: [], metadata: {} }
  );
  latestRoadsRef.current =
    roadFeatures ?? { type: "FeatureCollection", features: [], metadata: {} };
  const latestServiceAreasRef = React.useRef<GeoJsonFeatureCollection>(
    serviceAreaFeatures ?? { type: "FeatureCollection", features: [], metadata: {} }
  );
  latestServiceAreasRef.current =
    serviceAreaFeatures ?? { type: "FeatureCollection", features: [], metadata: {} };
  const latestRoutesRef = React.useRef<GeoJsonFeatureCollection>(
    routeFeatures ?? { type: "FeatureCollection", features: [], metadata: {} }
  );
  latestRoutesRef.current =
    routeFeatures ?? { type: "FeatureCollection", features: [], metadata: {} };
  const latestGapsRef = React.useRef<GeoJsonFeatureCollection>(
    gapFeatures ?? { type: "FeatureCollection", features: [], metadata: {} }
  );
  latestGapsRef.current =
    gapFeatures ?? { type: "FeatureCollection", features: [], metadata: {} };
  const latestProposedRef = React.useRef<GeoJsonFeatureCollection>(
    proposedFeatures ?? { type: "FeatureCollection", features: [], metadata: {} }
  );
  latestProposedRef.current =
    proposedFeatures ?? { type: "FeatureCollection", features: [], metadata: {} };

  const selectCallbackRef = React.useRef(onSelectFeatureId);
  selectCallbackRef.current = onSelectFeatureId;
  const selectFacilityCallbackRef = React.useRef(onSelectFacilityId);
  selectFacilityCallbackRef.current = onSelectFacilityId;
  const selectProposedCallbackRef = React.useRef(onSelectProposedId);
  selectProposedCallbackRef.current = onSelectProposedId;
  const clickCoordCallbackRef = React.useRef(onMapClickCoordinate);
  clickCoordCallbackRef.current = onMapClickCoordinate;

  React.useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let map: maplibregl.Map;
    try {
      map = new maplibregl.Map({
        container,
        style: basemapConfig.style,
        center: INDIA_DEFAULT_CENTER,
        zoom: INDIA_DEFAULT_ZOOM,
        attributionControl: false,
      });
    } catch (err) {
      setMapError(
        err instanceof Error
          ? `MapLibre initialization unavailable: ${err.message}`
          : "MapLibre WebGL canvas unavailable in this browser environment."
      );
      return;
    }

    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 110, unit: "metric" }), "bottom-left");
    map.addControl(
      new maplibregl.AttributionControl({
        compact: true,
        customAttribution: basemapConfig.attribution,
      }),
      "bottom-right"
    );

    const handleLoad = () => {
      try {
        ensureVectorLayers(
          map,
          latestFeaturesRef.current,
          latestFacilitiesRef.current,
          latestRoadsRef.current,
          latestServiceAreasRef.current,
          latestRoutesRef.current,
          latestGapsRef.current,
          latestProposedRef.current
        );
        setMapReady(true);
      } catch (err) {
        setMapError(err instanceof Error ? err.message : "Failed to initialize vector layers.");
      }
    };

    const handleStyleLoad = () => {
      if (map.isStyleLoaded()) {
        ensureVectorLayers(
          map,
          latestFeaturesRef.current,
          latestFacilitiesRef.current,
          latestRoadsRef.current,
          latestServiceAreasRef.current,
          latestRoutesRef.current,
          latestGapsRef.current,
          latestProposedRef.current
        );
      }
    };

    const handleMove = () => {
      const center = map.getCenter();
      setViewport({
        lng: Number(center.lng.toFixed(4)),
        lat: Number(center.lat.toFixed(4)),
        zoom: Number(map.getZoom().toFixed(2)),
      });
    };

    const handleClick = (ev: maplibregl.MapMouseEvent) => {
      if (map.getLayer(LAYER_PROPOSED_POINT) && selectProposedCallbackRef.current) {
        const propHits = map.queryRenderedFeatures(ev.point, { layers: [LAYER_PROPOSED_POINT] });
        const propId = propHits[0]?.properties?.id;
        if (typeof propId === "string" && propId) {
          selectProposedCallbackRef.current(propId);
          return;
        }
      }
      if (map.getLayer(LAYER_FACILITIES) && selectFacilityCallbackRef.current) {
        const facHits = map.queryRenderedFeatures(ev.point, { layers: [LAYER_FACILITIES] });
        const facId = facHits[0]?.properties?.id;
        if (typeof facId === "string" && facId) {
          selectFacilityCallbackRef.current(facId);
          return;
        }
      }
      const clickableLayers = [
        LAYER_GAPS_POINT,
        LAYER_GAPS_FILL,
        LAYER_POINTS,
        LAYER_FILL,
      ].filter((id) => Boolean(map.getLayer(id)));
      const hits = clickableLayers.length
        ? map.queryRenderedFeatures(ev.point, { layers: clickableLayers })
        : [];
      const topId = hits[0]?.properties?.id;
      if (typeof topId === "string" && topId) {
        selectCallbackRef.current(topId);
      }
      if (clickCoordCallbackRef.current) {
        clickCoordCallbackRef.current(ev.lngLat.lng, ev.lngLat.lat);
      }
    };

    const handleError = (ev: { error?: { message?: string } }) => {
      if (basemapConfig.configured && ev?.error?.message) {
        setMapError(`Basemap/Map warning: ${ev.error.message}`);
      }
    };

    map.on("load", handleLoad);
    map.on("styledata", handleStyleLoad);
    map.on("moveend", handleMove);
    map.on("click", handleClick);
    map.on("error", handleError);

    return () => {
      map.off("load", handleLoad);
      map.off("styledata", handleStyleLoad);
      map.off("moveend", handleMove);
      map.off("click", handleClick);
      map.off("error", handleError);
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
  }, [basemapConfig]);

  // Update GeoJSON data efficiently without re-creating map
  React.useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const src = map.getSource(SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (src) {
      src.setData(latestFeaturesRef.current as unknown as GeoJSON.FeatureCollection);
    }
    const facSrc = map.getSource(FACILITY_SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (facSrc) {
      facSrc.setData(latestFacilitiesRef.current as unknown as GeoJSON.FeatureCollection);
    }
    const roadSrc = map.getSource(ROADS_SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (roadSrc) {
      roadSrc.setData(latestRoadsRef.current as unknown as GeoJSON.FeatureCollection);
    }
    const saSrc = map.getSource(SERVICE_AREA_SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (saSrc) {
      saSrc.setData(latestServiceAreasRef.current as unknown as GeoJSON.FeatureCollection);
    }
    const rtSrc = map.getSource(ROUTE_SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (rtSrc) {
      rtSrc.setData(latestRoutesRef.current as unknown as GeoJSON.FeatureCollection);
    }
    const gapSrc = map.getSource(GAPS_SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (gapSrc) {
      gapSrc.setData(latestGapsRef.current as unknown as GeoJSON.FeatureCollection);
    }
    const propSrc = map.getSource(PROPOSED_SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (propSrc) {
      propSrc.setData(latestProposedRef.current as unknown as GeoJSON.FeatureCollection);
    }
  }, [
    features,
    facilityFeatures,
    roadFeatures,
    serviceAreaFeatures,
    routeFeatures,
    gapFeatures,
    proposedFeatures,
    mapReady,
  ]);

  // Update selection highlight & layer visibility cleanly
  React.useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    if (map.getLayer(LAYER_SELECTED)) {
      map.setFilter(LAYER_SELECTED, ["==", ["get", "id"], selectedEntityId ?? ""]);
    }
    const setVis = (layerId: string, visible: boolean) => {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", visible ? "visible" : "none");
      }
    };
    setVis(LAYER_FILL, layers.boundaries);
    setVis(LAYER_LINE, layers.boundaries);
    setVis(LAYER_SELECTED, layers.boundaries);
    setVis(LAYER_POINTS, layers.centroids);
    setVis(LAYER_LABELS, layers.labels);
    setVis(LAYER_FACILITIES, layers.facilities ?? true);
    setVis(LAYER_ROADS, layers.roads ?? true);
    setVis(LAYER_SERVICE_AREA_FILL, layers.serviceAreas ?? true);
    setVis(LAYER_SERVICE_AREA_LINE, layers.serviceAreas ?? true);
    setVis(LAYER_ROUTES, layers.routes ?? true);
    setVis(LAYER_GAPS_FILL, layers.gaps ?? true);
    setVis(LAYER_GAPS_LINE, layers.gaps ?? true);
    setVis(LAYER_GAPS_POINT, layers.gaps ?? true);
    setVis(LAYER_PROPOSED_HALO, layers.proposed ?? true);
    setVis(LAYER_PROPOSED_POINT, layers.proposed ?? true);
  }, [selectedEntityId, layers, mapReady]);

  // Fit bounds smoothly when requested
  React.useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !fitBbox) return;
    const [minx, miny, maxx, maxy] = fitBbox;
    if (minx === maxx && miny === maxy) {
      map.flyTo({ center: [minx, miny], zoom: 11, duration: 500 });
    } else {
      map.fitBounds(
        [
          [minx, miny],
          [maxx, maxy],
        ],
        { padding: 48, maxZoom: 13, duration: 500 }
      );
    }
  }, [fitBbox, mapReady]);

  return (
    <div className="relative h-[440px] w-full overflow-hidden rounded-lg border border-border bg-muted/40 lg:h-[580px]">
      <div
        ref={containerRef}
        data-testid="gramlens-map-container"
        aria-label="GramLens Interactive Geographic Map"
        className="h-full w-full"
      />

      {/* Floating top-left basemap / status bar */}
      <div className="pointer-events-none absolute left-3 top-3 flex max-w-[calc(100%-5rem)] flex-col gap-1.5">
        <div className="pointer-events-auto inline-flex flex-wrap items-center gap-1.5 rounded-md border border-border bg-card/90 px-2.5 py-1.5 text-[11px] shadow-sm backdrop-blur-md">
          <Layers className="h-3.5 w-3.5 text-primary" />
          <span className="font-medium text-foreground">{basemapConfig.providerLabel}</span>
          {onResetExtent ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="ml-1 h-5 px-1.5 text-[10px]"
              onClick={() => {
                if (mapRef.current) {
                  mapRef.current.flyTo({
                    center: INDIA_DEFAULT_CENTER,
                    zoom: INDIA_DEFAULT_ZOOM,
                    duration: 450,
                  });
                }
                onResetExtent();
              }}
            >
              <Maximize2 className="h-3 w-3" />
              India Extent
            </Button>
          ) : null}
        </div>

        {basemapConfig.notice ? (
          <div className="pointer-events-auto flex items-start gap-1.5 rounded-md border border-amber-200 bg-amber-50/95 px-2.5 py-1.5 text-[11px] text-amber-900 shadow-sm backdrop-blur-md dark:border-amber-900/60 dark:bg-amber-950/90 dark:text-amber-100">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{basemapConfig.notice}</span>
          </div>
        ) : null}

        {mapError ? (
          <div
            role="alert"
            className="pointer-events-auto flex items-start gap-1.5 rounded-md border border-red-200 bg-red-50/95 px-2.5 py-1.5 text-[11px] text-red-900 shadow-sm"
          >
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{mapError}</span>
          </div>
        ) : null}
      </div>

      {/* Floating bottom-left legend & coordinate readout */}
      <div className="pointer-events-none absolute bottom-9 left-3 hidden flex-col gap-1.5 sm:flex">
        <div className="pointer-events-auto flex items-center gap-3 rounded-md border border-border bg-card/90 px-2.5 py-1.5 text-[11px] shadow-sm backdrop-blur-md">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm border border-[#0f766e] bg-[#0f766e]/25" />
            Official Boundary
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm border border-amber-700 bg-amber-500/30" />
            Synthetic Fixture
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-blue-600" />
            Centroid Only
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full border border-white bg-emerald-500" />
            Facility
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full border-2 border-amber-500 bg-indigo-600" />
            Proposed / Simulated
          </span>
          <Badge variant="outline" className="tabular-nums-mono ml-1 text-[10px]">
            <Compass className="mr-1 h-2.5 w-2.5" />
            {viewport.lat.toFixed(3)}, {viewport.lng.toFixed(3)} · z{viewport.zoom.toFixed(1)}
          </Badge>
        </div>
      </div>
    </div>
  );
}
