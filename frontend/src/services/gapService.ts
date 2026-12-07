import { apiRequest } from "@/services/apiClient";
import type {
  GapDashboardSummaryResponse,
  GapMethodologyCreateRequest,
  GapMethodologyItem,
  GapRunDetailResponse,
  GapRunRequest,
  GapRunSummaryResponse,
  GeoJsonFeatureCollection,
  PaginatedVillageGapsResponse,
  RegionalGapSummaryItem,
  VillageGapItem,
} from "@/types/api";

export const gapService = {
  getDashboard(includeSynthetic = true): Promise<GapDashboardSummaryResponse> {
    return apiRequest<GapDashboardSummaryResponse>(
      `/gaps/dashboard?include_synthetic=${String(includeSynthetic)}`
    );
  },

  listMethodologies(): Promise<GapMethodologyItem[]> {
    return apiRequest<GapMethodologyItem[]>("/gaps/methodology/versions");
  },

  createMethodology(payload: GapMethodologyCreateRequest): Promise<GapMethodologyItem> {
    return apiRequest<GapMethodologyItem>("/gaps/methodology/versions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  executeRun(payload: GapRunRequest): Promise<GapRunDetailResponse> {
    return apiRequest<GapRunDetailResponse>("/gaps/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listRuns(includeSynthetic = true, limit = 25): Promise<GapRunSummaryResponse[]> {
    return apiRequest<GapRunSummaryResponse[]>(
      `/gaps/runs?include_synthetic=${String(includeSynthetic)}&limit=${limit}`
    );
  },

  getRunDetail(runId: string): Promise<GapRunDetailResponse> {
    return apiRequest<GapRunDetailResponse>(`/gaps/runs/${runId}`);
  },

  listVillageGaps(params: {
    run_id?: string;
    region_entity_id?: string;
    facility_category_code?: string;
    finding_status?: string;
    gap_type?: string;
    severity_band?: string;
    include_synthetic?: boolean;
    page?: number;
    page_size?: number;
  }): Promise<PaginatedVillageGapsResponse> {
    const qs = new URLSearchParams();
    if (params.run_id) qs.set("run_id", params.run_id);
    if (params.region_entity_id) qs.set("region_entity_id", params.region_entity_id);
    if (params.facility_category_code) {
      qs.set("facility_category_code", params.facility_category_code);
    }
    if (params.finding_status) qs.set("finding_status", params.finding_status);
    if (params.gap_type) qs.set("gap_type", params.gap_type);
    if (params.severity_band) qs.set("severity_band", params.severity_band);
    if (params.include_synthetic !== undefined) {
      qs.set("include_synthetic", String(params.include_synthetic));
    }
    qs.set("page", String(params.page ?? 1));
    qs.set("page_size", String(params.page_size ?? 50));
    return apiRequest<PaginatedVillageGapsResponse>(`/gaps/villages?${qs.toString()}`);
  },

  getVillageGapHistory(villageId: string, includeSynthetic = true): Promise<VillageGapItem[]> {
    return apiRequest<VillageGapItem[]>(
      `/gaps/villages/${villageId}?include_synthetic=${String(includeSynthetic)}`
    );
  },

  listRegionalSummaries(params: {
    run_id?: string;
    admin_level?: string;
    include_synthetic?: boolean;
  }): Promise<RegionalGapSummaryItem[]> {
    const qs = new URLSearchParams();
    if (params.run_id) qs.set("run_id", params.run_id);
    if (params.admin_level) qs.set("admin_level", params.admin_level);
    if (params.include_synthetic !== undefined) {
      qs.set("include_synthetic", String(params.include_synthetic));
    }
    return apiRequest<RegionalGapSummaryItem[]>(`/gaps/regions?${qs.toString()}`);
  },

  getMapFeatures(params: {
    run_id?: string;
    facility_category_code?: string;
    include_synthetic?: boolean;
  }): Promise<GeoJsonFeatureCollection> {
    const qs = new URLSearchParams();
    if (params.run_id) qs.set("run_id", params.run_id);
    if (params.facility_category_code) {
      qs.set("facility_category_code", params.facility_category_code);
    }
    if (params.include_synthetic !== undefined) {
      qs.set("include_synthetic", String(params.include_synthetic));
    }
    return apiRequest<GeoJsonFeatureCollection>(`/gaps/features?${qs.toString()}`);
  },
};
