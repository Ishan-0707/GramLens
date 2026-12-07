import { apiRequest } from "@/services/apiClient";

export interface MonitoringSummary {
  district: string;
  lgd_code: string | null;
  scope_counts: Record<string, number>;
  facilities: { total: number; unverified_or_stale: number };
  population: {
    observation_count: number;
    imported_population: number | null;
    households: number | null;
    reference_year_min: number | null;
    reference_year_max: number | null;
  };
  gap_status_counts: Record<string, number>;
  recommendations: { total: number; insufficient_cost_data: number };
  historical_tracking: {
    latest_assessment_at: string | null;
    latest_gap_run_at: string | null;
  };
  implementation_status: { status: string; reason: string; allowed_states: string[] };
  alerts: Array<{ code: string; severity: string; message: string }>;
  limitations: string[];
}

export interface AssessmentHistoryItem {
  assessment_run_id: string;
  assessment_date: string;
  scope_level: string;
  geographic_entity_id: string;
  status: string;
  summary: Record<string, unknown>;
  synthetic: boolean;
}

export const monitoringService = {
  summary: (includeSynthetic = false) =>
    apiRequest<MonitoringSummary>(
      `/monitoring/summary?include_synthetic=${String(includeSynthetic)}`
    ),
  alerts: (includeSynthetic = false) =>
    apiRequest<{ alerts: MonitoringSummary["alerts"] }>(
      `/monitoring/alerts?include_synthetic=${String(includeSynthetic)}`
    ),
  assessmentHistory: (limit = 25) =>
    apiRequest<{ items: AssessmentHistoryItem[] }>(
      `/monitoring/history/assessments?limit=${limit}`
    ),
};
