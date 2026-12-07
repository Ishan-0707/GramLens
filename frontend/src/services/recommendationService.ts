import { apiRequest } from "@/services/apiClient";
import type {
  DevelopmentRecommendationItem,
  GeoJsonFeatureCollection,
  PaginatedRecommendationsResponse,
  RecommendationDashboardSummaryResponse,
  RecommendationMethodologyItem,
  RecommendationRunDetailResponse,
  RecommendationRunSummaryResponse,
  ScenarioComparisonResponse,
  SimulationAssumptionsInput,
  SimulationScenarioDetailResponse,
  SimulationScenarioSummaryResponse,
} from "@/types/api";

export const recommendationService = {
  getDashboard(includeSynthetic = true): Promise<RecommendationDashboardSummaryResponse> {
    return apiRequest<RecommendationDashboardSummaryResponse>(
      `/recommendations/dashboard?include_synthetic=${String(includeSynthetic)}`
    );
  },

  listMethodologies(): Promise<RecommendationMethodologyItem[]> {
    return apiRequest<RecommendationMethodologyItem[]>("/recommendations/methodology/versions");
  },

  createMethodology(payload: {
    version_code: string;
    name: string;
    description?: string;
    base_version_code?: string;
    cost_norms_json?: Record<string, unknown>;
    priority_weights_json?: Record<string, unknown>;
    set_as_default?: boolean;
  }): Promise<RecommendationMethodologyItem> {
    return apiRequest<RecommendationMethodologyItem>("/recommendations/methodology/versions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  generateRun(payload: {
    gap_run_id: string;
    methodology_version_code?: string;
    facility_category_code?: string;
    include_alternatives?: boolean;
  }): Promise<RecommendationRunDetailResponse> {
    return apiRequest<RecommendationRunDetailResponse>("/recommendations/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listRuns(includeSynthetic = true): Promise<RecommendationRunSummaryResponse[]> {
    return apiRequest<RecommendationRunSummaryResponse[]>(
      `/recommendations/runs?include_synthetic=${String(includeSynthetic)}`
    );
  },

  getRunDetail(runId: string): Promise<RecommendationRunDetailResponse> {
    return apiRequest<RecommendationRunDetailResponse>(`/recommendations/runs/${runId}`);
  },

  listRunItems(
    runId: string,
    params?: {
      eligibility_status?: string;
      intervention_category?: string;
      cost_status?: string;
      facility_category_code?: string;
      only_primary?: boolean;
      page?: number;
      page_size?: number;
    }
  ): Promise<PaginatedRecommendationsResponse> {
    const qs = new URLSearchParams();
    if (params?.eligibility_status) qs.set("eligibility_status", params.eligibility_status);
    if (params?.intervention_category) qs.set("intervention_category", params.intervention_category);
    if (params?.cost_status) qs.set("cost_status", params.cost_status);
    if (params?.facility_category_code) {
      qs.set("facility_category_code", params.facility_category_code);
    }
    if (params?.only_primary) qs.set("only_primary", "true");
    qs.set("page", String(params?.page ?? 1));
    qs.set("page_size", String(params?.page_size ?? 50));
    return apiRequest<PaginatedRecommendationsResponse>(
      `/recommendations/runs/${runId}/items?${qs.toString()}`
    );
  },

  getItemDetail(recommendationId: string): Promise<DevelopmentRecommendationItem> {
    return apiRequest<DevelopmentRecommendationItem>(
      `/recommendations/items/${recommendationId}`
    );
  },

  getProposedGeoJson(runId: string, includeAlternatives = false): Promise<GeoJsonFeatureCollection> {
    return apiRequest<GeoJsonFeatureCollection>(
      `/recommendations/runs/${runId}/geojson?include_alternatives=${String(includeAlternatives)}`
    );
  },

  createScenario(payload: {
    recommendation_run_id: string;
    name: string;
    description?: string;
    items: Array<{
      recommendation_id: string;
      custom_scale_factor?: number;
      custom_cost_override_inr?: number | null;
      notes?: string;
    }>;
    assumptions: SimulationAssumptionsInput;
    resolve_mutual_exclusion?: boolean;
  }): Promise<SimulationScenarioDetailResponse> {
    return apiRequest<SimulationScenarioDetailResponse>("/scenarios", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listScenarios(includeSynthetic = true): Promise<SimulationScenarioSummaryResponse[]> {
    return apiRequest<SimulationScenarioSummaryResponse[]>(
      `/scenarios?include_synthetic=${String(includeSynthetic)}`
    );
  },

  getScenarioDetail(scenarioId: string): Promise<SimulationScenarioDetailResponse> {
    return apiRequest<SimulationScenarioDetailResponse>(`/scenarios/${scenarioId}`);
  },

  compareScenarios(scenarioAId: string, scenarioBId: string): Promise<ScenarioComparisonResponse> {
    return apiRequest<ScenarioComparisonResponse>(
      `/scenarios/compare?scenario_a=${encodeURIComponent(scenarioAId)}&scenario_b=${encodeURIComponent(scenarioBId)}`
    );
  },
};
