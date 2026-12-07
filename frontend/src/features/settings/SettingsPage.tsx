import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { Info, Loader2, ShieldCheck, User } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { useVersionMeta } from "@/hooks/useHealthStatus";
import { toast } from "@/hooks/useToast";
import { ApiClientError, getApiBaseUrl } from "@/services/apiClient";
import { authService } from "@/services/authService";

const profileSchema = z.object({
  full_name: z.string().min(1, "Full name is required").max(160),
  phone: z.string().max(32).optional(),
  designation: z.string().max(120).optional(),
});

type ProfileFormValues = z.infer<typeof profileSchema>;

export function SettingsPage() {
  const { user, hasPermission, refreshProfile } = useAuth();
  const canUpdateProfile = hasPermission("profile:update");
  const isPublicDemo = user?.roles.some((role) => role.name === "public_demo") ?? false;
  const { data, isLoading, isError, refetch } = useVersionMeta();

  const form = useForm<ProfileFormValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      full_name: user?.full_name ?? "",
      phone: user?.phone ?? "",
      designation: user?.designation ?? "",
    },
  });

  React.useEffect(() => {
    if (user) {
      form.reset({
        full_name: user.full_name,
        phone: user.phone ?? "",
        designation: user.designation ?? "",
      });
    }
  }, [form, user]);

  const updateMutation = useMutation({
    mutationFn: (values: ProfileFormValues) =>
      authService.updateMe({
        full_name: values.full_name,
        phone: values.phone || null,
        designation: values.designation || null,
      }),
    onSuccess: async () => {
      await refreshProfile();
      toast({
        title: "Profile saved",
        description: "Your GramLens profile details have been updated.",
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Update failed",
        description: err instanceof ApiClientError ? err.message : "Could not save profile.",
        variant: "destructive",
      });
    },
  });

  return (
    <div className="gl-page space-y-5">
      {/* User Profile Card */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <User className="h-4 w-4 text-primary" />
              <CardTitle className="text-lg">My Profile</CardTitle>
            </div>
            {user?.roles.map((r) => (
              <Badge key={r.id} variant="secondary">
                {r.display_name}
              </Badge>
            ))}
          </div>
          <CardDescription>
            Update permitted profile information. Roles, organization assignment, and account status
            are managed strictly by authorized administrators.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {!canUpdateProfile ? (
            <p className="rounded-md border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
              {isPublicDemo
                ? "Public Demo accounts are read-only. Profile changes are disabled."
                : "Your assigned role does not permit profile changes."}
            </p>
          ) : null}
          <form
            onSubmit={form.handleSubmit((vals) => updateMutation.mutate(vals))}
            className="grid gap-4 sm:grid-cols-2"
          >
            <div>
              <label htmlFor="profile-email" className="block text-xs font-medium text-muted-foreground">
                Email (Supabase Auth)
              </label>
              <Input
                id="profile-email"
                value={user?.email ?? ""}
                disabled
                className="mt-1 bg-muted/50"
              />
            </div>

            <div>
              <label htmlFor="profile-name" className="block text-xs font-medium text-foreground">
                Full Name
              </label>
              <Input
                id="profile-name"
                className="mt-1"
                disabled={!canUpdateProfile}
                {...form.register("full_name")}
              />
              {form.formState.errors.full_name ? (
                <p className="mt-1 text-[11px] text-destructive">
                  {form.formState.errors.full_name.message}
                </p>
              ) : null}
            </div>

            <div>
              <label htmlFor="profile-designation" className="block text-xs font-medium text-foreground">
                Designation
              </label>
              <Input
                id="profile-designation"
                placeholder="e.g., Block Planning Officer"
                className="mt-1"
                disabled={!canUpdateProfile}
                {...form.register("designation")}
              />
            </div>

            <div>
              <label htmlFor="profile-phone" className="block text-xs font-medium text-foreground">
                Phone
              </label>
              <Input
                id="profile-phone"
                className="mt-1"
                disabled={!canUpdateProfile}
                {...form.register("phone")}
              />
            </div>

            <div className="sm:col-span-2 flex justify-end">
              <Button
                type="submit"
                size="sm"
                disabled={!canUpdateProfile || updateMutation.isPending}
              >
                {updateMutation.isPending ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Saving...
                  </>
                ) : (
                  "Save Profile"
                )}
              </Button>
            </div>
          </form>

          {user ? (
            <div className="rounded-md border border-border bg-muted/40 p-3 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-foreground">
                <ShieldCheck className="h-3.5 w-3.5 text-primary" />
                Effective Permissions ({user.permissions.length})
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {user.permissions.map((perm) => (
                  <Badge key={perm} variant="outline" className="tabular-nums-mono text-[10px]">
                    {perm}
                  </Badge>
                ))}
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* Runtime Foundation Settings */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="text-base">Platform Runtime &amp; Pilot Gate Status</CardTitle>
            <Badge variant="secondary">Read-Only</Badge>
          </div>
          <CardDescription>
            Displays non-sensitive runtime configuration and Phase 0.2 governance boundaries.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {isLoading ? (
            <LoadingState rows={2} />
          ) : isError || !data ? (
            <ErrorState
              title="Unable to fetch backend version metadata"
              message="Start FastAPI on the configured API origin to inspect runtime configuration."
              onRetry={() => refetch()}
            />
          ) : (
            <dl className="grid gap-3 text-xs sm:grid-cols-2">
              <div className="rounded-md border border-border bg-background p-3">
                <dt className="text-muted-foreground">Configured API Base URL</dt>
                <dd className="tabular-nums-mono mt-1 font-medium text-foreground">
                  {getApiBaseUrl()}
                </dd>
              </div>
              <div className="rounded-md border border-border bg-background p-3">
                <dt className="text-muted-foreground">Backend Service &amp; Version</dt>
                <dd className="tabular-nums-mono mt-1 font-medium text-foreground">
                  {data.name} ({data.version})
                </dd>
              </div>
              <div className="rounded-md border border-border bg-background p-3">
                <dt className="text-muted-foreground">Pilot Strategy</dt>
                <dd className="mt-1 font-medium text-foreground">
                  One-district pilot (Multi-district ready:{" "}
                  {data.pilot_scope.multi_district_ready ? "Yes" : "No"})
                </dd>
              </div>
              <div className="rounded-md border border-border bg-background p-3">
                <dt className="text-muted-foreground">Selected Pilot District / State</dt>
                <dd className="tabular-nums-mono mt-1 font-medium text-foreground">
                  {data.pilot_scope.district} / {data.pilot_scope.state}
                </dd>
              </div>
            </dl>
          )}

          <div className="flex items-start gap-2.5 rounded-md border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
            <span>
              Pilot district selection, hosting provider choice, and production budget are tracked
              in the Project Decision Register (`README.md`).
            </span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
