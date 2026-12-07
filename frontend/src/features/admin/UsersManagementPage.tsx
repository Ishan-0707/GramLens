import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Search, Shield, UserCheck, UserCog, Users, UserX } from "lucide-react";
import * as React from "react";

import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { StatusIndicator } from "@/components/shared/StatusIndicator";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { toast } from "@/hooks/useToast";
import { formatUtcTimestamp } from "@/lib/utils";
import { adminService } from "@/services/adminService";
import { ApiClientError } from "@/services/apiClient";
import type { AccountStatus, AdminUserItem } from "@/types/api";

export function UsersManagementPage() {
  const { user: currentUser, hasPermission } = useAuth();
  const queryClient = useQueryClient();

  const [page, setPage] = React.useState(1);
  const [search, setSearch] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState<AccountStatus | "">("");
  const [roleFilter, setRoleFilter] = React.useState("");

  const [inspectedUser, setInspectedUser] = React.useState<AdminUserItem | null>(null);
  const [roleTargetUser, setRoleTargetUser] = React.useState<AdminUserItem | null>(null);
  const [selectedRole, setSelectedRole] = React.useState<string>("");

  const canManageUsers = hasPermission("users:manage");
  const canAssignRoles = hasPermission("roles:assign");

  const usersQuery = useQuery({
    queryKey: ["admin", "users", page, search, statusFilter, roleFilter],
    queryFn: () =>
      adminService.listUsers({
        page,
        pageSize: 15,
        search,
        accountStatus: statusFilter,
        role: roleFilter,
      }),
  });

  const rolesQuery = useQuery({
    queryKey: ["admin", "roles"],
    queryFn: () => adminService.listRoles(),
  });

  const assignRoleMutation = useMutation({
    mutationFn: ({ userId, roleName }: { userId: string; roleName: string }) =>
      adminService.assignRoles(userId, [roleName]),
    onSuccess: (updated) => {
      toast({
        title: "Role updated",
        description: `${updated.email} assigned role ${updated.roles[0]?.display_name ?? ""}`,
        variant: "success",
      });
      setRoleTargetUser(null);
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
    },
    onError: (err) => {
      toast({
        title: "Role assignment failed",
        description: err instanceof ApiClientError ? err.message : "Operation rejected.",
        variant: "destructive",
      });
    },
  });

  const updateStatusMutation = useMutation({
    mutationFn: ({ userId, accountStatus }: { userId: string; accountStatus: AccountStatus }) =>
      adminService.updateStatus(userId, accountStatus),
    onSuccess: (updated) => {
      toast({
        title: "Account status updated",
        description: `${updated.email} is now ${updated.account_status}.`,
        variant: updated.account_status === "active" ? "success" : "warning",
      });
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
    },
    onError: (err) => {
      toast({
        title: "Status update failed",
        description: err instanceof ApiClientError ? err.message : "Operation rejected.",
        variant: "destructive",
      });
    },
  });

  const openRoleDialog = (target: AdminUserItem) => {
    setRoleTargetUser(target);
    setSelectedRole(target.roles[0]?.name ?? "viewer");
  };

  return (
    <div className="gl-page space-y-5">
      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle className="text-lg">User Management</CardTitle>
              <CardDescription>
                Inspect provisioned GramLens accounts, manage RBAC roles, and control account status.
              </CardDescription>
            </div>
            {usersQuery.data ? (
              <Badge variant="secondary" className="tabular-nums-mono self-start">
                {usersQuery.data.total} total accounts
              </Badge>
            ) : null}
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {/* Filters */}
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                aria-label="Search users"
                placeholder="Search by name or email..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="pl-8"
              />
            </div>

            <select
              aria-label="Filter by account status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as AccountStatus | "");
                setPage(1);
              }}
              className="h-9 rounded-md border border-input bg-card px-3 text-xs text-foreground"
            >
              <option value="">All account statuses</option>
              <option value="active">Active</option>
              <option value="suspended">Suspended</option>
              <option value="disabled">Disabled</option>
            </select>

            <select
              aria-label="Filter by role"
              value={roleFilter}
              onChange={(e) => {
                setRoleFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-md border border-input bg-card px-3 text-xs text-foreground"
            >
              <option value="">All roles</option>
              {(rolesQuery.data ?? []).map((r) => (
                <option key={r.id} value={r.name}>
                  {r.display_name}
                </option>
              ))}
            </select>
          </div>

          {/* Directory Table */}
          {usersQuery.isLoading ? (
            <LoadingState rows={4} />
          ) : usersQuery.isError ? (
            <ErrorState
              title="Failed to load users"
              message={
                usersQuery.error instanceof ApiClientError
                  ? usersQuery.error.message
                  : "Unable to query administrative user directory."
              }
              code={usersQuery.error instanceof ApiClientError ? usersQuery.error.code : undefined}
              onRetry={() => void usersQuery.refetch()}
            />
          ) : !usersQuery.data || usersQuery.data.items.length === 0 ? (
            <EmptyState
              icon={Users}
              title="No matching users found"
              description="No user accounts matched the active filters, or no users have been provisioned yet."
            />
          ) : (
            <div className="overflow-x-auto rounded-md border border-border">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="border-b border-border bg-muted/50 text-[11px] uppercase tracking-wider text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5 font-medium">User</th>
                    <th className="px-3 py-2.5 font-medium">Role</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-3 py-2.5 font-medium">Organization</th>
                    <th className="px-3 py-2.5 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border bg-card">
                  {usersQuery.data.items.map((item) => {
                    const isSelf = item.id === currentUser?.id;
                    const primaryRole = item.roles[0];
                    return (
                      <tr key={item.id} className="hover:bg-muted/30">
                        <td className="px-3 py-2.5">
                          <div className="font-medium text-foreground">
                            {item.full_name || "Unnamed User"}{" "}
                            {isSelf ? (
                              <Badge variant="outline" className="ml-1 text-[10px]">
                                You
                              </Badge>
                            ) : null}
                          </div>
                          <div className="text-[11px] text-muted-foreground">{item.email}</div>
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge variant="secondary">
                            {primaryRole ? primaryRole.display_name : "Unassigned"}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5">
                          <StatusIndicator
                            tone={
                              item.account_status === "active"
                                ? "healthy"
                                : item.account_status === "suspended"
                                  ? "warning"
                                  : "unavailable"
                            }
                            label={item.account_status}
                          />
                        </td>
                        <td className="px-3 py-2.5 text-muted-foreground">
                          {item.organization ? item.organization.name : "Unassigned"}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="flex justify-end gap-1.5">
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setInspectedUser(item)}
                              aria-label={`Inspect ${item.email}`}
                            >
                              <Eye className="h-3.5 w-3.5" />
                            </Button>
                            {canAssignRoles ? (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={isSelf}
                                title={
                                  isSelf
                                    ? "Administrators cannot modify their own roles"
                                    : "Assign role"
                                }
                                onClick={() => openRoleDialog(item)}
                              >
                                <UserCog className="h-3.5 w-3.5" />
                                Role
                              </Button>
                            ) : null}
                            {canManageUsers ? (
                              item.account_status === "active" ? (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={isSelf || updateStatusMutation.isPending}
                                  title={
                                    isSelf
                                      ? "Administrators cannot suspend their own account"
                                      : "Suspend account"
                                  }
                                  onClick={() =>
                                    updateStatusMutation.mutate({
                                      userId: item.id,
                                      accountStatus: "suspended",
                                    })
                                  }
                                >
                                  <UserX className="h-3.5 w-3.5 text-amber-600" />
                                  Suspend
                                </Button>
                              ) : (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={isSelf || updateStatusMutation.isPending}
                                  onClick={() =>
                                    updateStatusMutation.mutate({
                                      userId: item.id,
                                      accountStatus: "active",
                                    })
                                  }
                                >
                                  <UserCheck className="h-3.5 w-3.5 text-emerald-600" />
                                  Activate
                                </Button>
                              )
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {usersQuery.data && usersQuery.data.total > 0 ? (
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>
                Page {usersQuery.data.page} &bull; Showing {usersQuery.data.items.length} of{" "}
                {usersQuery.data.total}
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!usersQuery.data.has_next}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* User Detail Dialog */}
      <Dialog open={Boolean(inspectedUser)} onOpenChange={(open) => !open && setInspectedUser(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{inspectedUser?.full_name || inspectedUser?.email}</DialogTitle>
            <DialogDescription>{inspectedUser?.email}</DialogDescription>
          </DialogHeader>
          {inspectedUser ? (
            <dl className="mt-2 grid grid-cols-2 gap-3 text-xs">
              <div>
                <dt className="text-muted-foreground">Account Status</dt>
                <dd className="mt-0.5 font-medium capitalize">{inspectedUser.account_status}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Role</dt>
                <dd className="mt-0.5 font-medium">
                  {inspectedUser.roles.map((r) => r.display_name).join(", ") || "None"}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Designation</dt>
                <dd className="mt-0.5 font-medium">{inspectedUser.designation || "—"}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Region Scope Code</dt>
                <dd className="tabular-nums-mono mt-0.5 font-medium">
                  {inspectedUser.assigned_region_code || "Unscoped"}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Last Login</dt>
                <dd className="mt-0.5">
                  {inspectedUser.last_login_at
                    ? formatUtcTimestamp(inspectedUser.last_login_at)
                    : "Never"}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Supabase Subject</dt>
                <dd className="tabular-nums-mono mt-0.5 truncate text-[11px]">
                  {inspectedUser.supabase_user_id}
                </dd>
              </div>
            </dl>
          ) : null}
        </DialogContent>
      </Dialog>

      {/* Role Assignment Dialog */}
      <Dialog open={Boolean(roleTargetUser)} onOpenChange={(open) => !open && setRoleTargetUser(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-primary" />
              Assign RBAC Role
            </DialogTitle>
            <DialogDescription>
              Update authorization role for {roleTargetUser?.email}. Enforced server-side by FastAPI.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 pt-2">
            <div>
              <label htmlFor="role-select" className="block text-xs font-medium">
                Select Role
              </label>
              <select
                id="role-select"
                value={selectedRole}
                onChange={(e) => setSelectedRole(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-input bg-card px-3 text-xs"
              >
                {(rolesQuery.data ?? []).map((r) => (
                  <option key={r.id} value={r.name}>
                    {r.display_name} (Level {r.hierarchy_level})
                  </option>
                ))}
              </select>
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setRoleTargetUser(null)}>
                Cancel
              </Button>
              <Button
                size="sm"
                disabled={assignRoleMutation.isPending || !roleTargetUser}
                onClick={() => {
                  if (roleTargetUser) {
                    assignRoleMutation.mutate({
                      userId: roleTargetUser.id,
                      roleName: selectedRole,
                    });
                  }
                }}
              >
                Save Role
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
