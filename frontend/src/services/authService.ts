import { apiRequest } from "@/services/apiClient";
import type {
  AuthenticatedUser,
  AuthStatusResponse,
  ProfileUpdatePayload,
} from "@/types/api";

export const authService = {
  getAuthStatus: () => apiRequest<AuthStatusResponse>("/auth/status", { skipAuth: true }),
  getMe: (accessTokenOverride?: string) =>
    apiRequest<AuthenticatedUser>("/auth/me", { accessTokenOverride }),
  updateMe: (payload: ProfileUpdatePayload) =>
    apiRequest<AuthenticatedUser>("/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};
