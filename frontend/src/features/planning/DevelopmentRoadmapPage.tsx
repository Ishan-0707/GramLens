import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CalendarRange,
  CheckCircle2,
  GitBranch,
  Layers,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import {
  intelligenceService,
  type DevelopmentBudgetPlanResponse,
  type RoadmapProjectResponse,
  type SchedulePreviewResponse,
} from "@/services/intelligenceService";
import { recommendationService } from "@/services/recommendationService";
import type {
  DevelopmentRecommendationItem,
  RecommendationRunSummaryResponse,
} from "@/types/api";

interface AnnualBudgetDraft {
  year: string;
  budget_inr: string;
}

interface DurationDraft {
  months: string;
  source: string;
}

interface DependencyDraft {
  recommendation_id: string;
  depends_on_recommendation_id: string;
}

const IMPLEMENT_STATUS_LABELS: Record<
  RoadmapProjectResponse["implementation_status"],
  { label: string; variant: "secondary" | "success" | "warning" | "destructive" }
> = {
  not_started: { label: "Not Started", variant: "secondary" },
  in_progress: { label: "In Progress", variant: "warning" },
  delayed: { label: "Delayed", variant: "destructive" },
  completed: { label: "Completed", variant: "success" },
  unable_to_verify: { label: "Unable to Verify", variant: "secondary" },
};

function formatInr(amount: number | null | undefined): string {
  if (amount === null || amount === undefined || !Number.isFinite(amount)) return "Unknown";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(amount);
}

function recordText(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  return typeof value === "string" && value.trim() ? value : "—";
}

function recordNumber(record: Record<string, unknown>, key: string): number | null {
  const value = record[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function statusBadgeVariant(status: string): "success" | "warning" | "destructive" | "secondary" {
  if (status === "approved" || status === "scheduled" || status === "completed") return "success";
  if (status === "rejected" || status === "infeasible_schedule" || status === "conflict") {
    return "destructive";
  }
  if (status === "pending_review" || status === "partially_scheduled") return "warning";
  return "secondary";
}

export function DevelopmentRoadmapPage() {
  const queryClient = useQueryClient();
  const { user, hasPermission } = useAuth();
  const canPlan = hasPermission("planning:simulate");
  const canApprove = hasPermission("projects:approve");

  const [selectedPlanId, setSelectedPlanId] = React.useState("");
  const [editingDraftPlanId, setEditingDraftPlanId] = React.useState<string | null>(null);
  const [includeSynthetic, setIncludeSynthetic] = React.useState(false);
  const [selectedRunId, setSelectedRunId] = React.useState("");
  const [planNameInput, setPlanNameInput] = React.useState("");
  const [budgetCeilingInput, setBudgetCeilingInput] = React.useState("2500000");
  const [selectionMode, setSelectionMode] = React.useState<"optimize" | "manual">("manual");
  const [manualSelectedIds, setManualSelectedIds] = React.useState<string[]>([]);
  const [annualBudgets, setAnnualBudgets] = React.useState<AnnualBudgetDraft[]>([
    { year: "2027", budget_inr: "1500000" },
    { year: "2028", budget_inr: "1500000" },
  ]);
  const [durationInputs, setDurationInputs] = React.useState<Record<string, DurationDraft>>({});
  const [dependencies, setDependencies] = React.useState<DependencyDraft[]>([]);
  const [builderError, setBuilderError] = React.useState("");

  // Project progress inline editor state
  const [progressEditRecId, setProgressEditRecId] = React.useState<string | null>(null);
  const [progressStatusInput, setProgressStatusInput] =
    React.useState<RoadmapProjectResponse["implementation_status"]>("not_started");
  const [progressPctInput, setProgressPctInput] = React.useState("");
  const [progressSourceInput, setProgressSourceInput] = React.useState("");
  const [progressNotesInput, setProgressNotesInput] = React.useState("");
  const [progressError, setProgressError] = React.useState("");

  // Review & Compare state
  const [rejectingPlanId, setRejectingPlanId] = React.useState<string | null>(null);
  const [rejectNote, setRejectNote] = React.useState("");
  const [comparePlanAId, setComparePlanAId] = React.useState("");
  const [comparePlanBId, setComparePlanBId] = React.useState("");

  const plansQuery = useQuery({
    queryKey: ["persisted-budget-plans"],
    queryFn: () => intelligenceService.listBudgetPlans(),
  });

  const runsQuery = useQuery({
    queryKey: ["roadmap-recommendation-runs", includeSynthetic],
    queryFn: () => recommendationService.listRuns(includeSynthetic),
    enabled: canPlan,
  });

  const runItemsQuery = useQuery({
    queryKey: ["roadmap-run-items", selectedRunId],
    queryFn: () => recommendationService.listRunItems(selectedRunId, { page_size: 100 }),
    enabled: canPlan && Boolean(selectedRunId),
  });

  React.useEffect(() => {
    if (plansQuery.data?.length && !selectedPlanId) {
      setSelectedPlanId(plansQuery.data[0].id);
    }
  }, [plansQuery.data, selectedPlanId]);

  React.useEffect(() => {
    if (runsQuery.data?.length && !selectedRunId) {
      setSelectedRunId(runsQuery.data[0].id);
    }
  }, [runsQuery.data, selectedRunId]);

  const activePlan: DevelopmentBudgetPlanResponse | undefined = plansQuery.data?.find(
    (plan) => plan.id === selectedPlanId
  );

  const runItems: DevelopmentRecommendationItem[] = React.useMemo(
    () => runItemsQuery.data?.items ?? [],
    [runItemsQuery.data]
  );

  const candidateProjects = React.useMemo(() => {
    if (selectionMode === "manual") {
      const idSet = new Set(manualSelectedIds);
      return runItems.filter((item) => idSet.has(item.id));
    }
    return runItems.filter(
      (item) => item.cost_status === "estimated" || item.cost_status === "user_configured"
    );
  }, [manualSelectedIds, runItems, selectionMode]);

  const previewMutation = useMutation({
    mutationFn: intelligenceService.previewRoadmapSchedule,
  });

  const savePlanMutation = useMutation({
    mutationFn: intelligenceService.createBudgetPlan,
    onSuccess: (created) => {
      setPlanNameInput("");
      setEditingDraftPlanId(null);
      setSelectedPlanId(created.id);
      void queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
    },
  });

  const updatePlanMutation = useMutation({
    mutationFn: (input: {
      planId: string;
      payload: Parameters<typeof intelligenceService.updateBudgetPlan>[1];
    }) => intelligenceService.updateBudgetPlan(input.planId, input.payload),
    onSuccess: (updated) => {
      setEditingDraftPlanId(null);
      setSelectedPlanId(updated.id);
      void queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
    },
  });

  const progressMutation = useMutation({
    mutationFn: (input: {
      planId: string;
      recommendationId: string;
      payload: Parameters<typeof intelligenceService.updateProjectProgress>[2];
    }) => intelligenceService.updateProjectProgress(input.planId, input.recommendationId, input.payload),
    onSuccess: () => {
      setProgressEditRecId(null);
      setProgressError("");
      void queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
    },
  });

  const submitMutation = useMutation({
    mutationFn: intelligenceService.submitBudgetPlan,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
    },
  });

  const reviewMutation = useMutation({
    mutationFn: (input: { planId: string; decision: "approved" | "rejected"; note?: string }) =>
      intelligenceService.reviewBudgetPlan(input.planId, input.decision, input.note),
    onSuccess: () => {
      setRejectingPlanId(null);
      setRejectNote("");
      void queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
    },
  });

  const compareMutation = useMutation({
    mutationFn: (input: { planAId: string; planBId: string }) =>
      intelligenceService.compareBudgetPlans(input.planAId, input.planBId),
  });

  function buildValidatedSchedulePayload() {
    if (!selectedRunId) {
      throw new Error("Select a recommendation run before building a roadmap schedule.");
    }
    const parsedBudget = Number(budgetCeilingInput);
    if (!Number.isFinite(parsedBudget) || parsedBudget < 0 || parsedBudget > 100_000_000_000) {
      throw new Error("Enter a valid overall budget ceiling between 0 and INR 100 billion.");
    }
    if (selectionMode === "manual" && manualSelectedIds.length === 0) {
      throw new Error("Select at least one recommendation to include in the roadmap.");
    }
    const parsedAnnual = annualBudgets
      .filter((item) => item.year.trim() || item.budget_inr.trim())
      .map((item) => {
        const year = Number(item.year);
        const amount = Number(item.budget_inr);
        if (!Number.isInteger(year) || year < 2000 || year > 2200) {
          throw new Error("Annual fiscal years must be integers between 2000 and 2200.");
        }
        if (!Number.isFinite(amount) || amount < 0 || amount > 100_000_000_000) {
          throw new Error("Annual budget amounts must be finite and non-negative.");
        }
        return { year, budget_inr: amount };
      });
    if (new Set(parsedAnnual.map((item) => item.year)).size !== parsedAnnual.length) {
      throw new Error("Each fiscal year in the annual budget envelope must be unique.");
    }

    const activeIds = new Set(candidateProjects.map((item) => item.id));
    const parsedDurations: Record<string, { months: number; source: string }> = {};
    for (const [recId, draft] of Object.entries(durationInputs)) {
      if (!activeIds.has(recId)) continue;
      const hasMonths = draft.months.trim().length > 0;
      const hasSource = draft.source.trim().length > 0;
      if (!hasMonths && !hasSource) continue;
      const months = Number(draft.months);
      if (!Number.isInteger(months) || months < 1 || months > 120) {
        throw new Error("Project durations must be whole numbers between 1 and 120 months.");
      }
      if (!hasSource) {
        throw new Error("Every supplied project duration requires an explicit source.");
      }
      parsedDurations[recId] = { months, source: draft.source.trim() };
    }

    const parsedDeps = dependencies
      .filter((d) => d.recommendation_id && d.depends_on_recommendation_id)
      .filter((d) => activeIds.has(d.recommendation_id) && activeIds.has(d.depends_on_recommendation_id))
      .map((d) => ({
        recommendation_id: d.recommendation_id,
        depends_on_recommendation_id: d.depends_on_recommendation_id,
      }));

    return {
      recommendation_run_id: selectedRunId,
      budget_inr: parsedBudget,
      selected_recommendation_ids:
        selectionMode === "manual" ? [...manualSelectedIds] : undefined,
      annual_budgets: parsedAnnual,
      duration_inputs: parsedDurations,
      dependencies: parsedDeps,
    };
  }

  function handlePreviewSchedule() {
    setBuilderError("");
    try {
      const payload = buildValidatedSchedulePayload();
      previewMutation.mutate({
        recommendation_run_id: payload.recommendation_run_id,
        recommendation_ids: payload.selected_recommendation_ids,
        budget_inr: payload.budget_inr,
        annual_budgets: payload.annual_budgets,
        duration_inputs: payload.duration_inputs,
        dependencies: payload.dependencies,
      });
    } catch (error) {
      setBuilderError(error instanceof Error ? error.message : "Invalid roadmap schedule inputs.");
    }
  }

  function handleSaveOrUpdateRoadmap(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBuilderError("");
    if (!planNameInput.trim()) {
      setBuilderError("Enter a roadmap scenario name before saving.");
      return;
    }
    try {
      const payload = buildValidatedSchedulePayload();
      if (editingDraftPlanId) {
        updatePlanMutation.mutate({
          planId: editingDraftPlanId,
          payload: {
            name: planNameInput.trim(),
            budget_inr: payload.budget_inr,
            selected_recommendation_ids: payload.selected_recommendation_ids,
            annual_budgets: payload.annual_budgets,
            duration_inputs: payload.duration_inputs,
            dependencies: payload.dependencies,
          },
        });
      } else {
        savePlanMutation.mutate({
          recommendation_run_id: payload.recommendation_run_id,
          name: planNameInput.trim(),
          budget_inr: payload.budget_inr,
          selected_recommendation_ids: payload.selected_recommendation_ids,
          annual_budgets: payload.annual_budgets,
          duration_inputs: payload.duration_inputs,
          dependencies: payload.dependencies,
        });
      }
    } catch (error) {
      setBuilderError(error instanceof Error ? error.message : "Could not save roadmap.");
    }
  }

  function loadDraftIntoBuilder(plan: DevelopmentBudgetPlanResponse) {
    if (plan.is_synthetic) {
      setIncludeSynthetic(true);
    }
    setEditingDraftPlanId(plan.id);
    setSelectedRunId(plan.recommendation_run_id);
    setPlanNameInput(plan.name);
    setBudgetCeilingInput(plan.budget_inr === null ? "" : String(plan.budget_inr));
    const selectedRecs = (plan.result?.selected ?? [])
      .map((item) => recordText(item, "recommendation_id"))
      .filter((id) => id !== "—");
    if (selectedRecs.length > 0) {
      setSelectionMode("manual");
      setManualSelectedIds(selectedRecs);
    }
    const schedInputs = (plan.schedule?.inputs ?? {}) as Record<string, unknown>;
    const rawBudgets = Array.isArray(schedInputs.annual_budgets)
      ? schedInputs.annual_budgets
      : [];
    setAnnualBudgets(
      rawBudgets.length
        ? rawBudgets.map((row) => {
            const rec = row as Record<string, unknown>;
            return {
              year: String(rec.year ?? ""),
              budget_inr: String(rec.budget_inr ?? ""),
            };
          })
        : [{ year: "2027", budget_inr: "1500000" }]
    );
    const rawDurations =
      schedInputs.duration_inputs && typeof schedInputs.duration_inputs === "object"
        ? (schedInputs.duration_inputs as Record<string, { months?: number; source?: string }>)
        : {};
    const mappedDurations: Record<string, DurationDraft> = {};
    for (const [id, d] of Object.entries(rawDurations)) {
      mappedDurations[id] = {
        months: d.months !== undefined ? String(d.months) : "",
        source: d.source ?? "",
      };
    }
    setDurationInputs(mappedDurations);
    const rawDeps = Array.isArray(schedInputs.dependencies) ? schedInputs.dependencies : [];
    setDependencies(
      rawDeps.map((d) => {
        const edge = d as Record<string, unknown>;
        return {
          recommendation_id: String(edge.recommendation_id ?? ""),
          depends_on_recommendation_id: String(edge.depends_on_recommendation_id ?? ""),
        };
      })
    );
    setBuilderError("");
    previewMutation.reset();
  }

  function startProgressEdit(proj: RoadmapProjectResponse) {
    setProgressEditRecId(proj.recommendation_id);
    setProgressStatusInput(proj.implementation_status);
    setProgressPctInput(proj.progress_pct !== null ? String(proj.progress_pct) : "");
    setProgressSourceInput(proj.progress_source ?? "");
    setProgressNotesInput(proj.progress_notes ?? "");
    setProgressError("");
  }

  function submitProgressUpdate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!activePlan || !progressEditRecId) return;
    setProgressError("");
    let pct: number | null = null;
    if (progressPctInput.trim().length > 0) {
      const parsed = Number(progressPctInput);
      if (!Number.isFinite(parsed) || parsed < 0 || parsed > 100) {
        setProgressError("Progress percentage must be between 0 and 100.");
        return;
      }
      pct = parsed;
    }
    if (progressStatusInput === "unable_to_verify" && pct !== null) {
      setProgressError("Clear numeric progress percentage when status is Unable to Verify.");
      return;
    }
    if (
      (pct !== null || ["in_progress", "delayed", "completed"].includes(progressStatusInput)) &&
      !progressSourceInput.trim()
    ) {
      setProgressError("Verification source is required when recording implementation progress.");
      return;
    }
    progressMutation.mutate({
      planId: activePlan.id,
      recommendationId: progressEditRecId,
      payload: {
        implementation_status: progressStatusInput,
        progress_pct: pct,
        progress_source: progressSourceInput.trim() || null,
        progress_notes: progressNotesInput.trim() || null,
      },
    });
  }

  const activeProjects: RoadmapProjectResponse[] = React.useMemo(
    () => activePlan?.projects ?? [],
    [activePlan]
  );
  const activeSummary = activePlan?.roadmap_summary;
  const horizonYears = React.useMemo(() => {
    const years = new Set<number>();
    for (const alloc of activeSummary?.yearly_allocations ?? []) {
      years.add(alloc.year);
    }
    for (const p of activeProjects) {
      if (p.scheduled_start_year !== null) years.add(p.scheduled_start_year);
      if (p.scheduled_end_year !== null) years.add(p.scheduled_end_year);
    }
    return [...years].sort((a, b) => a - b);
  }, [activeProjects, activeSummary]);

  const schedulePreview: SchedulePreviewResponse["schedule"] | undefined =
    previewMutation.data?.schedule;

  return (
    <div className="gl-page space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge>Phase 9 · Development Roadmap</Badge>
            <Badge variant="outline">Priority &amp; Dependency Scheduled</Badge>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            Multi-year development roadmap
          </h1>
          <p className="max-w-3xl text-sm text-muted-foreground">
            Schedule priority interventions across fiscal years using verified costs, planner-supplied
            durations, and dependencies. Unverified durations, costs, and progress remain explicit.
          </p>
        </div>
        {canPlan ? (
          <Button variant="outline" size="sm" asChild>
            <Link to="/app/modules/budget-planning">Open Budget Planning</Link>
          </Button>
        ) : null}
      </header>

      {!canPlan ? (
        <div
          role="status"
          className="rounded-md border border-border bg-muted/40 p-3 text-xs text-muted-foreground"
        >
          Read-only roadmap access: creating multi-year schedules, editing draft roadmaps, and
          updating implementation progress require planning permissions.
        </div>
      ) : null}

      {/* Saved Roadmap Viewer, Timeline, Annual Allocations & Progress */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <CalendarRange className="h-4 w-4 text-primary" />
                Saved roadmap scenarios
              </CardTitle>
              <CardDescription>
                Persisted multi-year schedules, fiscal-year budgets, conflicts, and execution progress.
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {plansQuery.data?.length ? (
                <select
                  aria-label="Active roadmap scenario"
                  className="h-9 rounded-md border border-input bg-background px-3 text-xs"
                  value={selectedPlanId}
                  onChange={(event) => {
                    setSelectedPlanId(event.target.value);
                    setProgressEditRecId(null);
                  }}
                >
                  {plansQuery.data.map((plan) => (
                    <option key={plan.id} value={plan.id}>
                      {plan.name} · {plan.status.replaceAll("_", " ")}
                      {plan.is_synthetic ? " · synthetic" : ""}
                    </option>
                  ))}
                </select>
              ) : null}
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void plansQuery.refetch()}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh
              </Button>
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {plansQuery.isLoading ? (
            <LoadingState rows={3} />
          ) : plansQuery.isError ? (
            <ErrorState
              title="Roadmap scenarios unavailable"
              message={plansQuery.error.message}
              onRetry={() => void plansQuery.refetch()}
            />
          ) : !plansQuery.data?.length ? (
            <EmptyState
              icon={CalendarRange}
              title="No saved roadmap scenarios yet"
              description={
                canPlan
                  ? "Use the Multi-Year Schedule Builder below to create and save a development roadmap from an authorized recommendation run."
                  : "No persisted development roadmaps are available in your organization scope."
              }
            />
          ) : activePlan ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-muted/20 p-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-foreground">{activePlan.name}</span>
                    <Badge variant={statusBadgeVariant(activePlan.status)}>
                      {activePlan.status.replaceAll("_", " ")}
                    </Badge>
                    {activePlan.is_synthetic ? <Badge variant="outline">synthetic</Badge> : null}
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Budget ceiling: {formatInr(activePlan.budget_inr)} ·{" "}
                    {activePlan.review_note ? `Review note: ${activePlan.review_note}` : "Audit-tracked snapshot"}
                  </p>
                </div>

                {canPlan || canApprove ? (
                  <div className="flex flex-wrap gap-2">
                    {canPlan &&
                    activePlan.status === "draft" &&
                    (activePlan.created_by === user?.id ||
                      user?.roles.some((r) => r.name === "super_admin")) ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => loadDraftIntoBuilder(activePlan)}
                      >
                        Edit draft roadmap
                      </Button>
                    ) : null}
                    {canPlan && activePlan.status === "draft" && activePlan.created_by === user?.id ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={submitMutation.isPending}
                        onClick={() => submitMutation.mutate(activePlan.id)}
                      >
                        Submit for review
                      </Button>
                    ) : null}
                    {canApprove &&
                    activePlan.status === "pending_review" &&
                    activePlan.created_by !== user?.id ? (
                      <>
                        <Button
                          type="button"
                          size="sm"
                          disabled={reviewMutation.isPending}
                          onClick={() =>
                            reviewMutation.mutate({
                              planId: activePlan.id,
                              decision: "approved",
                            })
                          }
                        >
                          Approve
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            setRejectingPlanId(activePlan.id);
                            setRejectNote("");
                          }}
                        >
                          Reject
                        </Button>
                      </>
                    ) : null}
                  </div>
                ) : null}
              </div>

              {rejectingPlanId === activePlan.id ? (
                <div className="flex flex-wrap items-center gap-2 rounded-md border border-border p-3">
                  <Input
                    aria-label="Rejection note"
                    value={rejectNote}
                    onChange={(event) => setRejectNote(event.target.value)}
                    placeholder="Required reason for rejecting this roadmap"
                    className="min-w-64 flex-1"
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={!rejectNote.trim() || reviewMutation.isPending}
                    onClick={() =>
                      reviewMutation.mutate({
                        planId: activePlan.id,
                        decision: "rejected",
                        note: rejectNote.trim(),
                      })
                    }
                  >
                    Confirm reject
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setRejectingPlanId(null)}
                  >
                    Cancel
                  </Button>
                </div>
              ) : null}

              {/* KPI Strip */}
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Scheduled Projects</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {activeSummary?.scheduled_count ?? 0} / {activeSummary?.total_projects ?? activeProjects.length}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Fiscal Horizon</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {horizonYears.length
                      ? `FY${horizonYears[0]}–FY${horizonYears[horizonYears.length - 1]}`
                      : "Not scheduled"}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Scheduled Cost</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {formatInr(activeSummary?.total_scheduled_cost_inr ?? 0)}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Beneficiary Villages</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {activeSummary?.scheduled_beneficiary_villages ?? 0}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Verified Progress</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {activeSummary?.average_verified_progress_pct !== null &&
                    activeSummary?.average_verified_progress_pct !== undefined
                      ? `${activeSummary.average_verified_progress_pct}% (${activeSummary.verified_progress_count} projects)`
                      : "Unable to verify"}
                  </p>
                </div>
              </div>

              {/* Annual Budget Utilization */}
              {(activeSummary?.yearly_allocations?.length ?? 0) > 0 ? (
                <div className="space-y-2">
                  <h3 className="text-sm font-medium">Annual budget allocation</h3>
                  <div className="grid gap-3 md:grid-cols-3">
                    {activeSummary?.yearly_allocations.map((alloc) => {
                      const pct =
                        alloc.budget_inr > 0
                          ? Math.min(100, Math.round((alloc.allocated_inr / alloc.budget_inr) * 100))
                          : 0;
                      return (
                        <div key={alloc.year} className="rounded-md border border-border p-3 text-xs">
                          <div className="flex items-center justify-between font-medium">
                            <span>FY {alloc.year}</span>
                            <span className="tabular-nums">
                              {alloc.project_count} project{alloc.project_count === 1 ? "" : "s"}
                            </span>
                          </div>
                          <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-muted">
                            <div
                              className="h-full bg-primary transition-all"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                          <div className="mt-2 flex justify-between text-muted-foreground tabular-nums">
                            <span>Allocated: {formatInr(alloc.allocated_inr)}</span>
                            <span>Remaining: {formatInr(alloc.remaining_inr)}</span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              {/* Conflicts / Unscheduled warnings */}
              {((activePlan.schedule?.result as { conflicts?: Array<Record<string, unknown>> } | undefined)
                ?.conflicts?.length ?? 0) > 0 ? (
                <div
                  role="alert"
                  className="rounded-md border border-amber-300/70 bg-amber-50/70 p-3 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100"
                >
                  <p className="flex items-center gap-1.5 font-semibold">
                    <ShieldAlert className="h-4 w-4" />
                    Scheduling conflicts &amp; missing-data notices
                  </p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-5">
                    {(
                      (activePlan.schedule?.result as { conflicts?: Array<Record<string, unknown>> })
                        ?.conflicts ?? []
                    ).map((c, idx) => (
                      <li key={`conflict-${idx}`}>
                        <span className="font-medium">{String(c.conflict_type ?? "conflict")}:</span>{" "}
                        {String(c.message ?? "")}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {/* Project Schedule & Implementation Table */}
              <div className="space-y-2">
                <h3 className="text-sm font-medium">Project schedule &amp; execution status</h3>
                {activeProjects.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No selected interventions in this snapshot.
                  </p>
                ) : (
                  <div className="overflow-x-auto rounded-md border border-border">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                        <tr>
                          <th className="px-3 py-2 font-medium">Project / Sector</th>
                          <th className="px-3 py-2 font-medium">Priority</th>
                          <th className="px-3 py-2 font-medium">Duration &amp; Dependencies</th>
                          <th className="px-3 py-2 font-medium">Period &amp; Horizon</th>
                          <th className="px-3 py-2 font-medium">Cost &amp; Impact</th>
                          <th className="px-3 py-2 font-medium">Execution Status</th>
                          {canPlan ? <th className="px-3 py-2 font-medium">Action</th> : null}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {activeProjects.map((proj) => {
                          const implMeta = IMPLEMENT_STATUS_LABELS[proj.implementation_status];
                          return (
                            <React.Fragment key={proj.recommendation_id}>
                              <tr>
                                <td className="px-3 py-2.5">
                                  <div className="font-medium text-foreground">
                                    {proj.intervention_title}
                                  </div>
                                  <div className="text-[11px] text-muted-foreground">
                                    Sector: {proj.facility_category_code}
                                  </div>
                                </td>
                                <td className="px-3 py-2.5 tabular-nums">
                                  {proj.priority_score !== null ? proj.priority_score.toFixed(1) : "—"}
                                </td>
                                <td className="px-3 py-2.5">
                                  <div>
                                    {proj.duration_months !== null
                                      ? `${proj.duration_months} mo (${proj.duration_source ?? "sourced"})`
                                      : "Duration missing"}
                                  </div>
                                  {proj.depends_on_recommendation_ids.length > 0 ? (
                                    <div className="mt-0.5 flex items-center gap-1 text-[11px] text-muted-foreground">
                                      <GitBranch className="h-3 w-3" />
                                      Depends on {proj.depends_on_recommendation_ids.length} project(s)
                                    </div>
                                  ) : null}
                                </td>
                                <td className="px-3 py-2.5">
                                  {proj.schedule_status === "scheduled" && proj.start_period ? (
                                    <div className="space-y-1">
                                      <Badge variant="success">
                                        {proj.start_period} → {proj.end_period}
                                      </Badge>
                                      {horizonYears.length > 0 ? (
                                        <div className="flex gap-1">
                                          {horizonYears.map((yr) => {
                                            const inSpan =
                                              proj.scheduled_start_year !== null &&
                                              proj.scheduled_end_year !== null &&
                                              yr >= proj.scheduled_start_year &&
                                              yr <= proj.scheduled_end_year;
                                            return (
                                              <span
                                                key={yr}
                                                className={`rounded px-1.5 py-0.5 text-[10px] tabular-nums ${
                                                  inSpan
                                                    ? "bg-primary text-primary-foreground"
                                                    : "bg-muted text-muted-foreground"
                                                }`}
                                              >
                                                {yr}
                                              </span>
                                            );
                                          })}
                                        </div>
                                      ) : null}
                                    </div>
                                  ) : (
                                    <div className="space-y-0.5">
                                      <Badge variant={statusBadgeVariant(proj.schedule_status)}>
                                        {proj.schedule_status}
                                      </Badge>
                                      {proj.schedule_reason ? (
                                        <p className="max-w-xs text-[11px] text-muted-foreground">
                                          {proj.schedule_reason}
                                        </p>
                                      ) : null}
                                    </div>
                                  )}
                                </td>
                                <td className="px-3 py-2.5 tabular-nums">
                                  <div>{formatInr(proj.cost_inr)}</div>
                                  <div className="text-[11px] text-muted-foreground">
                                    Beneficiaries: {proj.expected_beneficiaries ?? "Unknown"}
                                  </div>
                                </td>
                                <td className="px-3 py-2.5">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <Badge variant={implMeta.variant}>{implMeta.label}</Badge>
                                    {proj.progress_pct !== null ? (
                                      <span className="font-mono text-[11px] font-semibold">
                                        {proj.progress_pct}%
                                      </span>
                                    ) : null}
                                  </div>
                                  {proj.progress_source ? (
                                    <div className="mt-0.5 text-[11px] text-muted-foreground">
                                      Source: {proj.progress_source}
                                    </div>
                                  ) : null}
                                </td>
                                {canPlan ? (
                                  <td className="px-3 py-2.5">
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      onClick={() => startProgressEdit(proj)}
                                    >
                                      Update progress
                                    </Button>
                                  </td>
                                ) : null}
                              </tr>
                              {canPlan && progressEditRecId === proj.recommendation_id ? (
                                <tr className="bg-muted/20">
                                  <td colSpan={7} className="p-3">
                                    <form
                                      onSubmit={submitProgressUpdate}
                                      className="grid gap-3 md:grid-cols-4"
                                    >
                                      <label className="space-y-1 text-xs font-medium">
                                        Implementation status
                                        <select
                                          aria-label="Implementation status"
                                          className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
                                          value={progressStatusInput}
                                          onChange={(event) =>
                                            setProgressStatusInput(
                                              event.target.value as RoadmapProjectResponse["implementation_status"]
                                            )
                                          }
                                        >
                                          <option value="not_started">Not Started</option>
                                          <option value="in_progress">In Progress</option>
                                          <option value="delayed">Delayed</option>
                                          <option value="completed">Completed</option>
                                          <option value="unable_to_verify">Unable to Verify</option>
                                        </select>
                                      </label>
                                      <label className="space-y-1 text-xs font-medium">
                                        Progress (%)
                                        <Input
                                          aria-label="Progress percentage"
                                          type="number"
                                          min="0"
                                          max="100"
                                          step="0.5"
                                          value={progressPctInput}
                                          onChange={(event) => setProgressPctInput(event.target.value)}
                                          placeholder="Optional (0-100)"
                                        />
                                      </label>
                                      <label className="space-y-1 text-xs font-medium">
                                        Verification source
                                        <Input
                                          aria-label="Progress verification source"
                                          value={progressSourceInput}
                                          onChange={(event) =>
                                            setProgressSourceInput(event.target.value)
                                          }
                                          placeholder="e.g. JE field inspection report"
                                        />
                                      </label>
                                      <label className="space-y-1 text-xs font-medium">
                                        Notes
                                        <Input
                                          aria-label="Progress notes"
                                          value={progressNotesInput}
                                          onChange={(event) => setProgressNotesInput(event.target.value)}
                                          placeholder="Optional site notes"
                                        />
                                      </label>
                                      <div className="flex flex-wrap items-center gap-2 md:col-span-4">
                                        <Button
                                          type="submit"
                                          size="sm"
                                          disabled={progressMutation.isPending}
                                        >
                                          Save progress update
                                        </Button>
                                        <Button
                                          type="button"
                                          size="sm"
                                          variant="ghost"
                                          onClick={() => setProgressEditRecId(null)}
                                        >
                                          Cancel
                                        </Button>
                                        {progressError ? (
                                          <span className="text-xs text-destructive" role="alert">
                                            {progressError}
                                          </span>
                                        ) : null}
                                        {progressMutation.isError ? (
                                          <span className="text-xs text-destructive" role="alert">
                                            {progressMutation.error.message}
                                          </span>
                                        ) : null}
                                      </div>
                                    </form>
                                  </td>
                                </tr>
                              ) : null}
                            </React.Fragment>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          ) : null}
        </CardContent>
      </Card>

      {/* Interactive Multi-Year Schedule Builder (Authorized Planners Only) */}
      {canPlan ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Layers className="h-4 w-4 text-primary" />
                  {editingDraftPlanId
                    ? "Edit draft roadmap schedule"
                    : "Multi-year schedule builder"}
                </CardTitle>
                <CardDescription>
                  Select projects, supply source-backed durations and dependencies, allocate fiscal
                  year envelopes, detect conflicts, and save roadmap scenarios.
                </CardDescription>
              </div>
              {editingDraftPlanId ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setEditingDraftPlanId(null);
                    setPlanNameInput("");
                  }}
                >
                  Cancel editing draft
                </Button>
              ) : null}
            </div>
          </CardHeader>
          <CardContent className="space-y-5">
            {runsQuery.isLoading ? (
              <LoadingState rows={2} />
            ) : runsQuery.isError ? (
              <ErrorState
                title="Recommendation runs unavailable"
                message={runsQuery.error.message}
                onRetry={() => void runsQuery.refetch()}
              />
            ) : runsQuery.data?.length ? (
              <form onSubmit={handleSaveOrUpdateRoadmap} className="space-y-5">
                <div className="grid gap-4 md:grid-cols-3">
                  <label className="space-y-1.5 text-sm font-medium">
                    Recommendation run
                    <select
                      aria-label="Roadmap recommendation run"
                      className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                      value={selectedRunId}
                      onChange={(event) => {
                        setSelectedRunId(event.target.value);
                        setManualSelectedIds([]);
                        previewMutation.reset();
                      }}
                    >
                      {runsQuery.data.map((run: RecommendationRunSummaryResponse) => (
                        <option key={run.id} value={run.id}>
                          {run.region_name || "Unspecified region"} · {run.methodology_version_code}
                          {run.is_synthetic ? " · synthetic" : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="space-y-1.5 text-sm font-medium">
                    Roadmap scenario name
                    <Input
                      aria-label="Roadmap scenario name"
                      value={planNameInput}
                      onChange={(event) => setPlanNameInput(event.target.value)}
                      placeholder="e.g. Khordha 3-Year Infrastructure Roadmap"
                    />
                  </label>
                  <label className="space-y-1.5 text-sm font-medium">
                    Total budget ceiling (INR)
                    <Input
                      aria-label="Roadmap budget ceiling"
                      type="number"
                      min="0"
                      max="100000000000"
                      value={budgetCeilingInput}
                      onChange={(event) => setBudgetCeilingInput(event.target.value)}
                    />
                  </label>
                </div>

                {/* Selection mode + project checklist */}
                <div className="space-y-3 rounded-md border border-border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-medium">Project selection</span>
                    <div className="flex gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant={selectionMode === "manual" ? "default" : "outline"}
                        onClick={() => setSelectionMode("manual")}
                      >
                        Select projects manually
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant={selectionMode === "optimize" ? "default" : "outline"}
                        onClick={() => setSelectionMode("optimize")}
                      >
                        Auto-optimize from budget
                      </Button>
                    </div>
                  </div>

                  {runItemsQuery.isLoading ? (
                    <LoadingState rows={2} />
                  ) : runItems.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      No recommendations found in this run.
                    </p>
                  ) : selectionMode === "manual" ? (
                    <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                      {runItems.map((item) => {
                        const checked = manualSelectedIds.includes(item.id);
                        return (
                          <label
                            key={item.id}
                            className="flex cursor-pointer items-center justify-between gap-3 rounded border border-border px-2.5 py-2 text-xs hover:bg-muted/30"
                          >
                            <span className="flex items-center gap-2">
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(event) => {
                                  const next = event.target.checked
                                    ? [...manualSelectedIds, item.id]
                                    : manualSelectedIds.filter((id) => id !== item.id);
                                  setManualSelectedIds(next);
                                  previewMutation.reset();
                                }}
                              />
                              <span className="font-medium">{item.intervention_title}</span>
                              <Badge variant="outline">{item.facility_category_code}</Badge>
                            </span>
                            <span className="tabular-nums text-muted-foreground">
                              Priority {item.priority_score?.toFixed(1) ?? "—"} ·{" "}
                              {formatInr(item.indicative_cost_inr)} ({item.cost_status})
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">
                      Uses the deterministic budget optimizer over costed items in this run, then
                      schedules selected projects in priority order.
                    </p>
                  )}
                </div>

                {/* Annual fiscal envelopes */}
                <div className="space-y-3 rounded-md border border-border p-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-medium">Annual fiscal envelopes</h3>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        setAnnualBudgets((prev) => [
                          ...prev,
                          {
                            year: String(
                              (Number(prev[prev.length - 1]?.year) || 2026) + 1
                            ),
                            budget_inr: "1000000",
                          },
                        ])
                      }
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Add fiscal year
                    </Button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {annualBudgets.map((row, idx) => (
                      <div key={`yr-${idx}`} className="flex items-center gap-2">
                        <Input
                          aria-label={`Fiscal year ${idx + 1}`}
                          type="number"
                          min="2000"
                          max="2200"
                          value={row.year}
                          onChange={(event) =>
                            setAnnualBudgets((curr) =>
                              curr.map((item, i) =>
                                i === idx ? { ...item, year: event.target.value } : item
                              )
                            )
                          }
                          placeholder="Year"
                          className="w-24"
                        />
                        <Input
                          aria-label={`Annual budget INR ${idx + 1}`}
                          type="number"
                          min="0"
                          value={row.budget_inr}
                          onChange={(event) =>
                            setAnnualBudgets((curr) =>
                              curr.map((item, i) =>
                                i === idx ? { ...item, budget_inr: event.target.value } : item
                              )
                            )
                          }
                          placeholder="Budget INR"
                        />
                        {annualBudgets.length > 1 ? (
                          <Button
                            type="button"
                            size="icon"
                            variant="ghost"
                            aria-label={`Remove fiscal year ${idx + 1}`}
                            onClick={() =>
                              setAnnualBudgets((curr) => curr.filter((_, i) => i !== idx))
                            }
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        ) : null}
                      </div>
                    ))}
                  </div>
                </div>

                {/* Source-backed project durations & dependencies */}
                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="space-y-2 rounded-md border border-border p-3">
                    <h3 className="text-sm font-medium">
                      Project durations &amp; provenance ({candidateProjects.length})
                    </h3>
                    {candidateProjects.length === 0 ? (
                      <p className="text-xs text-muted-foreground">
                        Select projects above to enter planner-verified durations (months + source).
                      </p>
                    ) : (
                      <div className="max-h-60 space-y-2 overflow-y-auto pr-1">
                        {candidateProjects.map((item) => {
                          const dur = durationInputs[item.id] ?? { months: "", source: "" };
                          return (
                            <div
                              key={item.id}
                              className="grid gap-2 rounded border border-border p-2 text-xs sm:grid-cols-[minmax(0,1fr)_5.5rem_minmax(0,0.8fr)]"
                            >
                              <span className="self-center truncate font-medium">
                                {item.intervention_title}
                              </span>
                              <Input
                                aria-label={`Duration months for ${item.id}`}
                                type="number"
                                min="1"
                                max="120"
                                value={dur.months}
                                onChange={(event) =>
                                  setDurationInputs((curr) => ({
                                    ...curr,
                                    [item.id]: { ...dur, months: event.target.value },
                                  }))
                                }
                                placeholder="Months"
                              />
                              <Input
                                aria-label={`Duration source for ${item.id}`}
                                value={dur.source}
                                onChange={(event) =>
                                  setDurationInputs((curr) => ({
                                    ...curr,
                                    [item.id]: { ...dur, source: event.target.value },
                                  }))
                                }
                                placeholder="Source"
                              />
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  <div className="space-y-2 rounded-md border border-border p-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-medium">Dependencies &amp; order</h3>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={candidateProjects.length < 2}
                        onClick={() =>
                          setDependencies((curr) => [
                            ...curr,
                            { recommendation_id: "", depends_on_recommendation_id: "" },
                          ])
                        }
                      >
                        <Plus className="h-3.5 w-3.5" />
                        Add dependency
                      </Button>
                    </div>
                    {dependencies.length === 0 ? (
                      <p className="text-xs text-muted-foreground">
                        No dependencies configured. Dependent work is scheduled after predecessor
                        completion; dependency cycles are flagged cleanly.
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {dependencies.map((dep, idx) => (
                          <div
                            key={`dep-${idx}`}
                            className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]"
                          >
                            <select
                              aria-label={`Roadmap predecessor ${idx + 1}`}
                              className="h-9 rounded-md border border-input bg-background px-2 text-xs"
                              value={dep.depends_on_recommendation_id}
                              onChange={(event) =>
                                setDependencies((curr) =>
                                  curr.map((item, i) =>
                                    i === idx
                                      ? { ...item, depends_on_recommendation_id: event.target.value }
                                      : item
                                  )
                                )
                              }
                            >
                              <option value="">Predecessor project</option>
                              {candidateProjects.map((item) => (
                                <option key={item.id} value={item.id}>
                                  {item.intervention_title}
                                </option>
                              ))}
                            </select>
                            <select
                              aria-label={`Roadmap dependent ${idx + 1}`}
                              className="h-9 rounded-md border border-input bg-background px-2 text-xs"
                              value={dep.recommendation_id}
                              onChange={(event) =>
                                setDependencies((curr) =>
                                  curr.map((item, i) =>
                                    i === idx
                                      ? { ...item, recommendation_id: event.target.value }
                                      : item
                                  )
                                )
                              }
                            >
                              <option value="">Dependent project</option>
                              {candidateProjects.map((item) => (
                                <option key={item.id} value={item.id}>
                                  {item.intervention_title}
                                </option>
                              ))}
                            </select>
                            <Button
                              type="button"
                              size="icon"
                              variant="ghost"
                              onClick={() =>
                                setDependencies((curr) => curr.filter((_, i) => i !== idx))
                              }
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                {builderError ? (
                  <p className="text-sm text-destructive" role="alert">
                    {builderError}
                  </p>
                ) : null}
                {previewMutation.isError ? (
                  <p className="text-sm text-destructive" role="alert">
                    {previewMutation.error.message}
                  </p>
                ) : null}
                {savePlanMutation.isError ? (
                  <p className="text-sm text-destructive" role="alert">
                    {savePlanMutation.error.message}
                  </p>
                ) : null}
                {updatePlanMutation.isError ? (
                  <p className="text-sm text-destructive" role="alert">
                    {updatePlanMutation.error.message}
                  </p>
                ) : null}

                <div className="flex flex-wrap gap-3">
                  <Button
                    type="button"
                    variant="outline"
                    disabled={previewMutation.isPending}
                    onClick={handlePreviewSchedule}
                  >
                    {previewMutation.isPending ? "Scheduling..." : "Preview multi-year schedule"}
                  </Button>
                  <Button
                    type="submit"
                    disabled={savePlanMutation.isPending || updatePlanMutation.isPending}
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    {editingDraftPlanId ? "Update draft roadmap" : "Save roadmap scenario"}
                  </Button>
                </div>
              </form>
            ) : (
              <EmptyState
                icon={CalendarRange}
                title="No recommendation runs available"
                description="Generate a recommendation run for an authorized region before building a roadmap."
              />
            )}

            {!runsQuery.isLoading && !runsQuery.isError ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <input
                  id="include-synthetic-roadmap-runs"
                  type="checkbox"
                  checked={includeSynthetic}
                  onChange={(event) => {
                    setIncludeSynthetic(event.target.checked);
                    setSelectedRunId("");
                    setManualSelectedIds([]);
                    previewMutation.reset();
                  }}
                />
                <label htmlFor="include-synthetic-roadmap-runs">Include synthetic demo runs</label>
              </div>
            ) : null}

            {/* Live Schedule Preview Output */}
            {schedulePreview ? (
              <div
                className="space-y-4 rounded-lg border border-border bg-muted/20 p-4"
                role="region"
                aria-label="Multi-year schedule preview"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-sm font-semibold">Schedule preview</div>
                  <Badge variant={statusBadgeVariant(schedulePreview.status)}>
                    {schedulePreview.status.replaceAll("_", " ")}
                  </Badge>
                </div>

                {schedulePreview.conflicts.length > 0 ? (
                  <div
                    role="alert"
                    className="rounded-md border border-amber-300/70 bg-amber-50/70 p-3 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100"
                  >
                    <p className="flex items-center gap-1.5 font-semibold">
                      <AlertTriangle className="h-4 w-4" />
                      Detected conflicts / unscheduled items ({schedulePreview.conflicts.length})
                    </p>
                    <ul className="mt-1.5 list-disc space-y-1 pl-5">
                      {schedulePreview.conflicts.map((conflict, index) => (
                        <li key={`preview-conflict-${index}`}>
                          <span className="font-medium">{conflict.conflict_type}:</span>{" "}
                          {conflict.message}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {schedulePreview.scheduled.length > 0 ? (
                  <div className="overflow-x-auto rounded-md border border-border bg-card">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                        <tr>
                          <th className="px-3 py-2">Intervention</th>
                          <th className="px-3 py-2">Period</th>
                          <th className="px-3 py-2">Duration</th>
                          <th className="px-3 py-2">Cost (Start FY)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {schedulePreview.scheduled.map((item) => (
                          <tr key={recordText(item, "recommendation_id")}>
                            <td className="px-3 py-2 font-medium">
                              {recordText(item, "intervention_title")}
                            </td>
                            <td className="px-3 py-2 font-mono">
                              {recordText(item, "start_period")} → {recordText(item, "end_period")}
                            </td>
                            <td className="px-3 py-2">
                              {recordNumber(item, "duration_months")} mo (
                              {recordText(item, "duration_source")})
                            </td>
                            <td className="px-3 py-2 tabular-nums">
                              {formatInr(recordNumber(item, "budgeted_cost_in_start_year_inr"))}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      {/* Scenario Comparison */}
      {(plansQuery.data?.length ?? 0) >= 2 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Compare roadmap scenarios</CardTitle>
            <CardDescription>
              Compare fiscal horizons, total scheduled costs, target villages, and timeline shifts
              between two saved roadmaps in the same scope.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto]">
              <select
                aria-label="Roadmap scenario A"
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={comparePlanAId}
                onChange={(event) => setComparePlanAId(event.target.value)}
              >
                <option value="">Select Scenario A</option>
                {plansQuery.data?.map((plan) => (
                  <option key={plan.id} value={plan.id}>
                    {plan.name}
                  </option>
                ))}
              </select>
              <select
                aria-label="Roadmap scenario B"
                className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                value={comparePlanBId}
                onChange={(event) => setComparePlanBId(event.target.value)}
              >
                <option value="">Select Scenario B</option>
                {plansQuery.data?.map((plan) => (
                  <option key={plan.id} value={plan.id}>
                    {plan.name}
                  </option>
                ))}
              </select>
              <Button
                type="button"
                variant="outline"
                disabled={
                  !comparePlanAId ||
                  !comparePlanBId ||
                  comparePlanAId === comparePlanBId ||
                  compareMutation.isPending
                }
                onClick={() =>
                  compareMutation.mutate({ planAId: comparePlanAId, planBId: comparePlanBId })
                }
              >
                Compare roadmaps
              </Button>
            </div>
            {compareMutation.isError ? (
              <p className="text-sm text-destructive" role="alert">
                {compareMutation.error.message}
              </p>
            ) : null}
            {compareMutation.data ? (
              <div className="space-y-3 rounded-md border border-border p-3 text-xs">
                <div className="grid gap-3 sm:grid-cols-4">
                  <div>
                    <div className="text-muted-foreground">Budget delta</div>
                    <div className="font-semibold tabular-nums">
                      {formatInr(compareMutation.data.budget_delta_inr)}
                    </div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Scheduled count</div>
                    <div className="font-semibold tabular-nums">
                      A: {compareMutation.data.plan_a_scheduled_count ?? 0} vs B:{" "}
                      {compareMutation.data.plan_b_scheduled_count ?? 0}
                    </div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Horizon A → B</div>
                    <div className="font-semibold tabular-nums">
                      {(compareMutation.data.plan_a_schedule_years ?? []).join(", ") || "—"} vs{" "}
                      {(compareMutation.data.plan_b_schedule_years ?? []).join(", ") || "—"}
                    </div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Beneficiary delta</div>
                    <div className="font-semibold tabular-nums">
                      {compareMutation.data.beneficiary_delta ?? 0} villages
                    </div>
                  </div>
                </div>
                {(compareMutation.data.item_diffs?.length ?? 0) > 0 ? (
                  <div className="overflow-x-auto rounded border border-border">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                        <tr>
                          <th className="px-3 py-1.5">Intervention</th>
                          <th className="px-3 py-1.5">Start FY (A)</th>
                          <th className="px-3 py-1.5">Start FY (B)</th>
                          <th className="px-3 py-1.5">Membership</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {compareMutation.data.item_diffs?.map((diff) => (
                          <tr key={diff.recommendation_id}>
                            <td className="px-3 py-1.5 font-medium">
                              {diff.intervention_title ?? diff.recommendation_id}
                            </td>
                            <td className="px-3 py-1.5 tabular-nums">
                              {diff.plan_a_start_year ?? "—"}
                            </td>
                            <td className="px-3 py-1.5 tabular-nums">
                              {diff.plan_b_start_year ?? "—"}
                            </td>
                            <td className="px-3 py-1.5">
                              <Badge
                                variant={
                                  diff.membership === "shared"
                                    ? "success"
                                    : diff.membership === "only_in_a"
                                      ? "secondary"
                                      : "warning"
                                }
                              >
                                {diff.membership.replaceAll("_", " ")}
                              </Badge>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
