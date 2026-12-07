import { useQuery } from "@tanstack/react-query";

import { healthService } from "@/services/healthService";

export const healthQueryKeys = {
  all: ["health"] as const,
  liveness: ["health", "liveness"] as const,
  database: ["health", "database"] as const,
  system: ["health", "system"] as const,
  version: ["health", "version"] as const,
};

export function useSystemStatus() {
  return useQuery({
    queryKey: healthQueryKeys.system,
    queryFn: healthService.getSystemStatus,
    retry: 1,
    refetchOnWindowFocus: false,
  });
}

export function useLivenessHealth() {
  return useQuery({
    queryKey: healthQueryKeys.liveness,
    queryFn: healthService.getLiveness,
    retry: 1,
    refetchOnWindowFocus: false,
  });
}

export function useVersionMeta() {
  return useQuery({
    queryKey: healthQueryKeys.version,
    queryFn: healthService.getVersionMeta,
    retry: 1,
    refetchOnWindowFocus: false,
  });
}
