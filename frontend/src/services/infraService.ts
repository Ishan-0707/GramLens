import { apiRequest } from "@/services/apiClient";
import type {
  EpistemicClassification,
  FacilityDetailResponse,
  FacilitySummaryItem,
  FacilityTypeSummary,
  GeoJsonFeatureCollection,
  InfraIngestionBatchDetailResponse,
  InfraIngestionBatchItem,
  InfraInventorySummaryResponse,
  InfrastructureCategoryItem,
  InfraVerificationStatus,
  OperationalStatus,
  OwnershipType,
  PaginatedResponse,
  PhysicalCondition,
  SourceType,
} from "@/types/api";

export interface FacilitySearchParams {
  q?: string;
  categoryCode?: string;
  facilityTypeCode?: string;
  geographicEntityId?: string;
  operationalStatus?: string;
  physicalCondition?: string;
  verificationStatus?: string;
  includeSynthetic?: boolean;
  sortBy?: string;
  sortDir?: "asc" | "desc";
  page?: number;
  pageSize?: number;
}

export interface FacilityCreatePayload {
  facility_name: string;
  geographic_entity_id: string;
  category_id: string;
  facility_type_id: string;
  description?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  address?: string | null;
  ownership_type: OwnershipType;
  managing_authority?: string | null;
  establishment_year?: number | null;
  external_identifier?: string | null;
  operational_status: OperationalStatus;
  operational_notes?: string | null;
  physical_condition: PhysicalCondition;
  condition_notes?: string | null;
  attributes: Record<string, unknown>;
  capacity_metrics: Array<{
    metric_key: string;
    metric_label?: string;
    numeric_value?: number | null;
    text_value?: string | null;
    unit?: string | null;
  }>;
  service_coverage?: {
    households_served?: number | null;
    population_served?: number | null;
    villages_served_count?: number | null;
    coverage_description?: string | null;
    coverage_basis?: "reported" | "estimated" | "unavailable";
    source_name?: string | null;
  } | null;
  provenance?: {
    source_type: SourceType;
    source_name: string;
    epistemic_classification: EpistemicClassification;
  };
  is_synthetic: boolean;
}

export const infraService = {
  listCategories: () =>
    apiRequest<InfrastructureCategoryItem[]>("/infrastructure/taxonomy/categories"),

  createCategory: (payload: {
    code: string;
    name: string;
    description: string;
    icon_key?: string;
  }) =>
    apiRequest<InfrastructureCategoryItem>("/infrastructure/taxonomy/categories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  createFacilityType: (payload: {
    category_id: string;
    code: string;
    name: string;
    description: string;
  }) =>
    apiRequest<FacilityTypeSummary>("/infrastructure/taxonomy/types", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getSummary: (includeSynthetic = true) =>
    apiRequest<InfraInventorySummaryResponse>(
      `/infrastructure/summary?include_synthetic=${String(includeSynthetic)}`
    ),

  getFeatures: (opts: {
    categoryCode?: string;
    geographicEntityId?: string | null;
    includeSynthetic?: boolean;
    limit?: number;
  }) => {
    const sp = new URLSearchParams();
    if (opts.categoryCode) sp.set("category_code", opts.categoryCode);
    if (opts.geographicEntityId) sp.set("geographic_entity_id", opts.geographicEntityId);
    if (opts.includeSynthetic !== undefined) {
      sp.set("include_synthetic", String(opts.includeSynthetic));
    }
    if (opts.limit) sp.set("limit", String(opts.limit));
    const qs = sp.toString();
    return apiRequest<GeoJsonFeatureCollection>(
      `/infrastructure/features${qs ? `?${qs}` : ""}`
    );
  },

  listFacilities: (params: FacilitySearchParams = {}) => {
    const sp = new URLSearchParams();
    if (params.q && params.q.trim()) sp.set("q", params.q.trim());
    if (params.categoryCode) sp.set("category_code", params.categoryCode);
    if (params.facilityTypeCode) sp.set("facility_type_code", params.facilityTypeCode);
    if (params.geographicEntityId) sp.set("geographic_entity_id", params.geographicEntityId);
    if (params.operationalStatus) sp.set("operational_status", params.operationalStatus);
    if (params.physicalCondition) sp.set("physical_condition", params.physicalCondition);
    if (params.verificationStatus) sp.set("verification_status", params.verificationStatus);
    if (params.includeSynthetic !== undefined) {
      sp.set("include_synthetic", String(params.includeSynthetic));
    }
    if (params.sortBy) sp.set("sort_by", params.sortBy);
    if (params.sortDir) sp.set("sort_dir", params.sortDir);
    if (params.page) sp.set("page", String(params.page));
    if (params.pageSize) sp.set("page_size", String(params.pageSize));
    const qs = sp.toString();
    return apiRequest<PaginatedResponse<FacilitySummaryItem>>(
      `/infrastructure/facilities${qs ? `?${qs}` : ""}`
    );
  },

  getFacility: (id: string) =>
    apiRequest<FacilityDetailResponse>(`/infrastructure/facilities/${id}`),

  createFacility: (payload: FacilityCreatePayload) =>
    apiRequest<FacilityDetailResponse>("/infrastructure/facilities", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateOperationalStatus: (
    id: string,
    payload: {
      operational_status: OperationalStatus;
      operational_notes?: string | null;
      reason?: string | null;
      source_name?: string | null;
    }
  ) =>
    apiRequest<FacilityDetailResponse>(`/infrastructure/facilities/${id}/operational`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  updatePhysicalCondition: (
    id: string,
    payload: {
      physical_condition: PhysicalCondition;
      condition_notes?: string | null;
      reason?: string | null;
      source_name?: string | null;
    }
  ) =>
    apiRequest<FacilityDetailResponse>(`/infrastructure/facilities/${id}/condition`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  upsertCapacity: (
    id: string,
    payload: {
      metrics: Array<{
        metric_key: string;
        numeric_value?: number | null;
        text_value?: string | null;
        unit?: string | null;
      }>;
      reason?: string | null;
    }
  ) =>
    apiRequest<FacilityDetailResponse>(`/infrastructure/facilities/${id}/capacity`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  addCoverage: (
    id: string,
    payload: {
      households_served?: number | null;
      population_served?: number | null;
      villages_served_count?: number | null;
      coverage_description?: string | null;
      coverage_basis: "reported" | "estimated" | "unavailable";
      source_name?: string | null;
    }
  ) =>
    apiRequest<FacilityDetailResponse>(`/infrastructure/facilities/${id}/coverage`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  addProvenance: (
    id: string,
    payload: {
      source_type: SourceType;
      source_name: string;
      epistemic_classification: EpistemicClassification;
      observed_operational_status?: OperationalStatus | null;
      observed_physical_condition?: PhysicalCondition | null;
    }
  ) =>
    apiRequest<FacilityDetailResponse>(`/infrastructure/facilities/${id}/provenance`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  verifyFacility: (
    id: string,
    payload: {
      verification_status: InfraVerificationStatus;
      epistemic_classification?: EpistemicClassification;
      provenance_record_id?: string | null;
      apply_observed_status?: OperationalStatus | null;
      apply_observed_condition?: PhysicalCondition | null;
      review_notes?: string | null;
    }
  ) =>
    apiRequest<FacilityDetailResponse>(`/infrastructure/facilities/${id}/verify`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  uploadDataset: (params: {
    file: File;
    sourceType: SourceType;
    sourceName: string;
    epistemicClassification: EpistemicClassification;
    defaultCategoryCode?: string;
    defaultFacilityTypeCode?: string;
    columnMapping?: Record<string, string>;
    isSynthetic: boolean;
  }) => {
    const form = new FormData();
    form.append("file", params.file);
    form.append("source_type", params.sourceType);
    form.append("source_name", params.sourceName);
    form.append("epistemic_classification", params.epistemicClassification);
    if (params.defaultCategoryCode) form.append("default_category_code", params.defaultCategoryCode);
    if (params.defaultFacilityTypeCode) {
      form.append("default_facility_type_code", params.defaultFacilityTypeCode);
    }
    if (params.columnMapping && Object.keys(params.columnMapping).length > 0) {
      form.append("column_mapping_json", JSON.stringify(params.columnMapping));
    }
    form.append("is_synthetic", String(params.isSynthetic));
    return apiRequest<InfraIngestionBatchDetailResponse>("/infrastructure/ingestion/upload", {
      method: "POST",
      body: form,
    });
  },

  commitBatch: (batchId: string) =>
    apiRequest<InfraIngestionBatchDetailResponse>(
      `/infrastructure/ingestion/batches/${batchId}/commit`,
      { method: "POST" }
    ),

  listBatches: (page = 1, pageSize = 20) =>
    apiRequest<PaginatedResponse<InfraIngestionBatchItem>>(
      `/infrastructure/ingestion/batches?page=${page}&page_size=${pageSize}`
    ),

  getBatchDetail: (batchId: string) =>
    apiRequest<InfraIngestionBatchDetailResponse>(`/infrastructure/ingestion/batches/${batchId}`),
};
