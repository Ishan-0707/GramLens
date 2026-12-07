import { apiDownload, apiRequest } from "@/services/apiClient";

export interface DevelopmentReport {
  report_type: string;
  scope: Record<string, string | null>;
  summary?: Record<string, unknown>;
  regional_summaries?: Array<Record<string, unknown>>;
  population?: Array<Record<string, unknown>>;
  facilities?: Array<Record<string, unknown>>;
  gaps?: Array<Record<string, unknown>>;
  recommendations?: Array<Record<string, unknown>>;
  evidence_and_limitations?: string[];
  limitations?: string[];
}

export const reportingService = {
  get: (scopeType: string, scopeId?: string) =>
    apiRequest<DevelopmentReport>(
      `/reports/${scopeType}${scopeId ? `?scope_id=${encodeURIComponent(scopeId)}` : ""}`
    ),
  downloadExcel: (scopeType: string, scopeId?: string) =>
    apiDownload(
      `/reports/${scopeType}/excel${scopeId ? `?scope_id=${encodeURIComponent(scopeId)}` : ""}`,
      `gramlens-${scopeType}-report.xlsx`
    ),
  downloadPdf: (scopeType: string, scopeId?: string) =>
    apiDownload(
      `/reports/${scopeType}/pdf${scopeId ? `?scope_id=${encodeURIComponent(scopeId)}` : ""}`,
      `gramlens-${scopeType}-report.pdf`
    ),
};
