import { apiRequest } from "@/services/apiClient";
import type {
  AccessibilityDashboardSummaryResponse,
  AccessibilityMethodologyItem,
  AccessibilityRunRequest,
  AccessibilityRunResponse,
  GeoJsonFeatureCollection,
  RoadIngestionResponse,
  RoadNetworkDatasetItem,
  RoadSegmentItem,
  RouteCalculationRequest,
  RouteCalculationResponse,
  VillageAccessibilityItem,
} from "@/types/api";

export const accessibilityService = {
  getDashboardSummary: (includeSynthetic = true) =>
    apiRequest<AccessibilityDashboardSummaryResponse>(
      `/accessibility/dashboard?include_synthetic=${String(includeSynthetic)}`
    ),

  listRoadDatasets: (includeSynthetic = true) =>
    apiRequest<RoadNetworkDatasetItem[]>(
      `/accessibility/networks/datasets?include_synthetic=${String(includeSynthetic)}`
    ),

  uploadRoadNetwork: (params: {
    file: File;
    datasetCode: string;
    name: string;
    sourceName: string;
    sourceType?: string;
    licenseInfo?: string;
    epistemicClassification?: string;
    snapToleranceMeters?: number;
    sourceCrs?: string;
    isSynthetic?: boolean;
  }) => {
    const form = new FormData();
    form.append("file", params.file);
    form.append("dataset_code", params.datasetCode);
    form.append("name", params.name);
    form.append("source_name", params.sourceName);
    form.append("source_type", params.sourceType ?? "osm");
    form.append(
      "license_info",
      params.licenseInfo ?? "OpenStreetMap ODbL 1.0 / Government Attribution"
    );
    form.append("epistemic_classification", params.epistemicClassification ?? "field_surveyed");
    form.append("snap_tolerance_meters", String(params.snapToleranceMeters ?? 25.0));
    form.append("source_crs", params.sourceCrs ?? "EPSG:4326");
    form.append("is_synthetic", String(params.isSynthetic ?? false));
    return apiRequest<RoadIngestionResponse>("/accessibility/networks/upload", {
      method: "POST",
      body: form,
    });
  },

  listRoadSegments: (
    opts: { datasetId?: string; roadClass?: string; includeSynthetic?: boolean } = {}
  ) => {
    const sp = new URLSearchParams();
    if (opts.datasetId) sp.set("dataset_id", opts.datasetId);
    if (opts.roadClass) sp.set("road_class", opts.roadClass);
    if (opts.includeSynthetic !== undefined) {
      sp.set("include_synthetic", String(opts.includeSynthetic));
    }
    return apiRequest<RoadSegmentItem[]>(`/accessibility/networks/segments?${sp.toString()}`);
  },

  getNetworkFeatures: (datasetId?: string, includeSynthetic = true) => {
    const sp = new URLSearchParams();
    if (datasetId) sp.set("dataset_id", datasetId);
    sp.set("include_synthetic", String(includeSynthetic));
    return apiRequest<GeoJsonFeatureCollection>(
      `/accessibility/networks/features?${sp.toString()}`
    );
  },

  calculateRoute: (payload: RouteCalculationRequest) =>
    apiRequest<RouteCalculationResponse>("/accessibility/route", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  runAnalysis: (payload: AccessibilityRunRequest) =>
    apiRequest<AccessibilityRunResponse>("/accessibility/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getRunDetail: (runId: string) =>
    apiRequest<AccessibilityRunResponse>(`/accessibility/runs/${runId}`),

  getVillageHistory: (villageId: string) =>
    apiRequest<VillageAccessibilityItem[]>(`/accessibility/villages/${villageId}/history`),

  listMethodologyVersions: () =>
    apiRequest<AccessibilityMethodologyItem[]>("/accessibility/methodology/versions"),

  createMethodologyVersion: (payload: {
    version_code: string;
    name: string;
    description: string;
    clone_from_version_code?: string;
    make_default?: boolean;
  }) =>
    apiRequest<AccessibilityMethodologyItem>("/accessibility/methodology/versions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
