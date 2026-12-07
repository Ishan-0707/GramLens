import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  FileSearch,
  GitCompare,
  Lightbulb,
  Map as MapIcon,
  Play,
  ShieldAlert,
  Sliders,
} from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { MapCanvas } from "@/features/geo/MapCanvas";
import { toast } from "@/hooks/useToast";
import { ApiClientError } from "@/services/apiClient";
import { gapService } from "@/services/gapService";
import { geoService } from "@/services/geoService";
import { infraService } from "@/services/infraService";
import { intelligenceService } from "@/services/intelligenceService";
import { recommendationService } from "@/services/recommendationService";
import type {
  DevelopmentRecommendationItem,
  RecommendationEligibilityStatus,
  SimulationAssumptionsInput,
} from "@/types/api";

export type RecWorkspaceTab = "overview" | "candidates" | "simulation" | "map" | "methodology";

const ELIGIBILITY_BADGE: Record<
  RecommendationEligibilityStatus,
  { label: string; variant: "destructive" | "warning" | "secondary" | "outline" | "success" }
> = {
  confirmed_need: { label: "Confirmed Need", variant: "destructive" },
  suspected_need: { label: "Suspected Need", variant: "warning" },
  insufficient_evidence: { label: "Insufficient Evidence", variant: "secondary" },
  not_eligible: { label: "Not Eligible", variant: "outline" },
  no_intervention_identified: { label: "No Intervention Needed", variant: "success" },
};

const INTERVENTION_LABELS: Record<string, string> = {
  new_construction: "New Construction",
  facility_expansion: "Facility Expansion",
  facility_rehabilitation: "Facility Rehabilitation",
  operational_restoration: "Operational Restoration",
  capacity_enhancement: "Capacity Enhancement",
  coverage_improvement: "Coverage Improvement",
  accessibility_improvement: "Accessibility Improvement",
  other_intervention: "Verification / Baseline Note",
};

const PRIORITY_BAND_STYLE: Record<string, string> = {
  critical_priority: "bg-red-600 text-white",
  high_priority: "bg-orange-600 text-white",
  medium_priority: "bg-amber-500 text-slate-950",
  low_priority: "bg-blue-600 text-white",
  deferred_evidence: "bg-slate-400 text-slate-950",
  none: "bg-emerald-600 text-white",
};

function formatInr(val: number | null | undefined): string {
  if (val === null || val === undefined) return "Insufficient Cost Data";
  return `₹ ${val.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

export function RecommendationsAndSimulationPage({
  initialTab = "overview",
}: {
  initialTab?: RecWorkspaceTab;
}) {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();

  const canGenerate = hasPermission("recommendation:generate");
  const canSimulate = hasPermission("simulation:run");
  const canPlan = hasPermission("planning:simulate");
  const canManageMeth = hasPermission("recommendation:methodology:manage");

  const [activeTab, setActiveTab] = React.useState<RecWorkspaceTab>(initialTab);
  React.useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  const [includeSynthetic, setIncludeSynthetic] = React.useState(true);
  const [selectedRunId, setSelectedRunId] = React.useState<string>("");
  const [selectedGapRunId, setSelectedGapRunId] = React.useState<string>("");
  const [runMethCode, setRunMethCode] = React.useState<string>("v1.0-phase8-baseline");
  const [runCategory, setRunCategory] = React.useState<string>("");
  const [includeAlternatives, setIncludeAlternatives] = React.useState<boolean>(true);

  // Filters & inspector
  const [filterElig, setFilterElig] = React.useState<string>("");
  const [filterIntCat, setFilterIntCat] = React.useState<string>("");
  const [filterCostStatus, setFilterCostStatus] = React.useState<string>("");
  const [onlyPrimary, setOnlyPrimary] = React.useState<boolean>(false);
  const [inspectedItem, setInspectedItem] =
    React.useState<DevelopmentRecommendationItem | null>(null);

  // Simulation builder state
  const [selectedForSim, setSelectedForSim] = React.useState<
    Record<string, DevelopmentRecommendationItem>
  >({});
  const [simName, setSimName] = React.useState("Scenario A — Priority Upgrade Package");
  const [simDescription, setSimDescription] = React.useState(
    "Counterfactual evaluation of selected priority interventions under stated assumptions."
  );
  const [assumptions, setAssumptions] = React.useState<SimulationAssumptionsInput>({
    demand_growth_pct: 5,
    adoption_factor: 0.9,
    capacity_utilization_factor: 0.85,
    travel_speed_factor: 1.0,
    sensitivity_variance_pct: 15,
  });
  const [activeScenarioId, setActiveScenarioId] = React.useState<string>("");
  const [compareScenarioA, setCompareScenarioA] = React.useState<string>("");
  const [compareScenarioB, setCompareScenarioB] = React.useState<string>("");

  // Methodology creation form
  const [newMethCode, setNewMethCode] = React.useState("");
  const [newMethName, setNewMethName] = React.useState("");
  const [sampleCatIntKey, setSampleCatIntKey] = React.useState("healthcare:new_construction");
  const [sampleUnitCostInr, setSampleUnitCostInr] = React.useState("3500000");
  const [sampleCostSource, setSampleCostSource] = React.useState(
    "User-Configured District SOR Estimate"
  );

  // Map layer toggles
  const [layers, setLayers] = React.useState({
    boundaries: true,
    centroids: false,
    labels: true,
    facilities: true,
    gaps: true,
    proposed: true,
  });

  const dashboardQuery = useQuery({
    queryKey: ["rec-dashboard", includeSynthetic],
    queryFn: () => recommendationService.getDashboard(includeSynthetic),
  });
  const planningQuery = useQuery({
    queryKey: ["phase3-planning", selectedRunId],
    enabled: Boolean(selectedRunId) && canPlan,
    queryFn: () =>
      intelligenceService.optimizePortfolio({
        recommendation_run_id: selectedRunId,
        budget_inr: null,
      }),
  });
  const mlSuitabilityQuery = useQuery({
    queryKey: ["phase3-ml-suitability"],
    queryFn: () => intelligenceService.getMLSuitability(),
  });

  const runsQuery = useQuery({
    queryKey: ["rec-runs", includeSynthetic],
    queryFn: () => recommendationService.listRuns(includeSynthetic),
  });

  const gapRunsQuery = useQuery({
    queryKey: ["gap-runs-for-rec", includeSynthetic],
    queryFn: () => gapService.listRuns(includeSynthetic),
  });

  const categoriesQuery = useQuery({
    queryKey: ["infra-categories-rec"],
    queryFn: () => infraService.listCategories(),
  });

  React.useEffect(() => {
    if (!selectedRunId && runsQuery.data && runsQuery.data.length > 0) {
      setSelectedRunId(runsQuery.data[0].id);
    }
  }, [runsQuery.data, selectedRunId]);

  React.useEffect(() => {
    if (!selectedGapRunId && gapRunsQuery.data && gapRunsQuery.data.length > 0) {
      setSelectedGapRunId(gapRunsQuery.data[0].id);
    }
  }, [gapRunsQuery.data, selectedGapRunId]);

  const itemsQuery = useQuery({
    queryKey: [
      "rec-items",
      selectedRunId,
      filterElig,
      filterIntCat,
      filterCostStatus,
      onlyPrimary,
    ],
    enabled: Boolean(selectedRunId),
    queryFn: () =>
      recommendationService.listRunItems(selectedRunId, {
        eligibility_status: filterElig || undefined,
        intervention_category: filterIntCat || undefined,
        cost_status: filterCostStatus || undefined,
        only_primary: onlyPrimary,
        page_size: 100,
      }),
  });

  const scenariosQuery = useQuery({
    queryKey: ["sim-scenarios", includeSynthetic],
    queryFn: () => recommendationService.listScenarios(includeSynthetic),
  });

  React.useEffect(() => {
    if (scenariosQuery.data && scenariosQuery.data.length > 0) {
      if (!activeScenarioId) setActiveScenarioId(scenariosQuery.data[0].id);
      if (!compareScenarioA) setCompareScenarioA(scenariosQuery.data[0].id);
      if (!compareScenarioB && scenariosQuery.data.length > 1) {
        setCompareScenarioB(scenariosQuery.data[1].id);
      }
    }
  }, [scenariosQuery.data, activeScenarioId, compareScenarioA, compareScenarioB]);

  const activeScenarioDetailQuery = useQuery({
    queryKey: ["sim-scenario-detail", activeScenarioId],
    enabled: Boolean(activeScenarioId),
    queryFn: () => recommendationService.getScenarioDetail(activeScenarioId),
  });

  const comparisonQuery = useQuery({
    queryKey: ["sim-compare", compareScenarioA, compareScenarioB],
    enabled:
      Boolean(compareScenarioA) &&
      Boolean(compareScenarioB) &&
      compareScenarioA !== compareScenarioB,
    queryFn: () => recommendationService.compareScenarios(compareScenarioA, compareScenarioB),
  });

  // Map data queries (active on map tab)
  const geoBoundariesQuery = useQuery({
    queryKey: ["rec-map-geo", includeSynthetic],
    enabled: activeTab === "map",
    queryFn: () => geoService.getFeatures({ includeSynthetic }),
  });
  const facilitiesGeoQuery = useQuery({
    queryKey: ["rec-map-fac", includeSynthetic],
    enabled: activeTab === "map",
    queryFn: () => infraService.getFeatures({ includeSynthetic }),
  });
  const gapGeoQuery = useQuery({
    queryKey: ["rec-map-gaps", selectedGapRunId, includeSynthetic],
    enabled: activeTab === "map" && Boolean(selectedGapRunId),
    queryFn: () =>
      gapService.getMapFeatures({
        run_id: selectedGapRunId,
        include_synthetic: includeSynthetic,
      }),
  });
  const proposedGeoQuery = useQuery({
    queryKey: ["rec-map-proposed", selectedRunId],
    enabled: activeTab === "map" && Boolean(selectedRunId),
    queryFn: () => recommendationService.getProposedGeoJson(selectedRunId, false),
  });

  const generateRunMutation = useMutation({
    mutationFn: () => {
      if (!selectedGapRunId) {
        throw new Error("Please select a Phase 7 Gap Detection Run first.");
      }
      return recommendationService.generateRun({
        gap_run_id: selectedGapRunId,
        methodology_version_code: runMethCode || undefined,
        facility_category_code: runCategory || undefined,
        include_alternatives: includeAlternatives,
      });
    },
    onSuccess: (res) => {
      setSelectedRunId(res.run.id);
      setSelectedForSim({});
      queryClient.invalidateQueries({ queryKey: ["rec-dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["rec-runs"] });
      queryClient.invalidateQueries({ queryKey: ["rec-items"] });
      toast({
        title: "Recommendations generated",
        description: `${res.recommendations.length} candidate item(s) ranked from gap run.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Generation failed",
        description: err instanceof ApiClientError ? err.message : String(err),
        variant: "destructive",
      });
    },
  });

  const createScenarioMutation = useMutation({
    mutationFn: () => {
      const items = Object.values(selectedForSim);
      if (!selectedRunId || items.length === 0) {
        throw new Error("Select at least one eligible candidate intervention first.");
      }
      return recommendationService.createScenario({
        recommendation_run_id: selectedRunId,
        name: simName.trim() || "Counterfactual Impact Scenario",
        description: simDescription.trim(),
        items: items.map((r) => ({ recommendation_id: r.id, custom_scale_factor: 1.0 })),
        assumptions,
      });
    },
    onSuccess: (res) => {
      setActiveScenarioId(res.scenario.id);
      if (!compareScenarioA) setCompareScenarioA(res.scenario.id);
      else if (compareScenarioA !== res.scenario.id) setCompareScenarioB(res.scenario.id);
      queryClient.invalidateQueries({ queryKey: ["rec-dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["sim-scenarios"] });
      setActiveTab("simulation");
      toast({
        title: "Counterfactual simulation completed",
        description: `Scenario '${res.scenario.name}' simulated (${res.village_outcomes.length} village outcomes).`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Simulation failed",
        description: err instanceof ApiClientError ? err.message : String(err),
        variant: "destructive",
      });
    },
  });

  const createMethMutation = useMutation({
    mutationFn: () =>
      recommendationService.createMethodology({
        version_code: newMethCode.trim(),
        name: newMethName.trim(),
        description: "Planner-configured Phase 8 priority & verified unit cost norm catalog.",
        base_version_code: "v1.0-phase8-baseline",
        cost_norms_json: {
          [sampleCatIntKey]: {
            unit_cost_inr: Number(sampleUnitCostInr),
            unit_basis: "lump_sum_facility",
            source: sampleCostSource.trim(),
            reference_date: "2026-01-01",
            epistemic_classification: "user_configured",
          },
        },
      }),
    onSuccess: (res) => {
      setRunMethCode(res.version_code);
      setNewMethCode("");
      setNewMethName("");
      queryClient.invalidateQueries({ queryKey: ["rec-dashboard"] });
      toast({
        title: "Methodology & Cost Catalog Created",
        description: `Created ${res.version_code} with configured unit cost norm.`,
        variant: "success",
      });
    },
    onError: (err) => {
      toast({
        title: "Failed to create methodology",
        description: err instanceof ApiClientError ? err.message : String(err),
        variant: "destructive",
      });
    },
  });

  const toggleSimSelection = (item: DevelopmentRecommendationItem) => {
    if (item.eligibility_status !== "confirmed_need" && item.eligibility_status !== "suspected_need") {
      toast({
        title: "Intervention not eligible for simulation",
        description: `Status '${item.eligibility_status}' cannot be simulated without field confirmation.`,
        variant: "warning",
      });
      return;
    }
    setSelectedForSim((prev) => {
      const next = { ...prev };
      if (next[item.id]) {
        delete next[item.id];
        return next;
      }
      // Enforce mutual exclusion gracefully in UI
      const conflicting = Object.values(next).find(
        (existing) => existing.mutual_exclusion_group_key === item.mutual_exclusion_group_key
      );
      if (conflicting) {
        delete next[conflicting.id];
        toast({
          title: "Replaced mutually exclusive alternative",
          description: `Replaced '${conflicting.intervention_title}' in group ${item.village_name} (${item.facility_category_code}).`,
          variant: "warning",
        });
      }
      next[item.id] = item;
      return next;
    });
  };

  if (dashboardQuery.isLoading) {
    return <LoadingState rows={4} />;
  }
  if (dashboardQuery.isError) {
    const err = dashboardQuery.error;
    return (
      <ErrorState
        title="Unable to load Recommendations workspace"
        message={err instanceof ApiClientError ? err.message : "Backend request failed."}
      />
    );
  }

  const dash = dashboardQuery.data!;
  const items = itemsQuery.data?.items ?? [];
  const selectedSimCount = Object.keys(selectedForSim).length;
  const currentRunSummary =
    runsQuery.data?.find((r) => r.id === selectedRunId) ?? dash.latest_run ?? null;

  return (
    <div className="gl-page space-y-6">
      {/* Header & Khordha Epistemic Status */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge>Phase 8 Active</Badge>
            <Badge variant="secondary">Upgrade-First &amp; Epistemic Traceability</Badge>
            <Badge variant="outline">Pilot: Khordha, Odisha (LGD 386)</Badge>
          </div>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-foreground">
            Development Recommendations &amp; Impact Simulation
          </h1>
          <p className="mt-1 max-w-3xl text-xs text-muted-foreground sm:text-sm">
            Convert Phase 7 infrastructure gaps into ranked, mutually-exclusive candidate
            interventions and evaluate counterfactual outcomes without altering baseline records.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canPlan ? (
            <Button size="sm" variant="outline" asChild>
              <Link to="/app/modules/budget-planning">Open Budget Planning</Link>
            </Button>
          ) : null}
          <label className="flex cursor-pointer items-center gap-2 rounded-md border border-border bg-card px-3 py-1.5 text-xs font-medium">
            <input
              type="checkbox"
              checked={includeSynthetic}
              onChange={(e) => setIncludeSynthetic(e.target.checked)}
              className="rounded border-border"
            />
            Include Synthetic Fixtures
          </label>
        </div>
      </div>

      {/* Zero-Fabrication & Simulated Notice Banner */}
      <Card className="border-amber-300/70 bg-amber-50/60 dark:border-amber-900/60 dark:bg-amber-950/30">
        <CardContent className="flex items-start gap-3 py-3 text-xs text-amber-950 dark:text-amber-100">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700 dark:text-amber-400" />
          <div className="space-y-1">
            <p className="font-medium">{dash.khordha_status_note}</p>
            <p className="text-[11px] opacity-90">
              Epistemic Cost &amp; Simulation Policy: Missing unit-cost norms report{" "}
              <code className="font-mono">insufficient_data</code> rather than fabricated INR
              values. Simulation outcomes carry explicit{" "}
              <code className="font-mono">is_simulated = true</code> tags and never mutate baseline
              assets, populations, or gaps.
            </p>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Budget planning readiness</CardTitle>
            <CardDescription>
              A budget ceiling is required before a cost-constrained portfolio can be calculated.
            </CardDescription>
          </CardHeader>
          <CardContent className="text-xs">
            {planningQuery.isLoading ? (
              <LoadingState rows={2} />
            ) : planningQuery.data ? (
              <div className="space-y-2">
                <Badge variant="warning">
                  {(planningQuery.data.status || "insufficient_cost_data").replaceAll("_", " ")}
                </Badge>
                <p className="text-muted-foreground">
                  {(planningQuery.data.missing_cost_inputs || []).length} intervention(s) have
                  unknown or unproven costs.
                </p>
                <p className="text-[11px] text-muted-foreground">
                  {planningQuery.data.method}. Open Budget Planning to enter a ceiling; estimates
                  remain labeled and are not sanctioned costs.
                </p>
              </div>
            ) : !canPlan ? (
              <p className="text-muted-foreground">
                Budget planning optimization requires planner permissions (`planning:simulate`).
              </p>
            ) : (
              <p className="text-muted-foreground">
                Generate or select a recommendation run to evaluate planning readiness.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">ML Suitability Audit</CardTitle>
            <CardDescription>
              Transparent evidence assessment for whether machine learning is currently justified.
            </CardDescription>
          </CardHeader>
          <CardContent className="text-xs">
            {mlSuitabilityQuery.isLoading ? (
              <LoadingState rows={2} />
            ) : mlSuitabilityQuery.data ? (
              <div className="space-y-2">
                <Badge variant="secondary">{mlSuitabilityQuery.data.model_status}</Badge>
                <p className="text-muted-foreground">{mlSuitabilityQuery.data.conclusion}</p>
              </div>
            ) : (
              <p className="text-muted-foreground">ML suitability evidence is unavailable.</p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Workspace Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-border pb-2">
        {(
          [
            { key: "overview", label: "Overview & Run Engine", icon: Lightbulb },
            { key: "candidates", label: "Candidate Interventions", icon: FileSearch },
            { key: "simulation", label: "Impact Simulation & Compare", icon: GitCompare },
            { key: "map", label: "Proposed Overlay Map", icon: MapIcon },
            { key: "methodology", label: "Methodology & Cost Catalog", icon: Sliders },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.key;
          return (
            <Button
              key={tab.key}
              type="button"
              variant={active ? "default" : "outline"}
              size="sm"
              onClick={() => setActiveTab(tab.key)}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
            </Button>
          );
        })}
      </div>

      {/* TAB 1: OVERVIEW & RUN ENGINE */}
      {activeTab === "overview" ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Recommendation Runs</CardDescription>
                <CardTitle className="tabular-nums-mono text-2xl">
                  {dash.total_recommendation_runs}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Reproducible candidate portfolios
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Confirmed / Suspected Need</CardDescription>
                <CardTitle className="tabular-nums-mono text-2xl">
                  {(dash.eligibility_counts.confirmed_need ?? 0) +
                    (dash.eligibility_counts.suspected_need ?? 0)}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Confirmed: {dash.eligibility_counts.confirmed_need ?? 0} · Suspected:{" "}
                {dash.eligibility_counts.suspected_need ?? 0}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Deferred (Insufficient Evidence)</CardDescription>
                <CardTitle className="tabular-nums-mono text-2xl">
                  {dash.eligibility_counts.insufficient_evidence ?? 0}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Cost insufficient_data: {dash.cost_status_counts.insufficient_data ?? 0}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Simulation Scenarios</CardDescription>
                <CardTitle className="tabular-nums-mono text-2xl">
                  {dash.total_simulation_scenarios}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Non-destructive counterfactual models
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Generate Traceable Recommendations from Phase 7 Gap Run
              </CardTitle>
              <CardDescription>
                Select an accessible Phase 7 gap detection run and scoring/cost methodology.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium">Source Phase 7 Gap Run</label>
                <select
                  aria-label="Source Gap Run"
                  value={selectedGapRunId}
                  onChange={(e) => setSelectedGapRunId(e.target.value)}
                  className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
                >
                  <option value="">-- Select Gap Run --</option>
                  {(gapRunsQuery.data ?? []).map((gr) => (
                    <option key={gr.id} value={gr.id}>
                      {gr.methodology_version_code} · {gr.facility_category_code ?? "All Sectors"} (
                      {new Date(gr.created_at).toLocaleDateString()})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium">Phase 8 Methodology / Cost Catalog</label>
                <select
                  aria-label="Phase 8 Methodology"
                  value={runMethCode}
                  onChange={(e) => setRunMethCode(e.target.value)}
                  className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
                >
                  {dash.methodologies.map((m) => (
                    <option key={m.id} value={m.version_code}>
                      {m.version_code} ({Object.keys(m.cost_norms_json).length} cost norms)
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium">Filter Category (Optional)</label>
                <select
                  aria-label="Category Filter"
                  value={runCategory}
                  onChange={(e) => setRunCategory(e.target.value)}
                  className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs"
                >
                  <option value="">All Categories</option>
                  {(categoriesQuery.data ?? []).map((cat) => (
                    <option key={cat.id} value={cat.code}>
                      {cat.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-col justify-end gap-2">
                <label className="flex items-center gap-2 text-xs">
                  <input
                    type="checkbox"
                    checked={includeAlternatives}
                    onChange={(e) => setIncludeAlternatives(e.target.checked)}
                  />
                  Include Mutually Exclusive Alternatives
                </label>
                <Button
                  type="button"
                  disabled={!canGenerate || !selectedGapRunId || generateRunMutation.isPending}
                  onClick={() => generateRunMutation.mutate()}
                >
                  <Play className="h-3.5 w-3.5" />
                  {generateRunMutation.isPending
                    ? "Generating..."
                    : "Generate Recommendation Run"}
                </Button>
              </div>
            </CardContent>
          </Card>

          {currentRunSummary ? (
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">Active Recommendation Run Summary</CardTitle>
                  {currentRunSummary.is_synthetic ? (
                    <Badge variant="warning">Synthetic Fixture Run</Badge>
                  ) : null}
                </div>
                <CardDescription>
                  Methodology: {currentRunSummary.methodology_version_code} · Run ID:{" "}
                  <code className="font-mono text-[11px]">{currentRunSummary.id}</code>
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="flex flex-wrap gap-2">
                  {Object.entries(dash.intervention_category_counts).map(([k, v]) => (
                    <Badge key={k} variant="outline">
                      {INTERVENTION_LABELS[k] ?? k}: {String(v)}
                    </Badge>
                  ))}
                </div>
                {Array.isArray(currentRunSummary.summary_json.limitations) &&
                currentRunSummary.summary_json.limitations.length > 0 ? (
                  <div className="rounded-md border border-border bg-muted/50 p-3">
                    <p className="font-medium text-foreground">Run Limitations &amp; Caveats</p>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-muted-foreground">
                      {(currentRunSummary.summary_json.limitations as string[]).map((lim, i) => (
                        <li key={i}>{lim}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardContent className="py-8 text-center text-xs text-muted-foreground">
                No recommendation run exists yet for your filter scope. Run Gap Detection in Phase 7
                first, then generate a Recommendation Run above.
              </CardContent>
            </Card>
          )}
        </div>
      ) : null}

      {/* TAB 2: CANDIDATE INTERVENTIONS & 10-POINT TRACEABILITY */}
      {activeTab === "candidates" ? (
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                <div>
                  <CardTitle className="text-base">Ranked Candidate Interventions</CardTitle>
                  <CardDescription>
                    Click any row to inspect its 10-point traceability &amp; cost breakdown, or add
                    mutually compatible options to a simulation scenario ({selectedSimCount} selected).
                  </CardDescription>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Active Recommendation Run"
                    value={selectedRunId}
                    onChange={(e) => {
                      setSelectedRunId(e.target.value);
                      setSelectedForSim({});
                    }}
                    className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                  >
                    {(runsQuery.data ?? []).map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.methodology_version_code} ·{" "}
                        {new Date(r.created_at).toLocaleString()}
                      </option>
                    ))}
                  </select>
                  {selectedSimCount > 0 ? (
                    <Button size="sm" onClick={() => setActiveTab("simulation")}>
                      <GitCompare className="h-3.5 w-3.5" />
                      Simulate Selected ({selectedSimCount})
                    </Button>
                  ) : null}
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Filter Bar */}
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Filter Eligibility"
                  value={filterElig}
                  onChange={(e) => setFilterElig(e.target.value)}
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                >
                  <option value="">All Eligibility</option>
                  <option value="confirmed_need">Confirmed Need</option>
                  <option value="suspected_need">Suspected Need</option>
                  <option value="insufficient_evidence">Insufficient Evidence</option>
                  <option value="no_intervention_identified">No Intervention Needed</option>
                </select>
                <select
                  aria-label="Filter Intervention Category"
                  value={filterIntCat}
                  onChange={(e) => setFilterIntCat(e.target.value)}
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                >
                  <option value="">All Intervention Types</option>
                  {Object.entries(INTERVENTION_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter Cost Status"
                  value={filterCostStatus}
                  onChange={(e) => setFilterCostStatus(e.target.value)}
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                >
                  <option value="">All Cost Status</option>
                  <option value="user_configured">User Configured</option>
                  <option value="estimated">Estimated</option>
                  <option value="insufficient_data">Insufficient Cost Data</option>
                </select>
                <label className="flex items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    checked={onlyPrimary}
                    onChange={(e) => setOnlyPrimary(e.target.checked)}
                  />
                  Primary Options Only
                </label>
              </div>

              {itemsQuery.isLoading ? (
                <LoadingState rows={4} />
              ) : items.length === 0 ? (
                <p className="py-6 text-center text-xs text-muted-foreground">
                  No candidate interventions match the active run and filters.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-md border border-border">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border bg-muted/50 text-[11px] uppercase text-muted-foreground">
                      <tr>
                        <th className="px-3 py-2">Sim</th>
                        <th className="px-3 py-2">Rank / Score</th>
                        <th className="px-3 py-2">Village &amp; Sector</th>
                        <th className="px-3 py-2">Intervention</th>
                        <th className="px-3 py-2">Eligibility</th>
                        <th className="px-3 py-2">Beneficiaries</th>
                        <th className="px-3 py-2">Indicative Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {items.map((item) => {
                        const eligCfg = ELIGIBILITY_BADGE[item.eligibility_status];
                        const isSelectedSim = Boolean(selectedForSim[item.id]);
                        return (
                          <tr
                            key={item.id}
                            className={`cursor-pointer hover:bg-muted/40 ${
                              inspectedItem?.id === item.id ? "bg-primary/5" : ""
                            }`}
                            onClick={() => setInspectedItem(item)}
                          >
                            <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                              <input
                                type="checkbox"
                                aria-label={`Select ${item.intervention_title}`}
                                checked={isSelectedSim}
                                disabled={
                                  item.eligibility_status !== "confirmed_need" &&
                                  item.eligibility_status !== "suspected_need"
                                }
                                onChange={() => toggleSimSelection(item)}
                              />
                            </td>
                            <td className="px-3 py-2">
                              {item.priority_score !== null ? (
                                <div className="flex items-center gap-1.5">
                                  <span className="tabular-nums-mono font-semibold">
                                    #{item.priority_rank ?? "-"}
                                  </span>
                                  <span
                                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                      PRIORITY_BAND_STYLE[item.priority_band] ?? ""
                                    }`}
                                  >
                                    {item.priority_score.toFixed(1)}
                                  </span>
                                </div>
                              ) : (
                                <Badge variant="outline">Deferred</Badge>
                              )}
                            </td>
                            <td className="px-3 py-2">
                              <div className="font-medium text-foreground">{item.village_name}</div>
                              <div className="text-[11px] text-muted-foreground">
                                {item.facility_category_name}
                                {item.is_synthetic ? " · Synthetic" : ""}
                              </div>
                            </td>
                            <td className="px-3 py-2">
                              <div className="font-medium">{item.intervention_title}</div>
                              <div className="mt-0.5 flex flex-wrap gap-1">
                                <Badge variant="outline" className="text-[10px]">
                                  {INTERVENTION_LABELS[item.intervention_category] ??
                                    item.intervention_category}
                                </Badge>
                                {item.traceability_json?.is_primary_option === false ? (
                                  <Badge variant="secondary" className="text-[10px]">
                                    Mutually Exclusive Alt
                                  </Badge>
                                ) : null}
                              </div>
                            </td>
                            <td className="px-3 py-2">
                              <Badge variant={eligCfg.variant}>{eligCfg.label}</Badge>
                            </td>
                            <td className="tabular-nums-mono px-3 py-2">
                              {item.expected_beneficiaries !== null
                                ? item.expected_beneficiaries.toLocaleString()
                                : "Unavailable"}
                            </td>
                            <td className="px-3 py-2">
                              <div className="tabular-nums-mono font-medium">
                                {formatInr(item.indicative_cost_inr)}
                              </div>
                              <div className="text-[10px] text-muted-foreground">
                                {item.cost_status}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          {/* 10-Point Explainability & Cost Breakdown Panel */}
          {inspectedItem ? (
            <Card className="border-primary/40">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <CardTitle className="text-base">{inspectedItem.intervention_title}</CardTitle>
                    <CardDescription>
                      10-Point Decision Traceability &amp; Cost Epistemic Breakdown · Group:{" "}
                      <code className="font-mono text-[11px]">
                        {inspectedItem.mutual_exclusion_group_key}
                      </code>
                    </CardDescription>
                  </div>
                  <Button variant="ghost" size="sm" onClick={() => setInspectedItem(null)}>
                    Close
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="grid gap-4 md:grid-cols-2 text-xs">
                <div className="space-y-2">
                  <p className="font-semibold text-foreground">Why This Intervention vs. Alternatives</p>
                  <p className="rounded-md bg-muted/50 p-2.5 text-muted-foreground">
                    {inspectedItem.rationale_summary}
                  </p>
                  <div className="space-y-1">
                    <p>
                      <span className="font-medium">Source Gap:</span>{" "}
                      {String(inspectedItem.traceability_json["1_source_gap_finding"] ?? "")} /{" "}
                      {String(inspectedItem.traceability_json["2_source_gap_type"] ?? "")}
                    </p>
                    <p>
                      <span className="font-medium">Beneficiaries Basis:</span>{" "}
                      {String(
                        inspectedItem.traceability_json["6_expected_beneficiaries_basis"] ?? ""
                      )}
                    </p>
                    <p>
                      <span className="font-medium">Travel-Time Gain Est.:</span>{" "}
                      {inspectedItem.estimated_travel_time_gain_min !== null
                        ? `${inspectedItem.estimated_travel_time_gain_min} min`
                        : "N/A"}
                    </p>
                  </div>
                </div>
                <div className="space-y-2">
                  <p className="font-semibold text-foreground">
                    Indicative Cost Breakdown ({inspectedItem.cost_status})
                  </p>
                  {inspectedItem.cost_status === "insufficient_data" ? (
                    <div className="rounded-md border border-amber-300 bg-amber-50/70 p-2.5 text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                      <p className="font-medium">Insufficient Cost Data — Not Fabricated</p>
                      <p className="mt-1">
                        Missing:{" "}
                        {Array.isArray(inspectedItem.cost_breakdown_json.missing_cost_inputs)
                          ? (
                              inspectedItem.cost_breakdown_json.missing_cost_inputs as string[]
                            ).join(", ")
                          : "Verified SOR unit cost norm"}
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-1 rounded-md border border-border p-2.5">
                      {Object.entries(
                        (inspectedItem.cost_breakdown_json.components as Record<string, number>) ??
                          {}
                      ).map(([comp, amt]) => (
                        <div key={comp} className="flex justify-between">
                          <span className="capitalize text-muted-foreground">{comp}</span>
                          <span className="tabular-nums-mono font-medium">{formatInr(amt)}</span>
                        </div>
                      ))}
                      <div className="mt-1 border-t border-border pt-1 text-[11px] text-muted-foreground">
                        Source: {String(inspectedItem.cost_breakdown_json.source ?? "Configured")} (
                        {String(inspectedItem.cost_breakdown_json.reference_date ?? "")})
                      </div>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}

      {/* TAB 3: IMPACT SIMULATION & SIDE-BY-SIDE COMPARISON */}
      {activeTab === "simulation" ? (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Counterfactual Impact Simulation Builder
              </CardTitle>
              <CardDescription>
                Simulates selected candidate interventions without modifying authoritative facilities,
                populations, or baseline gap tables. Selected: {selectedSimCount} intervention(s).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 md:grid-cols-2">
                <div className="space-y-1">
                  <label className="text-xs font-medium">Scenario Name</label>
                  <Input
                    value={simName}
                    onChange={(e) => setSimName(e.target.value)}
                    placeholder="Scenario name..."
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium">Description</label>
                  <Input
                    value={simDescription}
                    onChange={(e) => setSimDescription(e.target.value)}
                    placeholder="Assumptions & rationale..."
                  />
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <div className="space-y-1">
                  <label className="text-[11px] font-medium">Demand Growth %</label>
                  <Input
                    type="number"
                    value={assumptions.demand_growth_pct}
                    onChange={(e) =>
                      setAssumptions((a) => ({ ...a, demand_growth_pct: Number(e.target.value) }))
                    }
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-medium">Adoption Factor (0.1–1)</label>
                  <Input
                    type="number"
                    step="0.05"
                    value={assumptions.adoption_factor}
                    onChange={(e) =>
                      setAssumptions((a) => ({ ...a, adoption_factor: Number(e.target.value) }))
                    }
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-medium">Utilization Factor (0.1–1)</label>
                  <Input
                    type="number"
                    step="0.05"
                    value={assumptions.capacity_utilization_factor}
                    onChange={(e) =>
                      setAssumptions((a) => ({
                        ...a,
                        capacity_utilization_factor: Number(e.target.value),
                      }))
                    }
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-medium">Travel Speed Factor</label>
                  <Input
                    type="number"
                    step="0.1"
                    value={assumptions.travel_speed_factor}
                    onChange={(e) =>
                      setAssumptions((a) => ({ ...a, travel_speed_factor: Number(e.target.value) }))
                    }
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-medium">Sensitivity Range +/- %</label>
                  <Input
                    type="number"
                    value={assumptions.sensitivity_variance_pct}
                    onChange={(e) =>
                      setAssumptions((a) => ({
                        ...a,
                        sensitivity_variance_pct: Number(e.target.value),
                      }))
                    }
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted-foreground">
                  {selectedSimCount === 0
                    ? "Select interventions in 'Candidate Interventions' tab first."
                    : `${selectedSimCount} intervention(s) queued for counterfactual simulation.`}
                </p>
                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setActiveTab("candidates")}
                  >
                    Pick Interventions
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    disabled={
                      !canSimulate || selectedSimCount === 0 || createScenarioMutation.isPending
                    }
                    onClick={() => createScenarioMutation.mutate()}
                  >
                    <Play className="h-3.5 w-3.5" />
                    {createScenarioMutation.isPending
                      ? "Simulating..."
                      : "Execute Counterfactual Simulation"}
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Active Scenario Results */}
          {activeScenarioDetailQuery.data ? (
            <Card className="border-indigo-300/70">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <Badge className="bg-indigo-600 text-white">SIMULATED OUTCOME</Badge>
                      <span className="text-xs text-muted-foreground">
                        Baseline Records Unmodified
                      </span>
                    </div>
                    <CardTitle className="mt-1.5 text-base">
                      {activeScenarioDetailQuery.data.scenario.name}
                    </CardTitle>
                  </div>
                  <select
                    aria-label="Select Simulation Scenario"
                    value={activeScenarioId}
                    onChange={(e) => setActiveScenarioId(e.target.value)}
                    className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                  >
                    {(scenariosQuery.data ?? []).map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({new Date(s.created_at).toLocaleDateString()})
                      </option>
                    ))}
                  </select>
                </div>
                <CardDescription>
                  {String(
                    activeScenarioDetailQuery.data.scenario.summary_json.explicit_disclaimer ?? ""
                  )}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                  <div className="rounded-md border border-border p-3">
                    <p className="text-muted-foreground">Projected Pop. Newly Served</p>
                    <p className="tabular-nums-mono mt-1 text-lg font-semibold">
                      {Number(
                        activeScenarioDetailQuery.data.scenario.summary_json
                          .total_population_newly_served ?? 0
                      ).toLocaleString()}
                    </p>
                  </div>
                  <div className="rounded-md border border-border p-3">
                    <p className="text-muted-foreground">Simulated Gaps Resolved</p>
                    <p className="tabular-nums-mono mt-1 text-lg font-semibold">
                      {String(
                        activeScenarioDetailQuery.data.scenario.summary_json
                          .simulated_resolved_count ?? 0
                      )}
                    </p>
                  </div>
                  <div className="rounded-md border border-border p-3">
                    <p className="text-muted-foreground">Avg Travel-Time Gain</p>
                    <p className="tabular-nums-mono mt-1 text-lg font-semibold">
                      {String(
                        activeScenarioDetailQuery.data.scenario.summary_json
                          .avg_travel_time_gain_min ?? 0
                      )}{" "}
                      min
                    </p>
                  </div>
                  <div className="rounded-md border border-border p-3">
                    <p className="text-muted-foreground">Indicative Scenario Cost</p>
                    <p className="tabular-nums-mono mt-1 text-lg font-semibold">
                      {formatInr(
                        activeScenarioDetailQuery.data.scenario.summary_json
                          .total_indicative_cost_inr as number | null
                      )}
                    </p>
                  </div>
                </div>

                <div className="overflow-x-auto rounded-md border border-border">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border bg-muted/50 text-[11px] uppercase text-muted-foreground">
                      <tr>
                        <th className="px-3 py-2">Village / Sector</th>
                        <th className="px-3 py-2">Baseline -&gt; Simulated</th>
                        <th className="px-3 py-2">Severity Delta</th>
                        <th className="px-3 py-2">Travel Delta</th>
                        <th className="px-3 py-2">Newly Served</th>
                        <th className="px-3 py-2">Sensitivity Band</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {activeScenarioDetailQuery.data.village_outcomes.map((o) => (
                        <tr key={o.id}>
                          <td className="px-3 py-2">
                            <span className="font-medium">{o.village_name}</span> ·{" "}
                            <span className="text-muted-foreground">
                              {o.facility_category_code}
                            </span>
                          </td>
                          <td className="px-3 py-2">
                            {o.baseline_gap_status} -&gt;{" "}
                            <Badge variant="outline">{o.simulated_gap_status}</Badge>
                          </td>
                          <td className="tabular-nums-mono px-3 py-2">
                            {o.severity_delta !== null ? o.severity_delta.toFixed(1) : "N/A"}
                          </td>
                          <td className="tabular-nums-mono px-3 py-2">
                            {o.travel_time_delta_min !== null
                              ? `${o.travel_time_delta_min.toFixed(1)} min`
                              : "N/A"}
                          </td>
                          <td className="tabular-nums-mono px-3 py-2">
                            {o.population_newly_served !== null
                              ? o.population_newly_served.toLocaleString()
                              : "N/A"}
                          </td>
                          <td className="tabular-nums-mono px-3 py-2 text-muted-foreground">
                            {o.sensitivity_low_pct !== null && o.sensitivity_high_pct !== null
                              ? `${o.sensitivity_low_pct}% – ${o.sensitivity_high_pct}%`
                              : "N/A"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          ) : null}

          {/* Side-by-Side Scenario Comparison */}
          {(scenariosQuery.data ?? []).length >= 2 ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Side-by-Side Scenario Comparison</CardTitle>
                <CardDescription>
                  Compare two counterfactual scenarios before Phase 9 capital optimization.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex flex-wrap gap-3">
                  <select
                    aria-label="Scenario A"
                    value={compareScenarioA}
                    onChange={(e) => setCompareScenarioA(e.target.value)}
                    className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                  >
                    {(scenariosQuery.data ?? []).map((s) => (
                      <option key={s.id} value={s.id}>
                        Scenario A: {s.name}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Scenario B"
                    value={compareScenarioB}
                    onChange={(e) => setCompareScenarioB(e.target.value)}
                    className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                  >
                    {(scenariosQuery.data ?? []).map((s) => (
                      <option key={s.id} value={s.id}>
                        Scenario B: {s.name}
                      </option>
                    ))}
                  </select>
                </div>

                {comparisonQuery.data ? (
                  <div className="space-y-3 text-xs">
                    <p className="rounded bg-muted/60 p-2 text-muted-foreground">
                      {comparisonQuery.data.explicit_disclaimer}
                    </p>
                    <div className="grid gap-3 sm:grid-cols-3">
                      <div className="rounded border border-border p-2.5">
                        <span className="text-muted-foreground">Pop. Served Diff (B - A)</span>
                        <p className="tabular-nums-mono text-base font-semibold">
                          {String(
                            comparisonQuery.data.comparison_metrics
                              .population_newly_served_diff_b_minus_a ?? 0
                          )}
                        </p>
                      </div>
                      <div className="rounded border border-border p-2.5">
                        <span className="text-muted-foreground">Resolved Gaps Diff (B - A)</span>
                        <p className="tabular-nums-mono text-base font-semibold">
                          {String(
                            comparisonQuery.data.comparison_metrics
                              .resolved_gaps_diff_b_minus_a ?? 0
                          )}
                        </p>
                      </div>
                      <div className="rounded border border-border p-2.5">
                        <span className="text-muted-foreground">Indicative Cost Diff (B - A)</span>
                        <p className="tabular-nums-mono text-base font-semibold">
                          {formatInr(
                            comparisonQuery.data.comparison_metrics
                              .indicative_cost_diff_b_minus_a_inr as number | null
                          )}
                        </p>
                      </div>
                    </div>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}

      {/* TAB 4: MAPLIBRE PROPOSED & SIMULATED OVERLAY */}
      {activeTab === "map" ? (
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">
                    Proposed / Simulated Intervention Overlay Map
                  </CardTitle>
                  <CardDescription>
                    Indigo/amber markers represent{" "}
                    <strong>Proposed / Simulated Interventions</strong> — visually separated from
                    verified existing emerald assets.
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-3 text-xs">
                  {(
                    [
                      ["proposed", "Proposed / Simulated"],
                      ["gaps", "Baseline Gaps"],
                      ["facilities", "Existing Facilities"],
                      ["boundaries", "Village Boundaries"],
                    ] as const
                  ).map(([k, lbl]) => (
                    <label key={k} className="flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={layers[k]}
                        onChange={(e) =>
                          setLayers((prev) => ({ ...prev, [k]: e.target.checked }))
                        }
                      />
                      {lbl}
                    </label>
                  ))}
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <MapCanvas
                features={geoBoundariesQuery.data}
                facilityFeatures={facilitiesGeoQuery.data}
                gapFeatures={gapGeoQuery.data}
                proposedFeatures={proposedGeoQuery.data}
                selectedEntityId={null}
                fitBbox={
                  Array.isArray(geoBoundariesQuery.data?.metadata?.bbox)
                    ? (geoBoundariesQuery.data.metadata.bbox as [number, number, number, number])
                    : null
                }
                layers={layers}
                onSelectFeatureId={() => {}}
              />
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* TAB 5: METHODOLOGY & COST CATALOG */}
      {activeTab === "methodology" ? (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-2">
            {dash.methodologies.map((m) => (
              <Card key={m.id}>
                <CardHeader>
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-sm">{m.name}</CardTitle>
                    {m.is_default ? <Badge>Default</Badge> : null}
                  </div>
                  <CardDescription>
                    <code className="font-mono text-[11px]">{m.version_code}</code>
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  <p className="text-muted-foreground">{m.description}</p>
                  <div className="rounded bg-muted/50 p-2">
                    <span className="font-medium">Priority Weights:</span>{" "}
                    {Object.entries(m.priority_weights_json)
                      .filter(([, val]) => typeof val === "number")
                      .map(([k, val]) => `${k}=${val}`)
                      .join(", ")}
                  </div>
                  <div className="rounded bg-muted/50 p-2">
                    <span className="font-medium">Configured Cost Norms:</span>{" "}
                    {Object.keys(m.cost_norms_json).length === 0
                      ? "None configured (strictly returns insufficient_data)"
                      : Object.keys(m.cost_norms_json).join(", ")}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          {canManageMeth ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">
                  Configure Verified Unit-Cost Norm Catalog
                </CardTitle>
                <CardDescription>
                  Attach an explicit district SOR/PWD or user-configured unit cost entry with source
                  provenance.
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3 md:grid-cols-2 lg:grid-cols-5">
                <Input
                  placeholder="Version code (e.g. v1.1-khordha-sor)"
                  value={newMethCode}
                  onChange={(e) => setNewMethCode(e.target.value)}
                />
                <Input
                  placeholder="Methodology name"
                  value={newMethName}
                  onChange={(e) => setNewMethName(e.target.value)}
                />
                <Input
                  placeholder="category:intervention"
                  value={sampleCatIntKey}
                  onChange={(e) => setSampleCatIntKey(e.target.value)}
                />
                <Input
                  type="number"
                  placeholder="Unit cost INR"
                  value={sampleUnitCostInr}
                  onChange={(e) => setSampleUnitCostInr(e.target.value)}
                />
                <Button
                  type="button"
                  disabled={!newMethCode || !newMethName || createMethMutation.isPending}
                  onClick={() => createMethMutation.mutate()}
                >
                  Save Cost Catalog
                </Button>
                <div className="md:col-span-2 lg:col-span-5">
                  <Input
                    placeholder="Cost provenance source (required)"
                    value={sampleCostSource}
                    onChange={(e) => setSampleCostSource(e.target.value)}
                  />
                </div>
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
