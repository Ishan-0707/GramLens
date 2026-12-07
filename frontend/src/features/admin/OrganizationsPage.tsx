import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Plus } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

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
import { adminService } from "@/services/adminService";
import { ApiClientError } from "@/services/apiClient";

const orgSchema = z.object({
  name: z.string().min(2, "Organization name is required"),
  slug: z
    .string()
    .min(2, "Slug is required")
    .regex(/^[a-z0-9-]+$/, "Use lowercase letters, numbers, and hyphens only"),
  org_type: z.enum(["state_dept", "district_office", "block_office", "partner"]),
  region_code: z.string().optional(),
});

type OrgFormValues = z.infer<typeof orgSchema>;

export function OrganizationsPage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = React.useState(false);

  const canManageOrgs = hasPermission("orgs:manage");
  const orgsQuery = useQuery({
    queryKey: ["admin", "organizations"],
    queryFn: () => adminService.listOrganizations(1, 50),
  });

  const form = useForm<OrgFormValues>({
    resolver: zodResolver(orgSchema),
    defaultValues: { name: "", slug: "", org_type: "district_office", region_code: "" },
  });

  const createMutation = useMutation({
    mutationFn: (values: OrgFormValues) =>
      adminService.createOrganization({
        name: values.name,
        slug: values.slug,
        org_type: values.org_type,
        region_code: values.region_code || null,
      }),
    onSuccess: (created) => {
      toast({
        title: "Organization created",
        description: `${created.name} (${created.slug})`,
        variant: "success",
      });
      form.reset();
      setCreateOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["admin", "organizations"] });
    },
    onError: (err) => {
      toast({
        title: "Creation failed",
        description: err instanceof ApiClientError ? err.message : "Could not create organization.",
        variant: "destructive",
      });
    },
  });

  return (
    <div className="gl-page space-y-5">
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="text-lg">Administrative Organizations</CardTitle>
            <CardDescription>
              State departments, district collectorates, and block offices using GramLens.
            </CardDescription>
          </div>
          {canManageOrgs ? (
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              New Organization
            </Button>
          ) : null}
        </CardHeader>

        <CardContent>
          {orgsQuery.isLoading ? (
            <LoadingState rows={3} />
          ) : orgsQuery.isError ? (
            <ErrorState
              title="Failed to load organizations"
              message={
                orgsQuery.error instanceof ApiClientError
                  ? orgsQuery.error.message
                  : "Unable to query organizations."
              }
              onRetry={() => void orgsQuery.refetch()}
            />
          ) : !orgsQuery.data || orgsQuery.data.items.length === 0 ? (
            <EmptyState
              icon={Building2}
              title="No organizations created yet"
              description="Create an administrative organization to associate planners with district or block workspaces."
            />
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              {orgsQuery.data.items.map((org) => (
                <div
                  key={org.id}
                  className="flex items-start justify-between rounded-md border border-border bg-background p-3.5"
                >
                  <div>
                    <div className="text-sm font-semibold text-foreground">{org.name}</div>
                    <div className="tabular-nums-mono mt-0.5 text-[11px] text-muted-foreground">
                      {org.slug} &bull; {org.org_type}
                    </div>
                    {org.region_code ? (
                      <Badge variant="outline" className="tabular-nums-mono mt-2">
                        Region: {org.region_code}
                      </Badge>
                    ) : null}
                  </div>
                  <StatusIndicator
                    tone={org.is_active ? "healthy" : "neutral"}
                    label={org.is_active ? "Active" : "Inactive"}
                  />
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create Organization</DialogTitle>
            <DialogDescription>Register an administrative tenant workspace.</DialogDescription>
          </DialogHeader>
          <form
            onSubmit={form.handleSubmit((vals) => createMutation.mutate(vals))}
            className="space-y-3 pt-2"
          >
            <div>
              <label htmlFor="org-name" className="block text-xs font-medium">
                Organization Name
              </label>
              <Input id="org-name" className="mt-1" {...form.register("name")} />
              {form.formState.errors.name ? (
                <p className="mt-1 text-[11px] text-destructive">
                  {form.formState.errors.name.message}
                </p>
              ) : null}
            </div>
            <div>
              <label htmlFor="org-slug" className="block text-xs font-medium">
                Slug
              </label>
              <Input
                id="org-slug"
                placeholder="district-planning-cell"
                className="mt-1"
                {...form.register("slug")}
              />
              {form.formState.errors.slug ? (
                <p className="mt-1 text-[11px] text-destructive">
                  {form.formState.errors.slug.message}
                </p>
              ) : null}
            </div>
            <div>
              <label htmlFor="org-type" className="block text-xs font-medium">
                Organization Type
              </label>
              <select
                id="org-type"
                className="mt-1 h-9 w-full rounded-md border border-input bg-card px-3 text-xs"
                {...form.register("org_type")}
              >
                <option value="district_office">District Office</option>
                <option value="block_office">Block Office</option>
                <option value="state_dept">State Department</option>
                <option value="partner">Technical Partner</option>
              </select>
            </div>
            <div>
              <label htmlFor="org-region" className="block text-xs font-medium">
                Region Code (Optional)
              </label>
              <Input id="org-region" className="mt-1" {...form.register("region_code")} />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={createMutation.isPending}>
                Create
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
