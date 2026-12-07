import { apiRequest } from "@/services/apiClient";
import type {
  AccountStatus,
  AdminUserItem,
  AdminUserUpdatePayload,
  AuditLogItem,
  OrganizationCreatePayload,
  OrganizationSummary,
  PaginatedResponse,
  RoleSummary,
} from "@/types/api";

export interface ListUsersParams {
  page?: number;
  pageSize?: number;
  search?: string;
  accountStatus?: AccountStatus | "";
  role?: string;
}

export const adminService = {
  listRoles: () => apiRequest<RoleSummary[]>("/admin/roles"),

  listUsers: (params: ListUsersParams = {}) => {
    const query = new URLSearchParams();
    if (params.page) query.set("page", String(params.page));
    if (params.pageSize) query.set("page_size", String(params.pageSize));
    if (params.search?.trim()) query.set("search", params.search.trim());
    if (params.accountStatus) query.set("account_status", params.accountStatus);
    if (params.role) query.set("role", params.role);
    const qs = query.toString();
    return apiRequest<PaginatedResponse<AdminUserItem>>(`/admin/users${qs ? `?${qs}` : ""}`);
  },

  getUser: (userId: string) => apiRequest<AdminUserItem>(`/admin/users/${userId}`),

  updateUser: (userId: string, payload: AdminUserUpdatePayload) =>
    apiRequest<AdminUserItem>(`/admin/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  assignRoles: (userId: string, roleNames: string[]) =>
    apiRequest<AdminUserItem>(`/admin/users/${userId}/roles`, {
      method: "PATCH",
      body: JSON.stringify({ role_names: roleNames }),
    }),

  updateStatus: (userId: string, accountStatus: AccountStatus, reason?: string) =>
    apiRequest<AdminUserItem>(`/admin/users/${userId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ account_status: accountStatus, reason: reason || null }),
    }),

  listOrganizations: (page = 1, pageSize = 20) =>
    apiRequest<PaginatedResponse<OrganizationSummary>>(
      `/admin/organizations?page=${page}&page_size=${pageSize}`
    ),

  createOrganization: (payload: OrganizationCreatePayload) =>
    apiRequest<OrganizationSummary>("/admin/organizations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listAuditLogs: (page = 1, pageSize = 25) =>
    apiRequest<PaginatedResponse<AuditLogItem>>(
      `/admin/audit-logs?page=${page}&page_size=${pageSize}`
    ),
};
