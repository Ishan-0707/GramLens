import { apiRequest } from "@/services/apiClient";
import type {
  AdminLevel,
  DataSourceListItem,
  GeoBoundaryResponse,
  GeoEntityDetailResponse,
  GeoEntitySummary,
  GeoIngestionBatchDetailResponse,
  GeoIngestionBatchItem,
  GeoJsonFeatureCollection,
  GeoPointLookupResponse,
  GeoStatusResponse,
  PaginatedResponse,
} from "@/types/api";

export interface GeoSearchParams {
  q?: string;
  adminLevel?: AdminLevel | "";
  parentId?: string | null;
  rootOnly?: boolean;
  includeSynthetic?: boolean;
  page?: number;
  pageSize?: number;
}

export interface GeoUploadParams {
  file: File;
  dataSourceCode: string;
  mode: "validate_only" | "commit";
  defaultAdminLevel?: string;
  isSynthetic?: boolean;
  allowGeometryRepair?: boolean;
  sourceCrsOverride?: string;
}

export const geoService = {
  getStatus: () => apiRequest<GeoStatusResponse>("/geo/status"),

  listSources: () => apiRequest<DataSourceListItem[]>("/geo/sources"),

  searchEntities: (params: GeoSearchParams = {}) => {
    const sp = new URLSearchParams();
    if (params.q && params.q.trim()) sp.set("q", params.q.trim());
    if (params.adminLevel) sp.set("admin_level", params.adminLevel);
    if (params.parentId) sp.set("parent_id", params.parentId);
    if (params.rootOnly) sp.set("root_only", "true");
    if (params.includeSynthetic !== undefined) {
      sp.set("include_synthetic", String(params.includeSynthetic));
    }
    if (params.page) sp.set("page", String(params.page));
    if (params.pageSize) sp.set("page_size", String(params.pageSize));
    const qs = sp.toString();
    return apiRequest<PaginatedResponse<GeoEntitySummary>>(`/geo/entities${qs ? `?${qs}` : ""}`);
  },

  getEntityDetail: (entityId: string) =>
    apiRequest<GeoEntityDetailResponse>(`/geo/entities/${entityId}`),

  getEntityChildren: (entityId: string, includeSynthetic = true) =>
    apiRequest<PaginatedResponse<GeoEntitySummary>>(
      `/geo/entities/${entityId}/children?include_synthetic=${String(includeSynthetic)}&page_size=100`
    ),

  getEntityBoundary: (entityId: string, simplified = true) =>
    apiRequest<GeoBoundaryResponse>(
      `/geo/entities/${entityId}/boundary?simplified=${String(simplified)}`
    ),

  getFeatures: (opts: {
    bbox?: string;
    adminLevel?: string;
    parentId?: string | null;
    includeSynthetic?: boolean;
    simplified?: boolean;
    limit?: number;
  }) => {
    const sp = new URLSearchParams();
    if (opts.bbox) sp.set("bbox", opts.bbox);
    if (opts.adminLevel) sp.set("admin_level", opts.adminLevel);
    if (opts.parentId) sp.set("parent_id", opts.parentId);
    if (opts.includeSynthetic !== undefined) {
      sp.set("include_synthetic", String(opts.includeSynthetic));
    }
    if (opts.simplified !== undefined) sp.set("simplified", String(opts.simplified));
    if (opts.limit) sp.set("limit", String(opts.limit));
    const qs = sp.toString();
    return apiRequest<GeoJsonFeatureCollection>(`/geo/features${qs ? `?${qs}` : ""}`);
  },

  pointLookup: (lng: number, lat: number, includeSynthetic = true) =>
    apiRequest<GeoPointLookupResponse>(
      `/geo/spatial/point-lookup?lng=${encodeURIComponent(lng)}&lat=${encodeURIComponent(lat)}&include_synthetic=${String(includeSynthetic)}`
    ),

  uploadDataset: (params: GeoUploadParams) => {
    const form = new FormData();
    form.append("file", params.file);
    form.append("data_source_code", params.dataSourceCode);
    form.append("mode", params.mode);
    if (params.defaultAdminLevel) {
      form.append("default_admin_level", params.defaultAdminLevel);
    }
    form.append("is_synthetic", String(Boolean(params.isSynthetic)));
    form.append("allow_geometry_repair", String(params.allowGeometryRepair ?? true));
    if (params.sourceCrsOverride && params.sourceCrsOverride.trim()) {
      form.append("source_crs_override", params.sourceCrsOverride.trim());
    }
    return apiRequest<GeoIngestionBatchDetailResponse>("/geo/ingestion/upload", {
      method: "POST",
      body: form,
    });
  },

  listBatches: (page = 1, pageSize = 15) =>
    apiRequest<PaginatedResponse<GeoIngestionBatchItem>>(
      `/geo/ingestion/batches?page=${page}&page_size=${pageSize}`
    ),

  getBatchDetail: (batchId: string) =>
    apiRequest<GeoIngestionBatchDetailResponse>(`/geo/ingestion/batches/${batchId}`),
};
