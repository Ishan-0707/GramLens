import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  FileSearch,
  HelpCircle,
  Info,
  Layers,
  Map as MapIcon,
  Play,
  ShieldAlert,
  Sliders,
} from "lucide-react";
import * as React from "react";

import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { MapCanvas } from "@/features/geo/MapCanvas";
import { toast } from "@/hooks/useToast";
import { accessibilityService } from "@/services/accessibilityService";
import { ApiClientError } from "@/services/apiClient";
import { gapService } from "@/services/gapService";
import { geoService } from "@/services/geoService";
import { infraService } from "@/services/infraService";
import type { FindingStatus, RegionalGapSummaryItem, VillageGapItem } from "@/types/api";

type WorkspaceTab = "overview" | "map" | "villages" | "methodology";

const FINDING_BADGE_MAP: Record<
  FindingStatus,
  { label: string; variant: "destructive" | "warning" | "secondary" | "outline" | "success" }
> = {
  confirmed_gap: { label: "Confirmed Gap", variant: "destructive" },
  suspected_gap: { label: "Suspected Gap", variant: "warning" },
  insufficient_data: { label: "Insufficient Data", variant: "secondary" },
  not_assessed: { label: "Not Assessed", variant: "outline" },
  no_identified_gap: { label: "No Identified Gap", variant: "success" },
};

const SEVERITY_BADGE_MAP: Record<string, string> = {
  critical: "bg-red-600 text-white",
  high: "bg-orange-600 text-white",
  moderate: "bg-amber-500 text-slate-950",
  low: "bg-blue-600 text-white",
  none: "bg-emerald-600 text-white",
  undetermined: "bg-slate-400 text-slate-950",
};

export function GapIntelligenceWorkspacePage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();

  const canAnalyze = hasPermission("gap:analyze");
  const canManageMethodology = hasPermission("gap:methodology:manage");

  const [activeTab, setActiveTab] = React.useState<WorkspaceTab>("overview");
  const [includeSynthetic, setIncludeSynthetic] = React.useState(true);
  const [selectedRunId, setSelectedRunId] = React.useState<string>("");
  const [filterCategory, setFilterCategory] = React.useState<string>("");
  const [filterFinding, setFilterFinding] = React.useState<string>("");
  const [filterSeverity, setFilterSeverity] = React.useState<string>("");
  const [filterRegionId, setFilterRegionId] = React.useState<string>("");
  const [selectedGapItem, setSelectedGapItem] = React.useState<VillageGapItem | null>(null);

  // Run execution options
  const [runRegionId, setRunRegionId] = React.useState<string>("");
  const [runCategory, setRunCategory] = React.useState<string>("");
  const [runMethodologyCode, setRunMethodologyCode] = React.useState<string>("v1.0-phase7-plain");
  const [runAccId, setRunAccId] = React.useState<string>("");

  // Methodology clone form
  const [newMethCode, setNewMethCode] = React.useState("");
  const [newMethName, setNewMethName] = React.useState("");
  const [newMethTerrain, setNewMethTerrain] = React.useState<
    "plain" | "hilly_tribal" | "coastal" | "custom"
  >("hilly_tribal");
  const [overrideHealthMaxMin, setOverrideHealthMaxMin] = React.useState("25");

  const dashboardQuery = useQuery({
    queryKey: ["gaps-dashboard", includeSynthetic],
    queryFn: () => gapService.getDashboard(includeSynthetic),
  });

  const methodologiesQuery = useQuery({
    queryKey: ["gaps-methodologies"],
    queryFn: () => gapService.listMethodologies(),
  });

  const runsQuery = useQuery({
    queryKey: ["gaps-runs", includeSynthetic],
    queryFn: () => gapService.listRuns(includeSynthetic),
  });

  const activeRunId = selectedRunId || runsQuery.data?.[0]?.id || undefined;

  const regionalQuery = useQuery({
    queryKey: ["gaps-regional", activeRunId, includeSynthetic],
    queryFn: () =>
      gapService.listRegionalSummaries({
        run_id: activeRunId,
        include_synthetic: includeSynthetic,
      }),
    enabled: Boolean(activeRunId) || (runsQuery.data?.length ?? 0) === 0,
  });

  const villageGapsQuery = useQuery({
    queryKey: [
      "gaps-villages",
      activeRunId,
      filterRegionId,
      filterCategory,
      filterFinding,
      filterSeverity,
      includeSynthetic,
    ],
    queryFn: () =>
      gapService.listVillageGaps({
        run_id: activeRunId,
        region_entity_id: filterRegionId || undefined,
        facility_category_code: filterCategory || undefined,
        finding_status: filterFinding || undefined,
        severity_band: filterSeverity || undefined,
        include_synthetic: includeSynthetic,
        page: 1,
        page_size: 100,
      }),
  });

  const gapFeaturesQuery = useQuery({
    queryKey: ["gaps-features", activeRunId, filterCategory, includeSynthetic],
    queryFn: () =>
      gapService.getMapFeatures({
        run_id: activeRunId,
        facility_category_code: filterCategory || undefined,
        include_synthetic: includeSynthetic,
      }),
    enabled: activeTab === "map",
  });

  const baseGeoFeaturesQuery = useQuery({
    queryKey: ["gaps-geo-base", includeSynthetic],
    queryFn: () =>
      geoService.getFeatures({
        includeSynthetic,
        simplified: true,
        limit: 300,
      }),
    enabled: activeTab === "map",
  });

  const categoriesQuery = useQuery({
    queryKey: ["infra-categories"],
    queryFn: () => infraService.listCategories(),
  });

  const regionsListQuery = useQuery({
    queryKey: ["gaps-geo-regions", includeSynthetic],
    queryFn: () =>
      geoService.searchEntities({
        includeSynthetic,
        pageSize: 100,
      }),
  });

  const accDashQuery = useQuery({
    queryKey: ["acc-dash-for-gaps", includeSynthetic],
    queryFn: () => accessibilityService.getDashboardSummary(includeSynthetic),
  });

  const runMutation = useMutation({
    mutationFn: () =>
      gapService.executeRun({
        region_entity_id: runRegionId || null,
        facility_category_code: runCategory || null,
        methodology_version_code: runMethodologyCode || null,
        accessibility_run_id: runAccId || null,
        include_synthetic: includeSynthetic,
      }),
    onSuccess: async (res) => {
      setSelectedRunId(res.id);
      setSelectedGapItem(res.village_gaps[0] ?? null);
      await queryClient.invalidateQueries({ queryKey: ["gaps-dashboard"] });
      await queryClient.invalidateQueries({ queryKey: ["gaps-runs"] });
      await queryClient.invalidateQueries({ queryKey: ["gaps-regional"] });
      await queryClient.invalidateQueries({ queryKey: ["gaps-villages"] });
      await queryClient.invalidateQueries({ queryKey: ["gaps-features"] });
      toast({
        title: "Gap detection completed",
        description: `Evaluated ${res.village_gaps.length} village-category records with ${res.regional_summaries.length} regional summaries.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Gap detection failed",
        description: err instanceof ApiClientError ? err.message : "Could not execute run.",
        variant: "destructive",
      });
    },
  });

  const createMethodologyMutation = useMutation({
    mutationFn: () =>
      gapService.createMethodology({
        version_code: newMethCode.trim(),
        name: newMethName.trim(),
        terrain_profile: newMethTerrain,
        base_version_code: "v1.0-phase7-plain",
        category_norms_override: {
          healthcare: { max_travel_time_minutes: Number(overrideHealthMaxMin || 25) },
        },
      }),
    onSuccess: async (created) => {
      setNewMethCode("");
      setNewMethName("");
      setRunMethodologyCode(created.version_code);
      await queryClient.invalidateQueries({ queryKey: ["gaps-methodologies"] });
      toast({
        title: "Methodology version saved",
        description: `Created norm profile ${created.version_code}.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Creation failed",
        description:
          err instanceof ApiClientError ? err.message : "Could not create methodology version.",
        variant: "destructive",
      });
    },
  });

  if (dashboardQuery.isLoading) {
    return <LoadingState rows={4} />;
  }

  if (dashboardQuery.isError || !dashboardQuery.data) {
    return (
      <ErrorState
        title="Unable to load Gap Intelligence Workspace"
        message={
          dashboardQuery.error instanceof ApiClientError
            ? dashboardQuery.error.message
            : "Check FastAPI connectivity."
        }
        onRetry={() => dashboardQuery.refetch()}
      />
    );
  }

  const dash = dashboardQuery.data;
  const epistemic = dash.epistemic_counts;

  const nonVillageRegions = (regionsListQuery.data?.items ?? []).filter(
    (e) => e.admin_level !== "village"
  );

  return (
    <div className="gl-page space-y-5">
      {/* Header Controls */}
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge>Phase 7 Active</Badge>
              <Badge variant="outline">
                Methodology: {dash.active_methodology_version ?? "v1.0-phase7-plain"}
              </Badge>
              <Badge variant="secondary">
                Khordha Non-Synthetic Geo: {String(dash.khordha_status.non_synthetic_khordha_geo_entities ?? 0)}
              </Badge>
            </div>
            <CardTitle className="mt-2 text-lg">
              Infrastructure Gap Detection &amp; Intelligence Engine
            </CardTitle>
            <CardDescription>
              Detects missing, non-operational, poor-condition, under-capacity, and inaccessible
              services with explicit distinction between confirmed gaps, suspected gaps, and
              insufficient or unassessed data.
            </CardDescription>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-xs">
              <input
                type="checkbox"
                checked={includeSynthetic}
                onChange={(e) => setIncludeSynthetic(e.target.checked)}
              />
              <span>Include Synthetic QA</span>
            </label>
          </div>
        </CardHeader>

        {/* Sub-navigation Tabs */}
        <CardContent className="border-t border-border pt-3">
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["overview", "Overview & Regional Rollups", AlertTriangle],
                ["map", "Interactive GIS Gap Map", MapIcon],
                ["villages", "Village Gaps & Evidence", FileSearch],
                ["methodology", "Methodology & Policy Norms", Sliders],
              ] as const
            ).map(([key, label, Icon]) => (
              <Button
                key={key}
                type="button"
                variant={activeTab === key ? "default" : "outline"}
                size="sm"
                onClick={() => setActiveTab(key)}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </Button>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Run Gap Detection Launcher (permission-gated) */}
      {canAnalyze ? (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Run Infrastructure Gap Detection</CardTitle>
            <CardDescription className="text-xs">
              Select target scope, terrain-aware norm profile, and optional Phase 6 accessibility
              run. Missing data is never treated as zero capacity or confirmed absence.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div>
              <label htmlFor="gap-run-region" className="block text-[11px] font-medium">
                Target Region (Optional)
              </label>
              <select
                id="gap-run-region"
                className="mt-1 w-full rounded-md border border-border bg-background px-2 py-1.5 text-xs"
                value={runRegionId}
                onChange={(e) => setRunRegionId(e.target.value)}
              >
                <option value="">All Accessible Villages</option>
                {nonVillageRegions.map((reg) => (
                  <option key={reg.id} value={reg.id}>
                    {reg.official_name} ({reg.admin_level})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="gap-run-cat" className="block text-[11px] font-medium">
                Infrastructure Sector
              </label>
              <select
                id="gap-run-cat"
                className="mt-1 w-full rounded-md border border-border bg-background px-2 py-1.5 text-xs"
                value={runCategory}
                onChange={(e) => setRunCategory(e.target.value)}
              >
                <option value="">All Seeded Categories</option>
                {(categoriesQuery.data ?? []).map((cat) => (
                  <option key={cat.id} value={cat.code}>
                    {cat.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="gap-run-meth" className="block text-[11px] font-medium">
                Policy Norm Profile
              </label>
              <select
                id="gap-run-meth"
                className="mt-1 w-full rounded-md border border-border bg-background px-2 py-1.5 text-xs"
                value={runMethodologyCode}
                onChange={(e) => setRunMethodologyCode(e.target.value)}
              >
                {(methodologiesQuery.data ?? []).map((m) => (
                  <option key={m.id} value={m.version_code}>
                    {m.version_code} ({m.terrain_profile})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="gap-run-acc" className="block text-[11px] font-medium">
                Accessibility Run Link
              </label>
              <Input
                id="gap-run-acc"
                placeholder={
                  accDashQuery.data?.latest_run_id
                    ? `Auto: ${accDashQuery.data.latest_run_id.slice(0, 8)}...`
                    : "Auto-detect latest"
                }
                value={runAccId}
                onChange={(e) => setRunAccId(e.target.value)}
                className="mt-1 h-8 text-xs"
              />
            </div>

            <div className="flex items-end">
              <Button
                type="button"
                size="sm"
                className="w-full"
                disabled={runMutation.isPending}
                onClick={() => runMutation.mutate()}
              >
                <Play className="h-3.5 w-3.5" />
                {runMutation.isPending ? "Running..." : "Execute Gap Audit"}
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Epistemic Distinction Summary Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>Confirmed Gaps</span>
              <ShieldAlert className="h-4 w-4 text-red-600" />
            </div>
            <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
              {epistemic.confirmed_gap ?? 0}
            </div>
            <p className="mt-0.5 text-[11px] text-muted-foreground">Verified evidence</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>Suspected Gaps</span>
              <AlertTriangle className="h-4 w-4 text-amber-600" />
            </div>
            <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
              {epistemic.suspected_gap ?? 0}
            </div>
            <p className="mt-0.5 text-[11px] text-muted-foreground">Outdated/unverified input</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>Insufficient Data</span>
              <HelpCircle className="h-4 w-4 text-slate-500" />
            </div>
            <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
              {epistemic.insufficient_data ?? 0}
            </div>
            <p className="mt-0.5 text-[11px] text-muted-foreground">Never treated as absent</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>Not Assessed</span>
              <Info className="h-4 w-4 text-blue-600" />
            </div>
            <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
              {epistemic.not_assessed ?? 0}
            </div>
            <p className="mt-0.5 text-[11px] text-muted-foreground">Pending field inspection</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>No Identified Gap</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            </div>
            <div className="tabular-nums-mono mt-1 text-2xl font-semibold">
              {epistemic.no_identified_gap ?? 0}
            </div>
            <p className="mt-0.5 text-[11px] text-muted-foreground">Meets active norms</p>
          </CardContent>
        </Card>
      </div>

      {/* TAB 1: Overview & Regional Rollups */}
      {activeTab === "overview" ? (
        <div className="space-y-4">
          <Card>
            <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle className="text-base">
                  Regional Gap Summaries (GP / Block / District)
                </CardTitle>
                <CardDescription className="text-xs">
                  Regional rollups explicitly expose villages with incomplete or unassessed data.
                </CardDescription>
              </div>
              {runsQuery.data && runsQuery.data.length > 0 ? (
                <select
                  aria-label="Select Gap Run History"
                  className="rounded-md border border-border bg-background px-2.5 py-1.5 text-xs"
                  value={activeRunId ?? ""}
                  onChange={(e) => setSelectedRunId(e.target.value)}
                >
                  {runsQuery.data.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.methodology_version_code} ·{" "}
                      {new Date(r.created_at).toLocaleString()}
                    </option>
                  ))}
                </select>
              ) : null}
            </CardHeader>
            <CardContent>
              {regionalQuery.isLoading ? (
                <LoadingState rows={3} />
              ) : (regionalQuery.data ?? []).length === 0 ? (
                <div className="rounded-md border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
                  No gap detection runs recorded yet. Use &ldquo;Execute Gap Audit&rdquo; above
                  once geographic and infrastructure records are loaded.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border text-[11px] text-muted-foreground">
                      <tr>
                        <th className="py-2 pr-3">Region</th>
                        <th className="py-2 pr-3">Level</th>
                        <th className="py-2 pr-3">Villages</th>
                        <th className="py-2 pr-3">Confirmed</th>
                        <th className="py-2 pr-3">Suspected</th>
                        <th className="py-2 pr-3">Insufficient / Unassessed</th>
                        <th className="py-2 pr-3">Avg Severity</th>
                        <th className="py-2 pr-3">Completeness</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {(regionalQuery.data ?? []).map((rs: RegionalGapSummaryItem) => (
                        <tr key={rs.id}>
                          <td className="py-2.5 pr-3 font-medium">
                            {rs.region_name}
                            {rs.region_lgd_code ? (
                              <span className="ml-1 text-[10px] text-muted-foreground">
                                (LGD {rs.region_lgd_code})
                              </span>
                            ) : null}
                          </td>
                          <td className="py-2.5 pr-3 capitalize">{rs.admin_level}</td>
                          <td className="tabular-nums-mono py-2.5 pr-3">
                            {rs.total_villages_count}
                          </td>
                          <td className="tabular-nums-mono py-2.5 pr-3 text-red-600">
                            {rs.confirmed_gap_evaluations}
                          </td>
                          <td className="tabular-nums-mono py-2.5 pr-3 text-amber-600">
                            {rs.suspected_gap_evaluations}
                          </td>
                          <td className="tabular-nums-mono py-2.5 pr-3">
                            {rs.insufficient_data_evaluations} / {rs.not_assessed_evaluations}{" "}
                            <span className="text-[10px] text-muted-foreground">
                              ({rs.villages_with_incomplete_data_count} villages)
                            </span>
                          </td>
                          <td className="tabular-nums-mono py-2.5 pr-3">
                            {rs.avg_severity_score !== null ? rs.avg_severity_score : "Undetermined"}
                          </td>
                          <td className="tabular-nums-mono py-2.5 pr-3">
                            {rs.data_completeness_pct}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Zero-Data Integrity &amp; Pilot Boundary</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Khordha District (Odisha, LGD {String(dash.khordha_status.lgd_code ?? "386")}) enforces{" "}
              <strong className="text-foreground">zero fabricated records</strong>: real imported
              geo entities = {String(dash.khordha_status.non_synthetic_khordha_geo_entities ?? 0)},
              real non-synthetic gap evaluations ={" "}
              {String(dash.khordha_status.non_synthetic_gap_evaluations ?? 0)}.
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* TAB 2: Interactive GIS Gap Map */}
      {activeTab === "map" ? (
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <MapCanvas
              features={baseGeoFeaturesQuery.data}
              gapFeatures={gapFeaturesQuery.data}
              selectedEntityId={selectedGapItem?.village_id ?? null}
              fitBbox={null}
              layers={{
                boundaries: true,
                centroids: false,
                labels: true,
                gaps: true,
              }}
              onSelectFeatureId={(vid) => {
                const match = (villageGapsQuery.data?.items ?? []).find(
                  (g) => g.village_id === vid
                );
                if (match) setSelectedGapItem(match);
              }}
            />
          </div>
          <Card className="lg:col-span-4">
            <CardHeader>
              <CardTitle className="text-sm">Gap Severity Map Legend &amp; Selected Village</CardTitle>
              <CardDescription className="text-xs">
                Click a mapped village polygon or point to inspect detected gaps and evidence.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded bg-red-600" /> Critical (&ge;75)
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded bg-orange-600" /> High (50–74)
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded bg-amber-500" /> Moderate (25–49)
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded bg-blue-600" /> Low (&lt;25)
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded bg-emerald-600" /> No Gap
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded bg-slate-400" /> Undetermined / Insufficient
                </span>
              </div>

              {selectedGapItem ? (
                <div className="space-y-2 rounded-md border border-border bg-muted/30 p-3">
                  <div className="font-semibold text-foreground">
                    {selectedGapItem.village_name} · {selectedGapItem.facility_category_name}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <Badge variant={FINDING_BADGE_MAP[selectedGapItem.finding_status].variant}>
                      {FINDING_BADGE_MAP[selectedGapItem.finding_status].label}
                    </Badge>
                    <Badge variant="outline">{selectedGapItem.gap_type}</Badge>
                  </div>
                  <p className="text-[11px] leading-relaxed text-muted-foreground">
                    {selectedGapItem.classification_reason}
                  </p>
                </div>
              ) : (
                <p className="text-muted-foreground">No village selected yet.</p>
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* TAB 3: Village Gaps & Explainability Explorer */}
      {activeTab === "villages" ? (
        <div className="grid gap-4 lg:grid-cols-12">
          <Card className="lg:col-span-7">
            <CardHeader>
              <CardTitle className="text-base">Village-Level Infrastructure Gaps</CardTitle>
              <div className="mt-2 grid gap-2 sm:grid-cols-4">
                <select
                  aria-label="Filter Category"
                  className="rounded-md border border-border bg-background px-2 py-1.5 text-xs"
                  value={filterCategory}
                  onChange={(e) => setFilterCategory(e.target.value)}
                >
                  <option value="">All Categories</option>
                  {(categoriesQuery.data ?? []).map((cat) => (
                    <option key={cat.id} value={cat.code}>
                      {cat.name}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter Finding Status"
                  className="rounded-md border border-border bg-background px-2 py-1.5 text-xs"
                  value={filterFinding}
                  onChange={(e) => setFilterFinding(e.target.value)}
                >
                  <option value="">All Findings</option>
                  <option value="confirmed_gap">Confirmed Gap</option>
                  <option value="suspected_gap">Suspected Gap</option>
                  <option value="insufficient_data">Insufficient Data</option>
                  <option value="not_assessed">Not Assessed</option>
                  <option value="no_identified_gap">No Identified Gap</option>
                </select>
                <select
                  aria-label="Filter Severity"
                  className="rounded-md border border-border bg-background px-2 py-1.5 text-xs"
                  value={filterSeverity}
                  onChange={(e) => setFilterSeverity(e.target.value)}
                >
                  <option value="">All Severities</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="moderate">Moderate</option>
                  <option value="low">Low</option>
                  <option value="undetermined">Undetermined</option>
                </select>
                <select
                  aria-label="Filter Region"
                  className="rounded-md border border-border bg-background px-2 py-1.5 text-xs"
                  value={filterRegionId}
                  onChange={(e) => setFilterRegionId(e.target.value)}
                >
                  <option value="">All Regions</option>
                  {nonVillageRegions.map((reg) => (
                    <option key={reg.id} value={reg.id}>
                      {reg.official_name}
                    </option>
                  ))}
                </select>
              </div>
            </CardHeader>
            <CardContent>
              {villageGapsQuery.isLoading ? (
                <LoadingState rows={4} />
              ) : (villageGapsQuery.data?.items ?? []).length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No gap records match the active filters.
                </p>
              ) : (
                <div className="max-h-[480px] space-y-2 overflow-y-auto pr-1">
                  {(villageGapsQuery.data?.items ?? []).map((item) => {
                    const badge = FINDING_BADGE_MAP[item.finding_status];
                    const selected = selectedGapItem?.id === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => setSelectedGapItem(item)}
                        className={`w-full rounded-md border p-3 text-left text-xs transition-colors ${
                          selected
                            ? "border-primary bg-primary/5"
                            : "border-border bg-card hover:bg-muted/40"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-foreground">
                            {item.village_name} · {item.facility_category_name}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <Badge variant={badge.variant}>{badge.label}</Badge>
                            <span
                              className={`tabular-nums-mono rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                SEVERITY_BADGE_MAP[item.severity_band] ?? "bg-slate-200"
                              }`}
                            >
                              {item.severity_score !== null
                                ? `${item.severity_score} (${item.severity_band})`
                                : item.severity_band}
                            </span>
                          </div>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
                          <span>Type: {item.gap_type}</span>
                          <span>&bull;</span>
                          <span>
                            Confidence: {Math.round(item.confidence_score * 100)}% (
                            {item.confidence_tier})
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Evidence & Calculation Explanation Drawer */}
          <Card className="lg:col-span-5">
            <CardHeader>
              <CardTitle className="text-base">Gap Evidence &amp; Explainability</CardTitle>
              <CardDescription className="text-xs">
                Inspect normative thresholds, source provenance, population/accessibility inputs,
                and missing-data caveats.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {selectedGapItem ? (
                <>
                  <div className="rounded-md border border-border bg-muted/30 p-3">
                    <div className="font-semibold text-foreground">
                      {selectedGapItem.village_name} — {selectedGapItem.facility_category_name}
                    </div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      {selectedGapItem.classification_reason}
                    </div>
                  </div>

                  <div>
                    <div className="font-semibold text-foreground">Policy Norm &amp; Authority</div>
                    <div className="mt-1 rounded border border-border p-2.5 text-[11px] text-muted-foreground">
                      <div>
                        <strong>Authority:</strong>{" "}
                        {String(selectedGapItem.norm_used.norm_authority_type ?? "gramlens_assessment_rule")}
                      </div>
                      <div>
                        <strong>Source:</strong>{" "}
                        {String(selectedGapItem.norm_used.norm_source ?? "Methodology Rule")}
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <div className="rounded border border-border p-2">
                      <div className="text-[10px] text-muted-foreground">Population</div>
                      <div className="tabular-nums-mono font-medium">
                        {selectedGapItem.population_total ?? "Unavailable"}
                        {selectedGapItem.population_reference_year
                          ? ` (${selectedGapItem.population_reference_year})`
                          : ""}
                      </div>
                    </div>
                    <div className="rounded border border-border p-2">
                      <div className="text-[10px] text-muted-foreground">Road Travel Time</div>
                      <div className="tabular-nums-mono font-medium">
                        {selectedGapItem.travel_time_minutes !== null
                          ? `${selectedGapItem.travel_time_minutes} min`
                          : "Unavailable"}
                      </div>
                    </div>
                    <div className="rounded border border-border p-2">
                      <div className="text-[10px] text-muted-foreground">Observed Supply</div>
                      <div className="tabular-nums-mono font-medium">
                        {selectedGapItem.supply_value ?? "Unavailable"}
                      </div>
                    </div>
                    <div className="rounded border border-border p-2">
                      <div className="text-[10px] text-muted-foreground">Condition Score</div>
                      <div className="tabular-nums-mono font-medium">
                        {selectedGapItem.facility_condition_score ?? "Not Assessed"}
                      </div>
                    </div>
                  </div>

                  {selectedGapItem.missing_or_outdated_inputs.length > 0 ? (
                    <div className="rounded-md border border-amber-200 bg-amber-50/70 p-2.5 text-[11px] text-amber-900 dark:border-amber-900/50 dark:bg-amber-950/30 dark:text-amber-100">
                      <div className="font-semibold">Missing or Outdated Inputs</div>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4">
                        {selectedGapItem.missing_or_outdated_inputs.map((m) => (
                          <li key={m}>{m}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  <div>
                    <div className="font-semibold text-foreground">
                      Explainability Record (Methodology &amp; Provenance)
                    </div>
                    <pre className="mt-1 max-h-48 overflow-auto rounded border border-border bg-muted/40 p-2 text-[10px]">
                      {JSON.stringify(selectedGapItem.explainability, null, 2)}
                    </pre>
                  </div>
                </>
              ) : (
                <p className="text-muted-foreground">
                  Select any village-category evaluation row to inspect its source provenance and
                  calculation details.
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* TAB 4: Methodology & Policy Norms */}
      {activeTab === "methodology" ? (
        <div className="grid gap-4 lg:grid-cols-12">
          <Card className="lg:col-span-7">
            <CardHeader>
              <CardTitle className="text-base">
                Versioned Policy Norm Profiles ({methodologiesQuery.data?.length ?? 0})
              </CardTitle>
              <CardDescription className="text-xs">
                Distinguishes official government norms (`official_standard`) from GramLens rules
                and model assumptions.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {(methodologiesQuery.data ?? []).map((m) => (
                <div key={m.id} className="rounded-md border border-border p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">{m.name}</span>
                    <div className="flex gap-1.5">
                      <Badge variant="outline">{m.version_code}</Badge>
                      <Badge variant="secondary">{m.terrain_profile}</Badge>
                      {m.is_default ? <Badge>Default</Badge> : null}
                    </div>
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground">{m.description}</p>
                </div>
              ))}
            </CardContent>
          </Card>

          {canManageMethodology ? (
            <Card className="lg:col-span-5">
              <CardHeader>
                <CardTitle className="text-base">Create Custom Norm Profile</CardTitle>
                <CardDescription className="text-xs">
                  Clone `v1.0-phase7-plain` and adjust terrain or healthcare travel-time norms.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div>
                  <label htmlFor="meth-code" className="block font-medium">
                    Version Code
                  </label>
                  <Input
                    id="meth-code"
                    placeholder="e.g., v1.1-khordha-custom"
                    value={newMethCode}
                    onChange={(e) => setNewMethCode(e.target.value)}
                    className="mt-1"
                  />
                </div>
                <div>
                  <label htmlFor="meth-name" className="block font-medium">
                    Profile Name
                  </label>
                  <Input
                    id="meth-name"
                    placeholder="Khordha Coastal / Custom Calibration"
                    value={newMethName}
                    onChange={(e) => setNewMethName(e.target.value)}
                    className="mt-1"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label htmlFor="meth-terrain" className="block font-medium">
                      Terrain Profile
                    </label>
                    <select
                      id="meth-terrain"
                      className="mt-1 w-full rounded-md border border-border bg-background px-2 py-2 text-xs"
                      value={newMethTerrain}
                      onChange={(e) =>
                        setNewMethTerrain(
                          e.target.value as "plain" | "hilly_tribal" | "coastal" | "custom"
                        )
                      }
                    >
                      <option value="plain">Plain</option>
                      <option value="hilly_tribal">Hilly / Tribal</option>
                      <option value="coastal">Coastal</option>
                      <option value="custom">Custom</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="meth-hc-min" className="block font-medium">
                      Healthcare Max Min
                    </label>
                    <Input
                      id="meth-hc-min"
                      type="number"
                      value={overrideHealthMaxMin}
                      onChange={(e) => setOverrideHealthMaxMin(e.target.value)}
                      className="mt-1"
                    />
                  </div>
                </div>
                <Button
                  type="button"
                  size="sm"
                  disabled={
                    !newMethCode.trim() ||
                    !newMethName.trim() ||
                    createMethodologyMutation.isPending
                  }
                  onClick={() => createMethodologyMutation.mutate()}
                >
                  <Layers className="h-3.5 w-3.5" />
                  Save Custom Norm Version
                </Button>
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
