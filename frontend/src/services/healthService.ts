import { apiRequest } from "@/services/apiClient";
import type {
  DatabaseHealthResponse,
  HealthResponse,
  SystemStatusResponse,
  VersionMetaResponse,
} from "@/types/api";

export const healthService = {
  getLiveness: () => apiRequest<HealthResponse>("/health"),
  getDatabaseHealth: () => apiRequest<DatabaseHealthResponse>("/health/database"),
  getSystemStatus: () => apiRequest<SystemStatusResponse>("/health/system"),
  getVersionMeta: () => apiRequest<VersionMetaResponse>("/meta/version"),
};
