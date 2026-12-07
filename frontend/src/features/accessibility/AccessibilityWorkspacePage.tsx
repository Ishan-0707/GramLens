import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Compass,
  FileUp,
  Layers,
  MapPin,
  Network,
  Play,
  RefreshCw,
  Route,
  Sliders,
} from "lucide-react";
import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { IntelligenceBadge } from "@/components/shared/IntelligenceBadge";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { MapCanvas, type LayerVisibilityState } from "@/features/geo/MapCanvas";
import { toast } from "@/hooks/useToast";
import { formatUtcTimestamp } from "@/lib/utils";
import { accessibilityService } from "@/services/accessibilityService";
import { ApiClientError } from "@/services/apiClient";
import { geoService } from "@/services/geoService";
import { infraService } from "@/services/infraService";
import type {
  AccessibilityRunResponse,
  AccessibilityState,
  GeoJsonFeatureCollection,
  RouteCalculationResponse,
  SeasonMode,
  TravelMode,
} from "@/types/api";

type AccessibilityTab = "overview" | "map" | "villages" | "facilities" | "route" | "methodology";

function stateBadgeClass(state: AccessibilityState | string): string {
  switch (state) {
    case "calculated":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "outdated_input":
      return "border-amber-200 bg-amber-50 text-amber-800";
    case "disconnected":
      return "border-rose-200 bg-rose-50 text-rose-800";
    case "unverified_network":
      return "border-sky-200 bg-sky-50 text-sky-800";
    default:
      return "border-slate-200 bg-slate-100 text-slate-700";
  }
}

export function AccessibilityWorkspacePage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();

  const canAnalyze = hasPermission("accessibility:analyze");
  const canManageNetworks = hasPermission("accessibility:network:manage");
  const canManageMethodology = hasPermission("accessibility:methodology:manage");

  const [activeTab, setActiveTab] = React.useState<AccessibilityTab>("overview");
  const [includeSynthetic, setIncludeSynthetic] = React.useState<boolean>(true);
  const [selectedDatasetId, setSelectedDatasetId] = React.useState<string>("");
  const [selectedCategory, setSelectedCategory] = React.useState<string>("healthcare");
  const [travelMode, setTravelMode] = React.useState<TravelMode>("motorized");
  const [seasonMode, setSeasonMode] = React.useState<SeasonMode>("dry");
  const [thresholdMinutes, setThresholdMinutes] = React.useState<string>("30");
  const [methodologyCode, setMethodologyCode] = React.useState<string>("v1.0-phase6");

  const [activeRun, setActiveRun] = React.useState<AccessibilityRunResponse | null>(null);
  const [runningAnalysis, setRunningAnalysis] = React.useState<boolean>(false);

  // Route calculator state
  const [selectedVillageId, setSelectedVillageId] = React.useState<string>("");
  const [selectedDestFacilityId, setSelectedDestFacilityId] = React.useState<string>("");
  const [routeResult, setRouteResult] = React.useState<RouteCalculationResponse | null>(null);
  const [calculatingRoute, setCalculatingRoute] = React.useState<boolean>(false);
  const [expandedExplainId, setExpandedExplainId] = React.useState<string | null>(null);

  // Map layers
  const [layers, setLayers] = React.useState<LayerVisibilityState>({
    boundaries: true,
    centroids: true,
    labels: true,
    facilities: true,
    roads: true,
    serviceAreas: true,
    routes: true,
  });

  // Road upload form state
  const [roadFile, setRoadFile] = React.useState<File | null>(null);
  const [roadDatasetCode, setRoadDatasetCode] = React.useState<string>("");
  const [roadDatasetName, setRoadDatasetName] = React.useState<string>("");
  const [roadSourceName, setRoadSourceName] = React.useState<string>("OpenStreetMap Extract");
  const [roadSourceType, setRoadSourceType] = React.useState<string>("osm");
  const [roadSnapTol, setRoadSnapTol] = React.useState<string>("25");
  const [roadIsSynthetic, setRoadIsSynthetic] = React.useState<boolean>(false);
  const [uploadingRoads, setUploadingRoads] = React.useState<boolean>(false);

  // Methodology create form state
  const [newMethCode, setNewMethCode] = React.useState<string>("");
  const [newMethName, setNewMethName] = React.useState<string>("");
  const [newMethDesc, setNewMethDesc] = React.useState<string>("");

  const dashboardQuery = useQuery({
    queryKey: ["accessibility", "dashboard", includeSynthetic],
    queryFn: () => accessibilityService.getDashboardSummary(includeSynthetic),
  });

  const datasetsQuery = useQuery({
    queryKey: ["accessibility", "datasets", includeSynthetic],
    queryFn: () => accessibilityService.listRoadDatasets(includeSynthetic),
  });

  const methodologyQuery = useQuery({
    queryKey: ["accessibility", "methodology"],
    queryFn: () => accessibilityService.listMethodologyVersions(),
  });

  const villagesQuery = useQuery({
    queryKey: ["accessibility", "villages", includeSynthetic],
    queryFn: () =>
      geoService.searchEntities({ adminLevel: "village", includeSynthetic, pageSize: 100 }),
  });

  const facilitiesQuery = useQuery({
    queryKey: ["accessibility", "facilities", includeSynthetic],
    queryFn: () => infraService.listFacilities({ includeSynthetic, pageSize: 100 }),
  });

  const geoFeaturesQuery = useQuery({
    queryKey: ["accessibility", "geo-features", includeSynthetic],
    queryFn: () => geoService.getFeatures({ includeSynthetic, simplified: true, limit: 300 }),
  });

  const facilityFeaturesQuery = useQuery({
    queryKey: ["accessibility", "facility-features", includeSynthetic],
    queryFn: () => infraService.getFeatures({ includeSynthetic, limit: 300 }),
  });

  const roadFeaturesQuery = useQuery({
    queryKey: ["accessibility", "road-features", selectedDatasetId, includeSynthetic],
    queryFn: () =>
      accessibilityService.getNetworkFeatures(selectedDatasetId || undefined, includeSynthetic),
  });

  const latestRunDetailQuery = useQuery({
    queryKey: ["accessibility", "run-detail", dashboardQuery.data?.latest_run_id],
    queryFn: () =>
      accessibilityService.getRunDetail(dashboardQuery.data?.latest_run_id as string),
    enabled: Boolean(dashboardQuery.data?.latest_run_id) && activeRun === null,
  });

  const villageHistoryQuery = useQuery({
    queryKey: ["accessibility", "village-history", selectedVillageId],
    queryFn: () => accessibilityService.getVillageHistory(selectedVillageId),
    enabled: Boolean(selectedVillageId),
  });

  const datasets = React.useMemo(() => datasetsQuery.data ?? [], [datasetsQuery.data]);
  const villages = React.useMemo(() => villagesQuery.data?.items ?? [], [villagesQuery.data]);
  const facilities = React.useMemo(() => facilitiesQuery.data?.items ?? [], [facilitiesQuery.data]);
  const methodologies = React.useMemo(() => methodologyQuery.data ?? [], [methodologyQuery.data]);

  const effectiveRun = activeRun ?? latestRunDetailQuery.data ?? null;

  React.useEffect(() => {
    if (!selectedDatasetId && datasets.length > 0) {
      setSelectedDatasetId(datasets[0].id);
    }
  }, [datasets, selectedDatasetId]);

  React.useEffect(() => {
    if (!selectedVillageId && villages.length > 0) {
      setSelectedVillageId(villages[0].id);
    }
  }, [villages, selectedVillageId]);

  const serviceAreaCollection: GeoJsonFeatureCollection = React.useMemo(() => {
    const features = (effectiveRun?.service_areas ?? [])
      .filter((sa) => sa.service_area_geojson !== null)
      .map((sa) => ({
        type: "Feature" as const,
        id: sa.id,
        geometry: sa.service_area_geojson as never,
        properties: {
          id: sa.id,
          facility_name: sa.facility_name,
          threshold_minutes: sa.threshold_minutes,
        },
      }));
    return { type: "FeatureCollection", features, metadata: {} };
  }, [effectiveRun]);

  const routeCollection: GeoJsonFeatureCollection = React.useMemo(() => {
    const feats: GeoJsonFeatureCollection["features"] = [];
    if (routeResult?.route_geojson) {
      feats.push({
        type: "Feature",
        id: "active-calculated-route",
        geometry: routeResult.route_geojson as never,
        properties: { id: "active-calculated-route" },
      });
    } else {
      for (const vr of effectiveRun?.village_results ?? []) {
        if (vr.route_geojson) {
          feats.push({
            type: "Feature",
            id: vr.id,
            geometry: vr.route_geojson as never,
            properties: { id: vr.id, village_name: vr.village_name },
          });
        }
      }
    }
    return { type: "FeatureCollection", features: feats, metadata: {} };
  }, [effectiveRun, routeResult]);

  const handleRunAnalysis = async () => {
    setRunningAnalysis(true);
    try {
      const threshNum = Number.parseFloat(thresholdMinutes);
      const res = await accessibilityService.runAnalysis({
        dataset_id: selectedDatasetId || null,
        methodology_version_code: methodologyCode,
        facility_category_code: selectedCategory || null,
        travel_mode: travelMode,
        season_mode: seasonMode,
        threshold_minutes: Number.isNaN(threshNum) ? null : threshNum,
        include_synthetic: includeSynthetic,
      });
      setActiveRun(res);
      toast({
        title: "Accessibility & Service Area Run Completed",
        description: `${res.summary.villages_evaluated ?? 0} villages evaluated (${travelMode}, ${seasonMode} season).`,
        variant: "success",
      });
      await queryClient.invalidateQueries({ queryKey: ["accessibility"] });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to run analysis.";
      toast({ title: "Analysis error", description: msg, variant: "destructive" });
    } finally {
      setRunningAnalysis(false);
    }
  };

  const handleCalculateRoute = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedVillageId) {
      toast({ title: "Select origin village", variant: "destructive" });
      return;
    }
    setCalculatingRoute(true);
    try {
      const res = await accessibilityService.calculateRoute({
        origin_village_id: selectedVillageId,
        destination_facility_id: selectedDestFacilityId || null,
        facility_category_code: selectedCategory,
        dataset_id: selectedDatasetId || null,
        methodology_version_code: methodologyCode,
        travel_mode: travelMode,
        season_mode: seasonMode,
      });
      setRouteResult(res);
      toast({
        title: res.route_available ? "Shortest road route computed" : `Route state: ${res.state}`,
        description: res.estimated_travel_time_min !== null
          ? `${res.network_distance_m?.toFixed(0)} m road (~${res.estimated_travel_time_min.toFixed(1)} min)`
          : "No passable network route found.",
        variant: res.route_available ? "success" : "warning",
      });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Route calculation failed.";
      toast({ title: "Route failed", description: msg, variant: "destructive" });
    } finally {
      setCalculatingRoute(false);
    }
  };

  const handleUploadRoads = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!roadFile || !roadDatasetCode.trim() || !roadDatasetName.trim()) {
      toast({
        title: "Missing road upload details",
        description: "Provide a GeoJSON file, dataset code, and dataset name.",
        variant: "destructive",
      });
      return;
    }
    setUploadingRoads(true);
    try {
      const parsedTol = Number.parseFloat(roadSnapTol);
      const res = await accessibilityService.uploadRoadNetwork({
        file: roadFile,
        datasetCode: roadDatasetCode.trim(),
        name: roadDatasetName.trim(),
        sourceName: roadSourceName.trim() || "OSM / District Extract",
        sourceType: roadSourceType,
        snapToleranceMeters: Number.isNaN(parsedTol) ? 25.0 : parsedTol,
        isSynthetic: roadIsSynthetic,
      });
      toast({
        title: "Road network ingested & topology checked",
        description: `${res.topology_report.valid_segments} valid, ${res.topology_report.rejected_segments} rejected, ${res.topology_report.connected_components_count} component(s).`,
        variant: "success",
      });
      setSelectedDatasetId(res.dataset.id);
      setRoadFile(null);
      setRoadDatasetCode("");
      setRoadDatasetName("");
      await queryClient.invalidateQueries({ queryKey: ["accessibility"] });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Road ingestion failed.";
      toast({ title: "Upload failed", description: msg, variant: "destructive" });
    } finally {
      setUploadingRoads(false);
    }
  };

  const handleCreateMethodology = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newMethCode.trim() || !newMethName.trim()) return;
    try {
      await accessibilityService.createMethodologyVersion({
        version_code: newMethCode.trim(),
        name: newMethName.trim(),
        description: newMethDesc.trim(),
        clone_from_version_code: methodologyCode,
      });
      toast({
        title: "Methodology version created",
        description: `Created ${newMethCode.trim()} without altering historical results.`,
        variant: "success",
      });
      setMethodologyCode(newMethCode.trim());
      setNewMethCode("");
      setNewMethName("");
      setNewMethDesc("");
      await queryClient.invalidateQueries({ queryKey: ["accessibility", "methodology"] });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to create methodology.";
      toast({ title: "Methodology error", description: msg, variant: "destructive" });
    }
  };

  const selectedMethObj = React.useMemo(
    () => methodologies.find((m) => m.version_code === methodologyCode) ?? methodologies[0] ?? null,
    [methodologies, methodologyCode]
  );

  const selectedVillageResult = React.useMemo(
    () =>
      (effectiveRun?.village_results ?? []).find((r) => r.village_id === selectedVillageId) ?? null,
    [effectiveRun, selectedVillageId]
  );

  return (
    <div className="gl-page space-y-6">
      <Card>
        <CardHeader className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <IntelligenceBadge level="regional" />
              <Badge>Phase 6 Active</Badge>
              <Badge variant="secondary">Pilot District: Khordha, Odisha</Badge>
            </div>
            <CardTitle className="mt-2.5 flex items-center gap-2 text-xl">
              <Route className="h-5 w-5 text-primary" />
              GIS Accessibility &amp; Connectivity Analysis
            </CardTitle>
            <CardDescription className="mt-1 max-w-3xl">
              Evaluate road-network distances, seasonal travel times, disconnected settlements,
              service-area isochrones, and E2SFCA coverage with transparent provenance.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 rounded-md border border-border bg-muted/40 px-2.5 py-1.5 text-xs">
              <input
                type="checkbox"
                checked={includeSynthetic}
                onChange={(e) => setIncludeSynthetic(e.target.checked)}
              />
              Include Synthetic Fixtures
            </label>
            {canAnalyze ? (
              <Button size="sm" onClick={() => void handleRunAnalysis()} disabled={runningAnalysis}>
                <Play className="h-4 w-4" />
                {runningAnalysis ? "Computing..." : "Run Accessibility Analysis"}
              </Button>
            ) : null}
          </div>
        </CardHeader>
      </Card>

      {/* Run Parameters Bar */}
      <Card>
        <CardContent className="grid gap-3 pt-5 sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <label className="mb-1 block text-xs font-medium">Road Network Dataset</label>
            <select
              aria-label="Road Network Dataset"
              value={selectedDatasetId}
              onChange={(e) => setSelectedDatasetId(e.target.value)}
              className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
            >
              <option value="">Auto-select latest</option>
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} ({d.version_label}) {d.is_synthetic ? "[Synthetic]" : ""}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Facility Category</label>
            <select
              aria-label="Facility Category"
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
            >
              <option value="healthcare">Healthcare</option>
              <option value="education">Education</option>
              <option value="drinking_water">Drinking Water</option>
              <option value="markets">Markets &amp; Commerce</option>
              <option value="banking">Banking &amp; Financial</option>
              <option value="sanitation">Sanitation</option>
              <option value="other_public">Public / GP Assets</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Travel Mode</label>
            <select
              aria-label="Travel Mode"
              value={travelMode}
              onChange={(e) => setTravelMode(e.target.value as TravelMode)}
              className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
            >
              <option value="motorized">Motorized Vehicle</option>
              <option value="cycling">Cycling</option>
              <option value="walking">Walking</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Season Condition</label>
            <select
              aria-label="Season Condition"
              value={seasonMode}
              onChange={(e) => setSeasonMode(e.target.value as SeasonMode)}
              className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
            >
              <option value="dry">Dry Season</option>
              <option value="monsoon">Monsoon Season</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Threshold (min)</label>
            <Input
              aria-label="Threshold minutes"
              type="number"
              value={thresholdMinutes}
              onChange={(e) => setThresholdMinutes(e.target.value)}
              className="h-9 text-xs"
            />
          </div>
        </CardContent>
      </Card>

      {/* Tabs */}
      <div role="tablist" aria-label="Accessibility workspace views" className="flex flex-wrap gap-2">
        {(
          [
            { key: "overview", label: "Accessibility Overview" },
            { key: "map", label: "Interactive GIS Map" },
            { key: "villages", label: "Village Accessibility" },
            { key: "facilities", label: "Facility Service Areas" },
            { key: "route", label: "Route Calculator" },
            { key: "methodology", label: "Methodology & Networks" },
          ] as const
        ).map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`rounded-md border px-3.5 py-2 text-sm font-medium transition-colors ${
              activeTab === tab.key
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-card text-muted-foreground hover:bg-accent hover:text-foreground"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab 1: Overview */}
      {activeTab === "overview" ? (
        dashboardQuery.isLoading ? (
          <LoadingState rows={4} />
        ) : dashboardQuery.isError ? (
          <ErrorState
            title="Could not load accessibility summary"
            message={
              dashboardQuery.error instanceof ApiClientError
                ? dashboardQuery.error.message
                : "Backend accessibility endpoint unavailable."
            }
            onRetry={() => void dashboardQuery.refetch()}
          />
        ) : dashboardQuery.data ? (
          <div className="space-y-6">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Road Networks &amp; Segments</CardDescription>
                  <CardTitle className="tabular-nums-mono text-2xl">
                    {dashboardQuery.data.total_road_datasets} datasets
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  {dashboardQuery.data.total_road_segments} road segments (
                  {dashboardQuery.data.validated_network_datasets} topology checked)
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Villages Evaluated</CardDescription>
                  <CardTitle className="tabular-nums-mono text-2xl">
                    {dashboardQuery.data.villages_evaluated}
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  Within threshold: {dashboardQuery.data.villages_reachable_within_threshold}
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Disconnected / Insufficient</CardDescription>
                  <CardTitle className="tabular-nums-mono text-2xl">
                    {dashboardQuery.data.villages_disconnected} /{" "}
                    {dashboardQuery.data.villages_insufficient_or_outdated}
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  Service areas: {dashboardQuery.data.service_areas_generated}
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Documented Population Covered</CardDescription>
                  <CardTitle className="tabular-nums-mono text-2xl">
                    {dashboardQuery.data.documented_population_covered !== null
                      ? dashboardQuery.data.documented_population_covered.toLocaleString()
                      : "Unavailable"}
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  Total documented:{" "}
                  {dashboardQuery.data.documented_population_total !== null
                    ? dashboardQuery.data.documented_population_total.toLocaleString()
                    : "Unavailable"}
                </CardContent>
              </Card>
            </div>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Compass className="h-4 w-4 text-primary" />
                  Selected Routing Architecture: {dashboardQuery.data.routing_engine_selected}
                </CardTitle>
                <CardDescription>{dashboardQuery.data.routing_engine_rationale}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs text-muted-foreground">
                {dashboardQuery.data.notes.map((n, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                    <span>{n}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
        ) : null
      ) : null}

      {/* Tab 2: Interactive GIS Map */}
      {activeTab === "map" ? (
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-wrap items-center gap-4 pt-5 text-xs">
              <span className="flex items-center gap-1.5 font-semibold">
                <Layers className="h-3.5 w-3.5 text-primary" />
                Map Layers:
              </span>
              {(
                [
                  ["boundaries", "Admin Boundaries"],
                  ["centroids", "Villages"],
                  ["roads", "Road Networks"],
                  ["facilities", "Facilities"],
                  ["serviceAreas", "Service Areas"],
                  ["routes", "Shortest Routes"],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(layers[key])}
                    onChange={(e) =>
                      setLayers((prev) => ({ ...prev, [key]: e.target.checked }))
                    }
                  />
                  {label}
                </label>
              ))}
            </CardContent>
          </Card>

          <MapCanvas
            features={geoFeaturesQuery.data}
            facilityFeatures={facilityFeaturesQuery.data}
            roadFeatures={roadFeaturesQuery.data}
            serviceAreaFeatures={serviceAreaCollection}
            routeFeatures={routeCollection}
            selectedEntityId={selectedVillageId || null}
            fitBbox={geoFeaturesQuery.data?.metadata?.bbox as [number, number, number, number] | null ?? null}
            layers={layers}
            onSelectFeatureId={(id) => setSelectedVillageId(id)}
          />
        </div>
      ) : null}

      {/* Tab 3: Village Accessibility Explorer */}
      {activeTab === "villages" ? (
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-col gap-3 pt-5 sm:flex-row sm:items-end sm:justify-between">
              <div className="flex-1">
                <label className="mb-1 block text-xs font-medium">Select Village</label>
                <select
                  aria-label="Explorer village"
                  value={selectedVillageId}
                  onChange={(e) => setSelectedVillageId(e.target.value)}
                  className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                >
                  {villages.length === 0 ? (
                    <option value="">No villages available</option>
                  ) : (
                    villages.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.official_name} {v.lgd_code ? `(LGD ${v.lgd_code})` : ""}
                      </option>
                    ))
                  )}
                </select>
              </div>
              {canAnalyze ? (
                <Button size="sm" onClick={() => void handleRunAnalysis()} disabled={runningAnalysis}>
                  <RefreshCw className={`h-4 w-4 ${runningAnalysis ? "animate-spin" : ""}`} />
                  Refresh Accessibility
                </Button>
              ) : null}
            </CardContent>
          </Card>

          {!effectiveRun ? (
            <EmptyState
              icon={MapPin}
              title="No accessibility analysis runs recorded yet"
              description="Ingest a road network dataset and click Run Accessibility Analysis to calculate village road distances, travel times, and E2SFCA indices."
            />
          ) : (
            <div className="space-y-4">
              {selectedVillageResult ? (
                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <CardTitle className="text-base">
                        {selectedVillageResult.village_name} — {selectedVillageResult.facility_category_code}
                      </CardTitle>
                      <div className="flex gap-2">
                        <Badge variant="outline" className={stateBadgeClass(selectedVillageResult.state)}>
                          {selectedVillageResult.state}
                        </Badge>
                        <Badge variant="secondary">
                          Confidence: {selectedVillageResult.confidence_tier} (
                          {(selectedVillageResult.confidence_score * 100).toFixed(0)}%)
                        </Badge>
                      </div>
                    </div>
                    <CardDescription>
                      Nearest Facility: {selectedVillageResult.nearest_facility_name ?? "None reachable"}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    <div className="grid gap-3 sm:grid-cols-4">
                      <div className="rounded border p-2.5">
                        <div className="text-muted-foreground">Straight-Line Distance</div>
                        <div className="tabular-nums-mono text-base font-semibold">
                          {selectedVillageResult.straight_line_distance_m !== null
                            ? `${selectedVillageResult.straight_line_distance_m.toFixed(0)} m`
                            : "Unavailable"}
                        </div>
                      </div>
                      <div className="rounded border p-2.5">
                        <div className="text-muted-foreground">Road-Network Distance</div>
                        <div className="tabular-nums-mono text-base font-semibold">
                          {selectedVillageResult.network_distance_m !== null
                            ? `${selectedVillageResult.network_distance_m.toFixed(0)} m`
                            : "Disconnected / Unavailable"}
                        </div>
                      </div>
                      <div className="rounded border p-2.5">
                        <div className="text-muted-foreground">Modeled Travel Time</div>
                        <div className="tabular-nums-mono text-base font-semibold">
                          {selectedVillageResult.estimated_travel_time_min !== null
                            ? `${selectedVillageResult.estimated_travel_time_min.toFixed(1)} min`
                            : "Unavailable"}
                        </div>
                      </div>
                      <div className="rounded border p-2.5">
                        <div className="text-muted-foreground">E2SFCA Index ({selectedVillageResult.e2sfca_state})</div>
                        <div className="tabular-nums-mono text-base font-semibold">
                          {selectedVillageResult.e2sfca_score !== null
                            ? selectedVillageResult.e2sfca_score
                            : "N/A"}
                        </div>
                      </div>
                    </div>

                    {selectedVillageResult.limitations.length > 0 ? (
                      <ul className="list-disc pl-4 text-amber-800">
                        {selectedVillageResult.limitations.map((l, idx) => (
                          <li key={idx}>{l}</li>
                        ))}
                      </ul>
                    ) : null}

                    <div>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          setExpandedExplainId(
                            expandedExplainId === selectedVillageResult.id
                              ? null
                              : selectedVillageResult.id
                          )
                        }
                      >
                        {expandedExplainId === selectedVillageResult.id
                          ? "Hide 16-Point Traceability"
                          : "Inspect 16-Point Traceability"}
                      </Button>
                      {expandedExplainId === selectedVillageResult.id ? (
                        <pre className="mt-2 max-h-52 overflow-auto rounded bg-muted/50 p-3 text-[11px]">
                          {JSON.stringify(selectedVillageResult.explainability, null, 2)}
                        </pre>
                      ) : null}
                    </div>
                  </CardContent>
                </Card>
              ) : null}

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Village Calculation History</CardTitle>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {(villageHistoryQuery.data ?? []).length === 0 ? (
                    <div className="text-muted-foreground">No historical accessibility calculations yet.</div>
                  ) : (
                    (villageHistoryQuery.data ?? []).map((h) => (
                      <div key={h.id} className="flex flex-wrap items-center justify-between gap-2 rounded border p-2.5">
                        <div>
                          <strong>{h.facility_category_code}</strong> • Straight:{" "}
                          {h.straight_line_distance_m ?? "N/A"}m • Road:{" "}
                          {h.network_distance_m ?? "N/A"}m • Time:{" "}
                          {h.estimated_travel_time_min ?? "N/A"} min
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant="outline" className={stateBadgeClass(h.state)}>
                            {h.state}
                          </Badge>
                          <span className="text-muted-foreground">{formatUtcTimestamp(h.calculated_at)}</span>
                        </div>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      ) : null}

      {/* Tab 4: Facility Service Areas */}
      {activeTab === "facilities" ? (
        !effectiveRun || effectiveRun.service_areas.length === 0 ? (
          <EmptyState
            icon={Activity}
            title="No facility service areas generated yet"
            description="Run an accessibility analysis to compute isochrone catchment polygons, covered villages, and documented population coverage."
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {effectiveRun.service_areas.map((sa) => (
              <Card key={sa.id}>
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle className="text-base">{sa.facility_name}</CardTitle>
                    <Badge variant="outline" className={stateBadgeClass(sa.state)}>
                      {sa.state}
                    </Badge>
                  </div>
                  <CardDescription>
                    {sa.facility_category_code} • {sa.threshold_minutes} min ({sa.travel_mode},{" "}
                    {sa.season_mode})
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  <div>
                    Covered Villages: <strong>{sa.covered_villages_count}</strong> • Outside:{" "}
                    <strong>{sa.uncovered_villages_count}</strong> • Disconnected:{" "}
                    <strong>{sa.disconnected_villages_count}</strong>
                  </div>
                  <div>
                    Covered Population:{" "}
                    <strong>
                      {sa.covered_population !== null
                        ? sa.covered_population.toLocaleString()
                        : "Unavailable"}
                    </strong>{" "}
                    • Polygon Area: {sa.area_sq_km !== null ? `${sa.area_sq_km} sq km` : "N/A"}
                  </div>
                  {sa.limitations.length > 0 ? (
                    <div className="text-amber-800">{sa.limitations.join(" ")}</div>
                  ) : null}
                </CardContent>
              </Card>
            ))}
          </div>
        )
      ) : null}

      {/* Tab 5: Point-to-Point Route Calculator */}
      {activeTab === "route" ? (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Point-to-Point &amp; Nearest-Facility Route Calculator</CardTitle>
              <CardDescription>
                Computes geodesic straight-line distance alongside road-network Dijkstra path using{" "}
                {travelMode} ({seasonMode} season) speed assumptions.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {!canAnalyze ? (
                <div className="text-xs text-muted-foreground">
                  Route computation requires <code>accessibility:analyze</code> permission.
                </div>
              ) : (
                <form onSubmit={handleCalculateRoute} className="grid gap-3 md:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium">Origin Village</label>
                    <select
                      aria-label="Origin Village"
                      value={selectedVillageId}
                      onChange={(e) => setSelectedVillageId(e.target.value)}
                      className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
                    >
                      {villages.map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.official_name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Destination Facility (optional)</label>
                    <select
                      aria-label="Destination Facility"
                      value={selectedDestFacilityId}
                      onChange={(e) => setSelectedDestFacilityId(e.target.value)}
                      className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
                    >
                      <option value="">Nearest in selected category ({selectedCategory})</option>
                      {facilities.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.facility_name} ({f.category_name})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-end">
                    <Button type="submit" size="sm" disabled={calculatingRoute}>
                      <Route className="h-4 w-4" />
                      {calculatingRoute ? "Routing..." : "Compute Route"}
                    </Button>
                  </div>
                </form>
              )}
            </CardContent>
          </Card>

          {routeResult ? (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-base">
                    {routeResult.origin_village_name} →{" "}
                    {routeResult.destination_facility_name ?? "No Reachable Facility"}
                  </CardTitle>
                  <Badge variant="outline" className={stateBadgeClass(routeResult.state)}>
                    {routeResult.state}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="grid gap-3 sm:grid-cols-4">
                  <div className="rounded border p-2.5">
                    <div className="text-muted-foreground">Straight-Line Geodesic</div>
                    <div className="tabular-nums-mono font-semibold">
                      {routeResult.straight_line_distance_m !== null
                        ? `${routeResult.straight_line_distance_m} m`
                        : "Unavailable"}
                    </div>
                  </div>
                  <div className="rounded border p-2.5">
                    <div className="text-muted-foreground">Road-Network Distance</div>
                    <div className="tabular-nums-mono font-semibold">
                      {routeResult.network_distance_m !== null
                        ? `${routeResult.network_distance_m} m`
                        : "Route unavailable"}
                    </div>
                  </div>
                  <div className="rounded border p-2.5">
                    <div className="text-muted-foreground">Estimated Travel Time</div>
                    <div className="tabular-nums-mono font-semibold">
                      {routeResult.estimated_travel_time_min !== null
                        ? `${routeResult.estimated_travel_time_min} min`
                        : "N/A"}
                    </div>
                  </div>
                  <div className="rounded border p-2.5">
                    <div className="text-muted-foreground">Modeled Avg Speed</div>
                    <div className="tabular-nums-mono font-semibold">
                      {routeResult.assumed_speed_kmh !== null
                        ? `${routeResult.assumed_speed_kmh} km/h`
                        : "N/A"}
                    </div>
                  </div>
                </div>
                <pre className="max-h-52 overflow-auto rounded bg-muted/50 p-3 text-[11px]">
                  {JSON.stringify(routeResult.explainability, null, 2)}
                </pre>
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}

      {/* Tab 6: Methodology & Road Networks */}
      {activeTab === "methodology" ? (
        <div className="space-y-6">
          {canManageNetworks ? (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <FileUp className="h-4 w-4 text-primary" />
                  Upload &amp; Validate Road Network GeoJSON
                </CardTitle>
                <CardDescription>
                  Validates geometry, preserves source CRS &amp; attributes, snaps intersections
                  within configurable meter tolerance, and generates connected-component topology
                  reports.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleUploadRoads} className="grid gap-3 md:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium">GeoJSON File</label>
                    <Input
                      id="road-upload-file"
                      type="file"
                      accept=".geojson,.json"
                      onChange={(e) => setRoadFile(e.target.files?.[0] ?? null)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Dataset Code</label>
                    <Input
                      placeholder="e.g., khordha_osm_2026"
                      value={roadDatasetCode}
                      onChange={(e) => setRoadDatasetCode(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Dataset Name</label>
                    <Input
                      placeholder="e.g., Khordha Block Roads"
                      value={roadDatasetName}
                      onChange={(e) => setRoadDatasetName(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Source Attribution</label>
                    <Input
                      value={roadSourceName}
                      onChange={(e) => setRoadSourceName(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Source Type</label>
                    <select
                      aria-label="Road source type"
                      value={roadSourceType}
                      onChange={(e) => setRoadSourceType(e.target.value)}
                      className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
                    >
                      <option value="osm">osm</option>
                      <option value="pmgsy_geosadak">pmgsy_geosadak</option>
                      <option value="state_pwd">state_pwd</option>
                      <option value="merged">merged</option>
                      <option value="synthetic_test_fixture">synthetic_test_fixture</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Snap Tolerance (m)</label>
                    <Input
                      type="number"
                      value={roadSnapTol}
                      onChange={(e) => setRoadSnapTol(e.target.value)}
                    />
                  </div>
                  <label className="flex items-center gap-2 text-xs">
                    <input
                      type="checkbox"
                      checked={roadIsSynthetic}
                      onChange={(e) => setRoadIsSynthetic(e.target.checked)}
                    />
                    Mark uploaded road dataset as Synthetic QA Fixture
                  </label>
                  <div className="md:col-span-2 flex justify-end">
                    <Button type="submit" size="sm" disabled={uploadingRoads}>
                      <Network className="h-4 w-4" />
                      {uploadingRoads ? "Validating Topology..." : "Upload & Validate Road Network"}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Ingested Road Network Datasets &amp; Topology</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {datasets.length === 0 ? (
                <div className="text-muted-foreground">No road datasets uploaded yet.</div>
              ) : (
                datasets.map((d) => (
                  <div key={d.id} className="rounded border p-3 space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold">
                        {d.name} (<code>{d.dataset_code}</code> {d.version_label})
                      </span>
                      <div className="flex gap-1.5">
                        <Badge variant="outline">{d.topology_status}</Badge>
                        {d.is_synthetic ? <Badge variant="secondary">Synthetic</Badge> : null}
                      </div>
                    </div>
                    <div className="text-muted-foreground">
                      Source: {d.source_name} • License: {d.license_info} • CRS: {d.source_crs} •
                      Snap: {d.snap_tolerance_meters}m
                    </div>
                    {d.latest_topology_report ? (
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                        <span>
                          Valid: {d.latest_topology_report.valid_segments} /{" "}
                          {d.latest_topology_report.total_segments} • Rejected:{" "}
                          {d.latest_topology_report.rejected_segments} • Snapped endpoints:{" "}
                          {d.latest_topology_report.snapped_endpoints} • Components:{" "}
                          {d.latest_topology_report.connected_components_count} (Connectivity{" "}
                          {d.latest_topology_report.connectivity_ratio_pct}%)
                        </span>
                      </div>
                    ) : null}
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Sliders className="h-4 w-4 text-primary" />
                Versioned Speed Assumptions &amp; Normative Thresholds ({selectedMethObj?.version_code ?? "v1.0-phase6"})
              </CardTitle>
              <CardDescription>
                Speeds are explicitly labeled as model assumptions; category thresholds separate
                government standards from GramLens operational planning rules.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-xs">
              {canManageMethodology ? (
                <form
                  onSubmit={handleCreateMethodology}
                  className="grid gap-3 rounded border bg-muted/20 p-3 md:grid-cols-4"
                >
                  <Input
                    placeholder="Version code (e.g. v1.1-khordha)"
                    value={newMethCode}
                    onChange={(e) => setNewMethCode(e.target.value)}
                  />
                  <Input
                    placeholder="Methodology name"
                    value={newMethName}
                    onChange={(e) => setNewMethName(e.target.value)}
                  />
                  <Input
                    placeholder="Notes / changes"
                    value={newMethDesc}
                    onChange={(e) => setNewMethDesc(e.target.value)}
                  />
                  <Button type="submit" size="sm">
                    Clone Version
                  </Button>
                </form>
              ) : null}

              {selectedMethObj ? (
                <div className="grid gap-4 lg:grid-cols-2">
                  <div>
                    <div className="font-semibold mb-1.5">Modeled Speed Assumptions</div>
                    <pre className="max-h-60 overflow-auto rounded bg-muted/40 p-2.5 text-[11px]">
                      {JSON.stringify(selectedMethObj.travel_modes, null, 2)}
                    </pre>
                  </div>
                  <div>
                    <div className="font-semibold mb-1.5">Category Thresholds &amp; Sources</div>
                    <pre className="max-h-60 overflow-auto rounded bg-muted/40 p-2.5 text-[11px]">
                      {JSON.stringify(selectedMethObj.category_thresholds, null, 2)}
                    </pre>
                  </div>
                </div>
              ) : null}
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
