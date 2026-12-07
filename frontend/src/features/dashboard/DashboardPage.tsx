import {
  Building2,
  Compass,
  Database,
  Layers,
  MapPinOff,
  RefreshCw,
  Server,
  Shield,
  TrendingUp,
} from "lucide-react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { IntelligenceBadge } from "@/components/shared/IntelligenceBadge";
import { LoadingState } from "@/components/shared/LoadingState";
import { StatusIndicator } from "@/components/shared/StatusIndicator";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/contexts/auth-context";
import { useSystemStatus } from "@/hooks/useHealthStatus";
import { toast } from "@/hooks/useToast";
import { formatUtcTimestamp } from "@/lib/utils";
import { AnimatedNumber } from "@/components/shared/AnimatedNumber";
import { accessibilityService } from "@/services/accessibilityService";
import { ApiClientError } from "@/services/apiClient";
import { gapService } from "@/services/gapService";
import { geoService } from "@/services/geoService";
import { infraService } from "@/services/infraService";

export function DashboardPage() {
  const { user } = useAuth();
  const { data, isLoading, isError, error, refetch, isFetching } = useSystemStatus();

  const geoStatusQuery = useQuery({
    queryKey: ["dashboard", "geo-status"],
    queryFn: () => geoService.getStatus(),
  });
  const infraSummaryQuery = useQuery({
    queryKey: ["dashboard", "infra-summary"],
    queryFn: () => infraService.getSummary(false),
  });
  const accSummaryQuery = useQuery({
    queryKey: ["dashboard", "acc-summary"],
    queryFn: () => accessibilityService.getDashboardSummary(false),
  });
  const gapSummaryQuery = useQuery({
    queryKey: ["dashboard", "gap-summary"],
    queryFn: () => gapService.getDashboard(false),
  });

  const hasPilotData =
    (geoStatusQuery.data?.official_entities ?? 0) > 0 ||
    (infraSummaryQuery.data?.total_facilities ?? 0) > 0;

  const handleRefresh = async () => {
    const result = await refetch();
    if (result.isSuccess) {
      toast({
        title: "System status refreshed",
        description: `Backend status: ${result.data.status.toUpperCase()}`,
        variant: result.data.status === "ok" ? "success" : "warning",
      });
    } else {
      toast({
        title: "Refresh failed",
        description: "Could not reach FastAPI backend.",
        variant: "destructive",
      });
    }
  };

  const errorMessage =
    error instanceof ApiClientError
      ? error.message
      : "Unexpected error while querying FastAPI system status.";
  const errorCode = error instanceof ApiClientError ? error.code : undefined;

  return (
    <div className="gl-page space-y-6">
      {/* Welcome Banner */}
      <Card>
        <CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge>Phase 10 · Operational Baseline</Badge>
              <Badge variant="secondary">{user?.roles[0]?.display_name ?? "Viewer"}</Badge>
              <Badge variant="secondary">Pilot District: Khordha, Odisha</Badge>
            </div>
            <CardTitle className="mt-2.5 text-xl font-semibold">
              Welcome to the GramLens Workspace
              {user?.full_name ? `, ${user.full_name}` : ""}
            </CardTitle>
            <CardDescription className="mt-1 max-w-2xl text-xs sm:text-sm">
              Authenticated workspace backed by Supabase Auth, FastAPI JWKS/RBAC enforcement, and
              PostgreSQL + PostGIS. Manage facilities in{" "}
              <Link to="/app/infrastructure" className="font-medium text-primary hover:underline">
                Infrastructure Registry
              </Link>
              , inspect condition in{" "}
              <Link to="/app/assessments" className="font-medium text-primary hover:underline">
                Assessments
              </Link>
              , view{" "}
              <Link to="/app/villages" className="font-medium text-primary hover:underline">
                Village Profiles
              </Link>
              , evaluate road reachability in{" "}
              <Link to="/app/accessibility" className="font-medium text-primary hover:underline">
                Accessibility
              </Link>
              , and audit deficiencies in{" "}
              <Link to="/app/gaps" className="font-medium text-primary hover:underline">
                Gap Intelligence
              </Link>
              , plus generate{" "}
              <Link to="/app/recommendations" className="font-medium text-primary hover:underline">
                Recommendations &amp; Simulations
              </Link>
              , and run deterministic budget planning in the Phase 9 workspace. Scoped plan
              snapshots, explicit constraints, and source-backed fiscal-year schedules are
              supported; project execution and globally optimal MILP planning are not.
              See{" "}
              <Link to="/app/developers" className="font-medium text-primary hover:underline">
                Development Team
              </Link>
              .
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={isFetching}
            className="shrink-0"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? "animate-spin" : ""}`} />
            {isFetching ? "Refreshing..." : "Refresh Status"}
          </Button>
        </CardHeader>
      </Card>

      {/* Live Backend & PostGIS System Status */}
      <section aria-labelledby="system-status-heading" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 id="system-status-heading" className="text-sm font-semibold tracking-tight">
            Live Backend &amp; Spatial Database Status
          </h2>
          {data ? (
            <span className="tabular-nums-mono text-[11px] text-muted-foreground">
              Checked: {formatUtcTimestamp(data.timestamp)}
            </span>
          ) : null}
        </div>

        {isLoading ? (
          <Card className="p-5">
            <LoadingState rows={3} />
          </Card>
        ) : isError || !data ? (
          <ErrorState
            title="Backend API Unreachable"
            message={errorMessage}
            code={errorCode}
            onRetry={handleRefresh}
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-3">
            <Card>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
                    <Server className="h-3.5 w-3.5" />
                    FastAPI Application
                  </span>
                  <StatusIndicator
                    tone={data.status === "ok" ? "healthy" : "warning"}
                    label={data.status === "ok" ? "Connected" : "Degraded"}
                  />
                </div>
                <CardTitle className="tabular-nums-mono pt-1 text-base">{data.version}</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                <div>Service: {data.service}</div>
                <div className="mt-1">{data.pilot_district_status}</div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
                    <Database className="h-3.5 w-3.5" />
                    PostgreSQL + PostGIS
                  </span>
                  <StatusIndicator
                    tone={
                      data.database.status === "healthy"
                        ? "healthy"
                        : data.database.status === "degraded"
                          ? "warning"
                          : "unavailable"
                    }
                    label={
                      data.database.postgis_enabled
                        ? `PostGIS ${data.database.postgis_version ?? "Active"}`
                        : "Unavailable"
                    }
                  />
                </div>
                <CardTitle className="pt-1 text-base">
                  {data.database.database_connected ? "Connected" : "Disconnected"}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                <p>{data.database.message}</p>
                <p className="mt-1">
                  Schema Ready: {data.database.foundation_schema_ready ? "Yes" : "Pending Migration"}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
                    <Shield className="h-3.5 w-3.5" />
                    Auth &amp; RBAC
                  </span>
                  <StatusIndicator
                    tone={data.auth_boundary.auth_enabled ? "healthy" : "warning"}
                    label={data.auth_boundary.auth_enabled ? "Active" : "Disabled"}
                  />
                </div>
                <CardTitle className="pt-1 text-base">Supabase Auth + FastAPI RBAC</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                <div>Enforcement: FastAPI Server-Side RBAC</div>
                <div className="mt-1">
                  Account Status: <span className="capitalize">{user?.account_status ?? "active"}</span>
                </div>
              </CardContent>
            </Card>
          </div>
        )}
      </section>

      {/* Three Intelligence Level Entry Points */}
      <section aria-labelledby="intelligence-entry-heading" className="space-y-3">
        <h2 id="intelligence-entry-heading" className="text-sm font-semibold tracking-tight">
          Intelligence Pillars
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          <Card className="flex flex-col justify-between">
            <CardHeader>
              <div className="flex items-center justify-between">
                <Building2 className="h-4 w-4 text-blue-600 dark:text-primary" />
                <Badge variant="secondary">Phases 4–5</Badge>
              </div>
              <CardTitle className="pt-2">Village Intelligence</CardTitle>
              <CardDescription>
                Village profiles, facility inventories, condition grades, and capacity utilization.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Button variant="outline" size="sm" className="w-full" asChild>
                <Link to="/app/villages">Open Village Profiles</Link>
              </Button>
            </CardContent>
          </Card>

          <Card className="flex flex-col justify-between">
            <CardHeader>
              <div className="flex items-center justify-between">
                <Compass className="h-4 w-4 text-primary" />
                <Badge variant="secondary">Phases 3, 6–7</Badge>
              </div>
              <CardTitle className="pt-2">Regional Intelligence</CardTitle>
              <CardDescription>
                Multi-layer GIS mapping, travel-time isochrones, and E2SFCA accessibility coverage.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Button variant="outline" size="sm" className="w-full" asChild>
                <Link to="/app/accessibility">Open Accessibility Analysis</Link>
              </Button>
            </CardContent>
          </Card>

          <Card className="flex flex-col justify-between">
            <CardHeader>
              <div className="flex items-center justify-between">
                <TrendingUp className="h-4 w-4 text-emerald-600" />
                <Badge variant="secondary">Phases 8–9 · Active</Badge>
              </div>
              <CardTitle className="pt-2">Recommendations &amp; Planning</CardTitle>
              <CardDescription>
                Traceable candidate interventions, counterfactual simulation, budget-constrained
                optimization, and multi-year development roadmaps.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Button variant="outline" size="sm" className="w-full" asChild>
                <Link to="/app/recommendations">Open Recommendations Workspace</Link>
              </Button>
            </CardContent>
          </Card>
        </div>
      </section>

      {/* Live Khordha Pilot Intelligence Overview or Empty State */}
      {hasPilotData ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-primary" />
                <CardTitle>Khordha District Pilot Data Active (LGD 386)</CardTitle>
              </div>
              <Badge variant="default">Real Non-Synthetic Records Active</Badge>
            </div>
            <CardDescription>
              Reconciled 5-GP Khordha pilot telemetry loaded into PostGIS with source provenance,
              Census 2011 (`official_outdated`) population baselines, and `user_submitted` OSM assets.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-md border border-border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">Official Geo Entities</div>
                <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
                  <AnimatedNumber value={geoStatusQuery.data?.official_entities ?? 0} />
                </div>
                <div className="mt-0.5 text-[11px] text-muted-foreground">
                  {geoStatusQuery.data?.counts_by_level?.village ?? 0} villages across 5 pilot GPs
                </div>
              </div>
              <div className="rounded-md border border-border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">Infrastructure Facilities</div>
                <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
                  <AnimatedNumber value={infraSummaryQuery.data?.total_facilities ?? 0} />
                </div>
                <div className="mt-0.5 text-[11px] text-muted-foreground">
                  OSM POIs (`user_submitted`, pending verification)
                </div>
              </div>
              <div className="rounded-md border border-border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">Road Network Segments</div>
                <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
                  <AnimatedNumber value={accSummaryQuery.data?.total_road_segments ?? 0} />
                </div>
                <div className="mt-0.5 text-[11px] text-muted-foreground">
                  {accSummaryQuery.data?.total_road_datasets ?? 0} datasets (O-RAMS + OSM)
                </div>
              </div>
              <div className="rounded-md border border-border bg-muted/30 p-3">
                <div className="text-xs text-muted-foreground">Gap Evaluations</div>
                <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
                  <AnimatedNumber
                    value={
                      (gapSummaryQuery.data?.latest_run?.summary?.total_evaluations as
                        | number
                        | undefined) ?? 0
                    }
                  />
                </div>
                <div className="mt-0.5 text-[11px] text-muted-foreground">
                  Suspected: {gapSummaryQuery.data?.epistemic_counts?.suspected_gap ?? 0} · Insufficient:{" "}
                  {gapSummaryQuery.data?.epistemic_counts?.insufficient_data ?? 0}
                </div>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/explore">Explore Khordha Map</Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/villages">Inspect Village Profiles</Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/gaps">Review Gap Audit</Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/recommendations">View Recommendations</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        <EmptyState
          icon={MapPinOff}
          title="No Village or Infrastructure Datasets Loaded Yet"
          description="No active real-data pilot records are available in the current API scope. The Khordha pilot remains source-governed; synthetic fixtures can be toggled explicitly inside each workspace."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/explore">Open Geographic Intelligence</Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/assessments">Open Assessments</Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/villages">Khordha Pilot Readiness</Link>
              </Button>
            </div>
          }
        />
      )}

      {/* Module Directory Overview from Live Backend */}
      {data?.modules ? (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-primary" />
              <CardTitle>Platform Module Directory</CardTitle>
            </div>
            <CardDescription>
              Reported directly by FastAPI modular monolith registry (`/api/v1/health/system`).
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-2.5 sm:grid-cols-2">
              {data.modules.map((mod) => (
                <div
                  key={mod.key}
                  className="flex items-center justify-between rounded-md border border-border bg-background px-3 py-2.5"
                >
                  <div className="min-w-0 pr-2">
                    <p className="truncate text-xs font-medium text-foreground">{mod.name}</p>
                    <div className="mt-1 flex items-center gap-2">
                      <IntelligenceBadge level={mod.intelligence_level} />
                      <span className="tabular-nums-mono text-[10px] text-muted-foreground">
                        Phase {mod.target_phase}
                      </span>
                    </div>
                  </div>
                  <StatusIndicator
                    tone={
                      mod.status === "active"
                        ? "healthy"
                        : mod.status === "partially_complete"
                          ? "warning"
                          : "neutral"
                    }
                    label={
                      mod.status === "partially_complete"
                        ? "Partially Complete"
                        : mod.status === "active"
                          ? "Active"
                          : "Planned"
                    }
                  />
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
