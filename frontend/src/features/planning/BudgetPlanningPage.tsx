import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Calculator, CircleDollarSign, Pencil, X } from "lucide-react";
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
  type BudgetPlanCreatePayload,
  type DevelopmentBudgetPlanResponse,
} from "@/services/intelligenceService";
import { recommendationService } from "@/services/recommendationService";
import type { RecommendationRunSummaryResponse } from "@/types/api";

function formatInr(value: number | null | undefined): string {
  if (value === null || value === undefined) return "Unknown";
  return `₹${value.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

function recordText(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  return typeof value === "string" || typeof value === "number" ? String(value) : "—";
}

function parseBudgetLines(input: string, label: string): Record<string, number> {
  const parsed: Record<string, number> = {};
  for (const line of input.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const separator = trimmed.indexOf("=");
    if (separator <= 0 || separator === trimmed.length - 1) {
      throw new Error(`${label}: use one category=amount entry per line.`);
    }
    const key = trimmed.slice(0, separator).trim();
    const amount = Number(trimmed.slice(separator + 1).trim());
    if (
      !key ||
      key.length > 64 ||
      Object.hasOwn(parsed, key) ||
      !Number.isFinite(amount) ||
      amount < 0 ||
      amount > 100_000_000_000
    ) {
      throw new Error(`${label}: check category names and finite non-negative INR amounts.`);
    }
    parsed[key] = amount;
  }
  return parsed;
}

function parseAnnualBudgetLines(input: string): Array<{ year: number; budget_inr: number }> {
  const budgets: Array<{ year: number; budget_inr: number }> = [];
  const years = new Set<number>();
  for (const line of input.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const separator = trimmed.indexOf("=");
    const year = Number(trimmed.slice(0, separator).trim());
    const budget = Number(trimmed.slice(separator + 1).trim());
    if (
      separator <= 0 ||
      separator === trimmed.length - 1 ||
      !Number.isInteger(year) ||
      year < 2000 ||
      year > 2200 ||
      years.has(year) ||
      !Number.isFinite(budget) ||
      budget < 0 ||
      budget > 100_000_000_000
    ) {
      throw new Error("Annual budgets: use unique years from 2000–2200 with finite INR amounts.");
    }
    years.add(year);
    budgets.push({ year, budget_inr: budget });
  }
  return budgets;
}

export function BudgetPlanningPage() {
  const { hasPermission, user } = useAuth();
  const queryClient = useQueryClient();
  const canPlan = hasPermission("planning:simulate");
  const canReview = hasPermission("projects:approve");
  const [includeSynthetic, setIncludeSynthetic] = React.useState(false);
  const [selectedRunId, setSelectedRunId] = React.useState("");
  const [budgetInput, setBudgetInput] = React.useState("");
  const [planNameInput, setPlanNameInput] = React.useState("");
  const [sectorMinimumsInput, setSectorMinimumsInput] = React.useState("");
  const [sectorMaximumsInput, setSectorMaximumsInput] = React.useState("");
  const [maxVillageShareInput, setMaxVillageShareInput] = React.useState("");
  const [appliedConstraints, setAppliedConstraints] =
    React.useState<BudgetPlanCreatePayload["constraints"] | null>(null);
  const [annualBudgetsInput, setAnnualBudgetsInput] = React.useState("");
  const [durationInputs, setDurationInputs] = React.useState<
    Record<string, { months: string; source: string }>
  >({});
  const [dependencies, setDependencies] = React.useState<
    Array<{ recommendation_id: string; depends_on_recommendation_id: string }>
  >([]);
  const [planningInputError, setPlanningInputError] = React.useState("");
  const [editingPlanId, setEditingPlanId] = React.useState<string>("");
  const [detailsPlanId, setDetailsPlanId] = React.useState("");
  const [comparePlanAId, setComparePlanAId] = React.useState("");
  const [comparePlanBId, setComparePlanBId] = React.useState("");
  const [reviewNote, setReviewNote] = React.useState("");

  const runsQuery = useQuery({
    queryKey: ["budget-planning-runs", includeSynthetic],
    queryFn: () => recommendationService.listRuns(includeSynthetic),
  });
  const planMutation = useMutation({
    mutationFn: (input: {
      recommendation_run_id: string;
      budget_inr: number;
      constraints: BudgetPlanCreatePayload["constraints"];
    }) =>
      intelligenceService.optimizePortfolio(input),
  });
  const savedPlansQuery = useQuery({
    queryKey: ["persisted-budget-plans"],
    queryFn: () => intelligenceService.listBudgetPlans(),
    enabled: canPlan,
  });
  const savePlanMutation = useMutation({
    mutationFn: (payload: BudgetPlanCreatePayload) =>
      intelligenceService.createBudgetPlan(payload),
    onSuccess: async (plan) => {
      setDetailsPlanId(plan.id);
      await queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
    },
  });
  const updatePlanMutation = useMutation({
    mutationFn: (input: {
      planId: string;
      payload: Partial<Omit<BudgetPlanCreatePayload, "recommendation_run_id">>;
    }) => intelligenceService.updateBudgetPlan(input.planId, input.payload),
    onSuccess: async (plan) => {
      setEditingPlanId("");
      setDetailsPlanId(plan.id);
      await queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
      await queryClient.invalidateQueries({ queryKey: ["persisted-budget-plan", plan.id] });
    },
  });
  const submitPlanMutation = useMutation({
    mutationFn: (planId: string) => intelligenceService.submitBudgetPlan(planId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
    },
  });
  const reviewPlanMutation = useMutation({
    mutationFn: (input: { planId: string; decision: "approved" | "rejected"; note?: string }) =>
      intelligenceService.reviewBudgetPlan(input.planId, input.decision, input.note),
    onSuccess: async (plan) => {
      setReviewNote("");
      await queryClient.invalidateQueries({ queryKey: ["persisted-budget-plans"] });
      await queryClient.invalidateQueries({ queryKey: ["persisted-budget-plan", plan.id] });
    },
  });
  const comparePlansMutation = useMutation({
    mutationFn: (input: { planAId: string; planBId: string }) =>
      intelligenceService.compareBudgetPlans(input.planAId, input.planBId),
  });
  const selectedPlanQuery = useQuery({
    queryKey: ["persisted-budget-plan", detailsPlanId],
    queryFn: () => intelligenceService.getBudgetPlan(detailsPlanId),
    enabled: canPlan && Boolean(detailsPlanId),
  });

  React.useEffect(() => {
    if (!selectedRunId && runsQuery.data?.length) {
      setSelectedRunId(runsQuery.data[0].id);
    }
  }, [runsQuery.data, selectedRunId]);

  const selectedRun = runsQuery.data?.find(
    (run: RecommendationRunSummaryResponse) => run.id === selectedRunId
  );
  const parsedBudget = Number(budgetInput);
  const validBudget =
    budgetInput.trim().length > 0 &&
    Number.isFinite(parsedBudget) &&
    parsedBudget >= 0 &&
    parsedBudget <= 100_000_000_000;

  function runOptimization(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedRunId || !validBudget || !canPlan) return;
    setPlanningInputError("");
    try {
      const maximumShare = maxVillageShareInput.trim() ? Number(maxVillageShareInput) : undefined;
      if (
        maximumShare !== undefined &&
        (!Number.isFinite(maximumShare) || maximumShare <= 0 || maximumShare > 100)
      ) {
        throw new Error("Maximum village budget share must be greater than 0 and at most 100%.");
      }
      const constraints = {
        sector_min_inr: parseBudgetLines(sectorMinimumsInput, "Sector minimums"),
        sector_max_inr: parseBudgetLines(sectorMaximumsInput, "Sector maximums"),
        ...(maximumShare === undefined ? {} : { max_village_budget_share_pct: maximumShare }),
      };
      setAppliedConstraints(constraints);
      planMutation.mutate({
        recommendation_run_id: selectedRunId,
        budget_inr: parsedBudget,
        constraints,
      });
    } catch (error) {
      setPlanningInputError(
        error instanceof Error ? error.message : "Planning inputs are invalid."
      );
    }
  }

  function saveOptimizedPlan(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!planNameInput.trim() || !selectedRunId || !validBudget || !planMutation.data) return;
    if (!appliedConstraints) {
      setPlanningInputError("Optimize the portfolio with current constraints before saving.");
      return;
    }
    setPlanningInputError("");
    try {
      const availableIds = new Set(
        planMutation.data.selected
          .map((item) => recordText(item, "recommendation_id"))
          .filter((id) => id !== "—")
      );
      const durations: NonNullable<BudgetPlanCreatePayload["duration_inputs"]> = {};
      for (const [recommendationId, input] of Object.entries(durationInputs)) {
        const monthsText = input.months.trim();
        const source = input.source.trim();
        if (!monthsText && !source) continue;
        const months = Number(monthsText);
        if (
          !availableIds.has(recommendationId) ||
          !Number.isInteger(months) ||
          months < 1 ||
          months > 120 ||
          !source ||
          source.length > 240
        ) {
          throw new Error("Each duration must have 1–120 months and a source for a selected intervention.");
        }
        durations[recommendationId] = { months, source };
      }

      const dependencyInputs = dependencies.filter(
        (dependency) =>
          dependency.recommendation_id || dependency.depends_on_recommendation_id
      );
      for (const dependency of dependencyInputs) {
        if (
          !availableIds.has(dependency.recommendation_id) ||
          !availableIds.has(dependency.depends_on_recommendation_id) ||
          dependency.recommendation_id === dependency.depends_on_recommendation_id
        ) {
          throw new Error("Dependencies must connect two different selected interventions.");
        }
      }

      const planPayload = {
        name: planNameInput.trim(),
        budget_inr: parsedBudget,
        constraints: appliedConstraints,
        annual_budgets: parseAnnualBudgetLines(annualBudgetsInput),
        duration_inputs: durations,
        dependencies: dependencyInputs,
      };
      if (editingPlanId) {
        updatePlanMutation.mutate({ planId: editingPlanId, payload: planPayload });
      } else {
        savePlanMutation.mutate({
          recommendation_run_id: selectedRunId,
          ...planPayload,
        });
      }
    } catch (error) {
      setPlanningInputError(
        error instanceof Error ? error.message : "Planning inputs are invalid."
      );
    }
  }

  function loadDraftIntoEditor(plan: DevelopmentBudgetPlanResponse) {
    setEditingPlanId(plan.id);
    setSelectedRunId(plan.recommendation_run_id);
    setPlanNameInput(plan.name);
    setBudgetInput(plan.budget_inr !== null && plan.budget_inr !== undefined ? String(plan.budget_inr) : "");
    const c = (plan.constraints ?? {}) as {
      sector_min_inr?: Record<string, number>;
      sector_max_inr?: Record<string, number>;
      max_village_budget_share_pct?: number;
    };
    const minLines = Object.entries(c.sector_min_inr ?? {})
      .map(([k, v]) => `${k}=${v}`)
      .join("\n");
    const maxLines = Object.entries(c.sector_max_inr ?? {})
      .map(([k, v]) => `${k}=${v}`)
      .join("\n");
    setSectorMinimumsInput(minLines);
    setSectorMaximumsInput(maxLines);
    setMaxVillageShareInput(
      c.max_village_budget_share_pct !== undefined ? String(c.max_village_budget_share_pct) : ""
    );
    const schedInputs = ((plan.schedule ?? {}) as { inputs?: Record<string, unknown> }).inputs ?? {};
    const annual = Array.isArray(schedInputs.annual_budgets)
      ? (schedInputs.annual_budgets as Array<{ year: number; budget_inr: number }>)
          .map((item) => `${item.year}=${item.budget_inr}`)
          .join("\n")
      : "";
    setAnnualBudgetsInput(annual);
    const rawDurations = (schedInputs.duration_inputs ?? {}) as Record<
      string,
      { months?: number; source?: string }
    >;
    const mappedDurations: Record<string, { months: string; source: string }> = {};
    for (const [id, entry] of Object.entries(rawDurations)) {
      mappedDurations[id] = {
        months: entry.months !== undefined ? String(entry.months) : "",
        source: entry.source ?? "",
      };
    }
    setDurationInputs(mappedDurations);
    const rawDeps = Array.isArray(schedInputs.dependencies)
      ? (schedInputs.dependencies as Array<{
          recommendation_id: string;
          depends_on_recommendation_id: string;
        }>)
      : [];
    setDependencies(rawDeps);
    const normalizedConstraints = {
      sector_min_inr: c.sector_min_inr ?? {},
      sector_max_inr: c.sector_max_inr ?? {},
      ...(c.max_village_budget_share_pct !== undefined
        ? { max_village_budget_share_pct: c.max_village_budget_share_pct }
        : {}),
    };
    setAppliedConstraints(normalizedConstraints);
    setPlanningInputError("");
    if (plan.budget_inr !== null && plan.budget_inr !== undefined) {
      planMutation.mutate({
        recommendation_run_id: plan.recommendation_run_id,
        budget_inr: plan.budget_inr,
        constraints: normalizedConstraints,
      });
    }
  }
  if (!canPlan) {
    return (
      <EmptyState
        icon={Calculator}
        title="Planning permission required"
        description="Your assigned role does not permit budget-constrained portfolio planning."
      />
    );
  }

  return (
    <div className="gl-page space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge>Phase 9 · Budget Planning</Badge>
            <Badge variant="outline">Evidence-constrained</Badge>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            Budget-constrained portfolio
          </h1>
          <p className="max-w-3xl text-sm text-muted-foreground">
            Compare mutually exclusive recommendations against a budget ceiling. Only configured
            costs with source provenance are used; unknown costs stay excluded and visible.
          </p>
        </div>
        <Button variant="outline" size="sm" asChild>
          <Link to="/app/modules/development-roadmap">Open Development Roadmap</Link>
        </Button>
      </header>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Calculator className="h-4 w-4" />
            Optimization inputs
          </CardTitle>
          <CardDescription>
            Preview and saved snapshots use the same deterministic constraints. The constrained
            path is a bounded heuristic; planning does not create projects or approve expenditure.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {runsQuery.isLoading ? (
            <LoadingState rows={2} />
          ) : runsQuery.isError ? (
            <ErrorState
              title="Recommendation runs unavailable"
              message={runsQuery.error.message}
              onRetry={() => void runsQuery.refetch()}
            />
          ) : runsQuery.data?.length ? (
            <form className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(12rem,0.6fr)_auto]" onSubmit={runOptimization}>
              <label className="space-y-1.5 text-sm font-medium">
                Recommendation run · geographic scope
                <select
                  aria-label="Recommendation run"
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground"
                  value={selectedRunId}
                  onChange={(event) => {
                    setSelectedRunId(event.target.value);
                    setAppliedConstraints(null);
                    planMutation.reset();
                  }}
                >
                  {runsQuery.data.map((run) => (
                    <option key={run.id} value={run.id}>
                      {run.region_name || "Unspecified region"} · {run.methodology_version_code}
                      {run.is_synthetic ? " · synthetic fixture" : ""}
                    </option>
                  ))}
                </select>
                <span className="block text-xs font-normal text-muted-foreground">
                  Scope: {selectedRun?.region_name || "Unspecified region"}; authorization is
                  enforced by the API.
                </span>
              </label>
              <label className="space-y-1.5 text-sm font-medium">
                Budget ceiling (INR)
                <Input
                  aria-label="Budget ceiling in INR"
                  type="number"
                  min="0"
                  max="100000000000"
                  step="1"
                  value={budgetInput}
                  onChange={(event) => {
                    setBudgetInput(event.target.value);
                    setAppliedConstraints(null);
                    planMutation.reset();
                  }}
                  onBlur={() => planMutation.reset()}
                  placeholder="Enter a budget ceiling"
                />
              </label>
              <div className="flex items-end">
                <Button
                  type="submit"
                  className="w-full md:w-auto"
                  disabled={!validBudget || !selectedRunId || planMutation.isPending}
                >
                  <CircleDollarSign className="h-4 w-4" />
                  {planMutation.isPending ? "Optimizing…" : "Optimize portfolio"}
                </Button>
              </div>
              <details className="rounded-md border border-border p-3 md:col-span-3">
                <summary className="cursor-pointer text-sm font-medium">
                  Sector and village allocation constraints
                </summary>
                <div className="mt-4 grid gap-4 md:grid-cols-3">
                  <label className="space-y-1.5 text-sm font-medium">
                    Sector minimums (category=INR, one per line)
                    <textarea
                      aria-label="Sector minimums"
                      className="min-h-24 w-full rounded-md border border-input bg-background px-3 py-2 text-sm font-normal"
                      value={sectorMinimumsInput}
                      onChange={(event) => {
                        setSectorMinimumsInput(event.target.value);
                        setAppliedConstraints(null);
                        planMutation.reset();
                      }}
                      placeholder={"healthcare=500000\neducation=250000"}
                    />
                  </label>
                  <label className="space-y-1.5 text-sm font-medium">
                    Sector maximums (category=INR, one per line)
                    <textarea
                      aria-label="Sector maximums"
                      className="min-h-24 w-full rounded-md border border-input bg-background px-3 py-2 text-sm font-normal"
                      value={sectorMaximumsInput}
                      onChange={(event) => {
                        setSectorMaximumsInput(event.target.value);
                        setAppliedConstraints(null);
                        planMutation.reset();
                      }}
                      placeholder={"healthcare=2000000"}
                    />
                  </label>
                  <label className="space-y-1.5 text-sm font-medium">
                    Maximum village budget share (%)
                    <Input
                      aria-label="Maximum village budget share"
                      type="number"
                      min="0.01"
                      max="100"
                      step="0.01"
                      value={maxVillageShareInput}
                      onChange={(event) => {
                        setMaxVillageShareInput(event.target.value);
                        setAppliedConstraints(null);
                        planMutation.reset();
                      }}
                      placeholder="Optional"
                    />
                  </label>
                </div>
                <p className="mt-2 text-xs text-muted-foreground">
                  Constrained selection is deterministic but heuristic, not globally optimal.
                  Re-run optimization after changing these inputs.
                </p>
              </details>
              {selectedRun?.is_synthetic ? (
                <p className="text-xs font-medium text-amber-700 dark:text-amber-300 md:col-span-3">
                  Synthetic demo data is selected. This output is illustrative, not an official
                  planning result.
                </p>
              ) : null}
            </form>
          ) : (
            <EmptyState
              icon={Calculator}
              title="No recommendation runs available"
              description="Generate a recommendation run for an authorized region before optimizing a portfolio."
            />
          )}
          {!runsQuery.isLoading && !runsQuery.isError ? (
            <div className="mt-4 flex items-center gap-2 text-xs text-muted-foreground">
              <input
                id="include-synthetic-budget-runs"
                type="checkbox"
                checked={includeSynthetic}
                onChange={(event) => {
                  setIncludeSynthetic(event.target.checked);
                  setSelectedRunId("");
                  planMutation.reset();
                }}
              />
              <label htmlFor="include-synthetic-budget-runs">
                Include synthetic demo runs
              </label>
            </div>
          ) : null}
          {planningInputError ? (
            <p className="mt-3 text-sm text-destructive" role="alert">
              {planningInputError}
            </p>
          ) : null}
        </CardContent>
      </Card>

      {planMutation.isError ? (
        <ErrorState
          title="Portfolio optimization failed"
          message={planMutation.error.message}
          onRetry={() => planMutation.reset()}
        />
      ) : null}

      {planMutation.data ? (
        <section className="space-y-4" aria-label="Optimization results">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">
                    {editingPlanId ? "Update draft plan snapshot" : "Save a plan snapshot"}
                  </CardTitle>
                  <CardDescription>
                    {editingPlanId
                      ? "Recompute and update the selected draft plan snapshot before submission."
                      : "Save this constrained preview and its source-backed schedule assumptions as a draft snapshot. This does not authorize or execute expenditure."}
                  </CardDescription>
                </div>
                {editingPlanId ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setEditingPlanId("")}
                  >
                    <X className="h-3.5 w-3.5" />
                    Cancel edit
                  </Button>
                ) : null}
              </div>
            </CardHeader>
            <CardContent>
              <form
                className="space-y-4"
                onSubmit={saveOptimizedPlan}
              >
                <div className="flex flex-col gap-3 sm:flex-row">
                  <Input
                    aria-label="Plan name"
                    value={planNameInput}
                    onChange={(event) => setPlanNameInput(event.target.value)}
                    maxLength={180}
                    placeholder="Name this development plan"
                  />
                  <Button
                    type="submit"
                    disabled={
                      !planNameInput.trim() ||
                      !validBudget ||
                      savePlanMutation.isPending ||
                      updatePlanMutation.isPending ||
                      !selectedRunId
                    }
                  >
                    {editingPlanId
                      ? updatePlanMutation.isPending
                        ? "Updating…"
                        : "Update draft snapshot"
                      : savePlanMutation.isPending
                        ? "Saving…"
                        : "Save draft snapshot"}
                  </Button>
                </div>

                <details className="rounded-md border border-border p-3">
                  <summary className="cursor-pointer text-sm font-medium">
                    Source-backed multi-year schedule
                  </summary>
                  <div className="mt-4 grid gap-4 md:grid-cols-2">
                    <label className="space-y-1.5 text-sm font-medium">
                      Annual budget envelopes (year=INR, one per line)
                      <textarea
                        aria-label="Annual budget envelopes"
                        className="min-h-24 w-full rounded-md border border-input bg-background px-3 py-2 text-sm font-normal"
                        value={annualBudgetsInput}
                        onChange={(event) => setAnnualBudgetsInput(event.target.value)}
                        placeholder={"2027=5000000\n2028=7000000"}
                      />
                    </label>
                  </div>

                  <div className="mt-4 space-y-3">
                    <h3 className="text-sm font-medium">Selected intervention durations</h3>
                    <p className="text-xs text-muted-foreground">
                      Supply a duration and its source only when known. Unprovided durations remain
                      unscheduled.
                    </p>
                    {planMutation.data.selected.length ? (
                      planMutation.data.selected.map((item, index) => {
                        const recommendationId = recordText(item, "recommendation_id");
                        if (recommendationId === "—") return null;
                        const duration = durationInputs[recommendationId] ?? {
                          months: "",
                          source: "",
                        };
                        return (
                          <div
                            key={recommendationId}
                            className="grid gap-2 rounded-md border border-border p-3 sm:grid-cols-[minmax(0,1fr)_8rem_minmax(10rem,0.8fr)]"
                          >
                            <span className="self-center text-sm">
                              {recordText(item, "intervention_title") || `Intervention ${index + 1}`}
                            </span>
                            <Input
                              aria-label={`Duration months for ${recommendationId}`}
                              type="number"
                              min="1"
                              max="120"
                              value={duration.months}
                              onChange={(event) =>
                                setDurationInputs((current) => ({
                                  ...current,
                                  [recommendationId]: {
                                    ...duration,
                                    months: event.target.value,
                                  },
                                }))
                              }
                              placeholder="Months"
                            />
                            <Input
                              aria-label={`Duration source for ${recommendationId}`}
                              value={duration.source}
                              onChange={(event) =>
                                setDurationInputs((current) => ({
                                  ...current,
                                  [recommendationId]: {
                                    ...duration,
                                    source: event.target.value,
                                  },
                                }))
                              }
                              maxLength={240}
                              placeholder="Source"
                            />
                          </div>
                        );
                      })
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        Optimize the selected run first to enter per-intervention duration inputs.
                      </p>
                    )}
                  </div>

                  <div className="mt-4 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm font-medium">Dependencies</h3>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={planMutation.data.selected.length < 2}
                        onClick={() =>
                          setDependencies((current) => [
                            ...current,
                            { recommendation_id: "", depends_on_recommendation_id: "" },
                          ])
                        }
                      >
                        Add dependency
                      </Button>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      Select a predecessor and dependent intervention. Cycles are rejected by the
                      scheduling service.
                    </p>
                    {dependencies.map((dependency, index) => (
                      <div
                        key={`dependency-${index}`}
                        className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]"
                      >
                        <select
                          aria-label={`Predecessor intervention ${index + 1}`}
                          className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                          value={dependency.depends_on_recommendation_id}
                          onChange={(event) =>
                            setDependencies((current) =>
                              current.map((item, itemIndex) =>
                                itemIndex === index
                                  ? { ...item, depends_on_recommendation_id: event.target.value }
                                  : item
                              )
                            )
                          }
                        >
                          <option value="">Predecessor</option>
                          {planMutation.data.selected.map((item) => {
                            const id = recordText(item, "recommendation_id");
                            return id === "—" ? null : (
                              <option key={id} value={id}>
                                {recordText(item, "intervention_title")}
                              </option>
                            );
                          })}
                        </select>
                        <select
                          aria-label={`Dependent intervention ${index + 1}`}
                          className="h-10 rounded-md border border-input bg-background px-3 text-sm"
                          value={dependency.recommendation_id}
                          onChange={(event) =>
                            setDependencies((current) =>
                              current.map((item, itemIndex) =>
                                itemIndex === index
                                  ? { ...item, recommendation_id: event.target.value }
                                  : item
                              )
                            )
                          }
                        >
                          <option value="">Dependent intervention</option>
                          {planMutation.data.selected.map((item) => {
                            const id = recordText(item, "recommendation_id");
                            return id === "—" ? null : (
                              <option key={id} value={id}>
                                {recordText(item, "intervention_title")}
                              </option>
                            );
                          })}
                        </select>
                        <Button
                          type="button"
                          variant="ghost"
                          onClick={() =>
                            setDependencies((current) =>
                              current.filter((_, itemIndex) => itemIndex !== index)
                            )
                          }
                        >
                          Remove
                        </Button>
                      </div>
                    ))}
                  </div>
                </details>
              </form>
              {planningInputError ? (
                <p className="mt-2 text-sm text-destructive" role="alert">
                  {planningInputError}
                </p>
              ) : null}
              {savePlanMutation.isError ? (
                <p className="mt-2 text-sm text-destructive" role="alert">
                  Could not save plan: {savePlanMutation.error.message}
                </p>
              ) : null}
              {updatePlanMutation.isError ? (
                <p className="mt-2 text-sm text-destructive" role="alert">
                  Could not update plan: {updatePlanMutation.error.message}
                </p>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">Optimization result</CardTitle>
                  <CardDescription>
                    {selectedRun?.region_name || "Selected recommendation run"} ·{" "}
                    {planMutation.data.method}
                  </CardDescription>
                </div>
                <Badge
                  variant={
                    planMutation.data.status === "calculated" ? "success" : "warning"
                  }
                >
                  {planMutation.data.status.replaceAll("_", " ")}
                </Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-4">
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Budget ceiling</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {formatInr(planMutation.data.budget_inr)}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Selected cost</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {formatInr(planMutation.data.total_cost_inr)}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Remaining budget</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {formatInr(planMutation.data.remaining_budget_inr)}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Deduplicated beneficiaries</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {planMutation.data.deduplicated_beneficiary_count ?? "Unknown"}
                  </p>
                </div>
              </div>
              {planMutation.data.sector_allocations_inr &&
              Object.keys(planMutation.data.sector_allocations_inr).length > 0 ? (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-medium text-muted-foreground">Sector allocation:</span>
                  {Object.entries(planMutation.data.sector_allocations_inr).map(
                    ([sector, amount]) => (
                      <Badge key={sector} variant="outline">
                        {sector}: {formatInr(amount)}
                      </Badge>
                    )
                  )}
                  {planMutation.data.village_budget_cap_inr !== undefined ? (
                    <Badge variant="secondary">
                      Village cap: {formatInr(planMutation.data.village_budget_cap_inr)}
                    </Badge>
                  ) : null}
                </div>
              ) : null}
            </CardContent>
          </Card>

          {planMutation.data.limitations.length ? (
            <div className="rounded-lg border border-amber-300/70 bg-amber-50/60 p-3 text-sm text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              <p className="flex items-center gap-2 font-medium">
                <AlertTriangle className="h-4 w-4" />
                Planning limitations
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-xs">
                {planMutation.data.limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </div>
          ) : null}

          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Selected interventions ({planMutation.data.selected.length})
              </CardTitle>
              <CardDescription>
                Cost status and source are shown for every selected item. Estimates are not
                sanctioned costs.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {planMutation.data.selected.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[42rem] text-left text-sm">
                    <thead className="border-b border-border text-xs text-muted-foreground">
                      <tr>
                        <th className="px-2 py-2 font-medium">Intervention</th>
                        <th className="px-2 py-2 font-medium">Sector</th>
                        <th className="px-2 py-2 font-medium">Priority</th>
                        <th className="px-2 py-2 font-medium">Cost</th>
                        <th className="px-2 py-2 font-medium">Evidence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {planMutation.data.selected.map((item, index) => (
                        <tr
                          key={recordText(item, "recommendation_id") || index}
                          className="border-b border-border/70 last:border-0"
                        >
                          <td className="px-2 py-3">
                            <div>{recordText(item, "intervention_title")}</div>
                            <div className="text-xs text-muted-foreground">
                              Village: {recordText(item, "village_id")}
                            </div>
                          </td>
                          <td className="px-2 py-3">{recordText(item, "facility_category_code")}</td>
                          <td className="px-2 py-3 tabular-nums">
                            {recordText(item, "priority_score")}
                          </td>
                          <td className="px-2 py-3 tabular-nums">
                            {formatInr(Number(recordText(item, "cost_inr")))}
                          </td>
                          <td className="px-2 py-3">
                            <span>{recordText(item, "cost_status")}</span>
                            <span className="block text-xs text-muted-foreground">
                              {recordText(item, "cost_source")}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  No costed interventions fit the supplied budget.
                </p>
              )}
            </CardContent>
          </Card>

          {planMutation.data.missing_cost_inputs.length ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">
                  Costs left unknown ({planMutation.data.missing_cost_inputs.length})
                </CardTitle>
                <CardDescription>
                  These recommendations were not assigned invented values and were excluded from
                  optimization.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                {planMutation.data.missing_cost_inputs.map((item, index) => (
                  <div
                    key={recordText(item, "recommendation_id") || index}
                    className="rounded-md border border-border p-3 text-sm"
                  >
                    <p className="font-medium">{recordText(item, "intervention_title")}</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {recordText(item, "reason")} · status: {recordText(item, "cost_status")}
                    </p>
                  </div>
                ))}
              </CardContent>
            </Card>
          ) : null}

          {planMutation.data.excluded.length ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">
                  Other alternatives ({planMutation.data.excluded.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {planMutation.data.excluded.map((item, index) => (
                  <p
                    key={recordText(item, "recommendation_id") || index}
                    className="text-sm text-muted-foreground"
                  >
                    {recordText(item, "recommendation_id")}: {recordText(item, "reason")}
                  </p>
                ))}
              </CardContent>
            </Card>
          ) : null}
        </section>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Saved plans</CardTitle>
          <CardDescription>
            The latest 50 immutable plan snapshots in your authorized scope. Drafts can be
            submitted for review; approval permissions remain enforced by the API.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {savedPlansQuery.isLoading ? (
            <LoadingState rows={2} />
          ) : savedPlansQuery.isError ? (
            <ErrorState
              title="Saved plans unavailable"
              message={savedPlansQuery.error.message}
              onRetry={() => void savedPlansQuery.refetch()}
            />
          ) : savedPlansQuery.data?.length ? (
            <div className="space-y-4">
              {savedPlansQuery.data.length > 1 ? (
                <div className="grid gap-3 rounded-md border border-border p-3 md:grid-cols-[1fr_1fr_auto]">
                  <label className="space-y-1.5 text-sm font-medium">
                    Compare plan A
                    <select
                      aria-label="Compare plan A"
                      className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                      value={comparePlanAId}
                      onChange={(event) => {
                        setComparePlanAId(event.target.value);
                        comparePlansMutation.reset();
                      }}
                    >
                      <option value="">Select a saved plan</option>
                      {savedPlansQuery.data.map((plan) => (
                        <option key={plan.id} value={plan.id}>
                          {plan.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="space-y-1.5 text-sm font-medium">
                    Compare plan B
                    <select
                      aria-label="Compare plan B"
                      className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                      value={comparePlanBId}
                      onChange={(event) => {
                        setComparePlanBId(event.target.value);
                        comparePlansMutation.reset();
                      }}
                    >
                      <option value="">Select a saved plan</option>
                      {savedPlansQuery.data.map((plan) => (
                        <option key={plan.id} value={plan.id}>
                          {plan.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <Button
                    type="button"
                    className="self-end"
                    disabled={
                      !comparePlanAId ||
                      !comparePlanBId ||
                      comparePlanAId === comparePlanBId ||
                      comparePlansMutation.isPending
                    }
                    onClick={() =>
                      comparePlansMutation.mutate({
                        planAId: comparePlanAId,
                        planBId: comparePlanBId,
                      })
                    }
                  >
                    {comparePlansMutation.isPending ? "Comparing…" : "Compare snapshots"}
                  </Button>
                  {comparePlansMutation.isError ? (
                    <p className="text-sm text-destructive md:col-span-3" role="alert">
                      Could not compare plans: {comparePlansMutation.error.message}
                    </p>
                  ) : null}
                  {comparePlansMutation.data ? (
                    <div className="space-y-3 md:col-span-3">
                      <div className="grid gap-2 text-sm sm:grid-cols-5">
                        <p>
                          Budget change: {formatInr(comparePlansMutation.data.budget_delta_inr)}
                        </p>
                        <p>
                          Selected cost delta: {formatInr(comparePlansMutation.data.cost_delta_inr)}
                        </p>
                        <p>Shared recommendations: {comparePlansMutation.data.shared_recommendations.length}</p>
                        <p>Only in A: {comparePlansMutation.data.only_in_a.length}</p>
                        <p>Only in B: {comparePlansMutation.data.only_in_b.length}</p>
                      </div>
                      {comparePlansMutation.data.item_diffs?.length ? (
                        <div className="overflow-x-auto rounded border border-border">
                          <table className="w-full text-left text-xs">
                            <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                              <tr>
                                <th className="px-2 py-1.5 font-medium">Intervention</th>
                                <th className="px-2 py-1.5 font-medium">Sector</th>
                                <th className="px-2 py-1.5 font-medium">Cost</th>
                                <th className="px-2 py-1.5 font-medium">Comparison</th>
                              </tr>
                            </thead>
                            <tbody>
                              {comparePlansMutation.data.item_diffs.map((diff) => (
                                <tr key={diff.recommendation_id} className="border-b border-border/60 last:border-0">
                                  <td className="px-2 py-1.5">
                                    {diff.intervention_title || diff.recommendation_id}
                                  </td>
                                  <td className="px-2 py-1.5">{diff.facility_category_code ?? "—"}</td>
                                  <td className="px-2 py-1.5 tabular-nums">{formatInr(diff.cost_inr)}</td>
                                  <td className="px-2 py-1.5">
                                    <Badge
                                      variant={
                                        diff.membership === "shared"
                                          ? "success"
                                          : diff.membership === "only_in_a"
                                            ? "outline"
                                            : "secondary"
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
                </div>
              ) : null}

              {savedPlansQuery.data.map((plan) => (
                <div
                  key={plan.id}
                  className="space-y-3 rounded-md border border-border p-3"
                >
                  <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{plan.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {formatInr(plan.budget_inr)} · {plan.created_at ?? "Date unavailable"} ·{" "}
                        {plan.region_entity_id ? "Scoped geography" : "Unspecified geography"}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={plan.status === "approved" ? "success" : "outline"}>
                        {plan.status.replaceAll("_", " ")}
                      </Badge>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        aria-label={`View details for ${plan.name}`}
                        onClick={() =>
                          setDetailsPlanId((current) => (current === plan.id ? "" : plan.id))
                        }
                      >
                        {detailsPlanId === plan.id ? "Hide details" : "Details"}
                      </Button>
                      {plan.status === "draft" && plan.created_by === user?.id ? (
                        <>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            aria-label={`Edit draft ${plan.name}`}
                            onClick={() => loadDraftIntoEditor(plan)}
                          >
                            <Pencil className="h-3.5 w-3.5" />
                            Edit draft
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={submitPlanMutation.isPending}
                            onClick={() => submitPlanMutation.mutate(plan.id)}
                          >
                            Submit for review
                          </Button>
                        </>
                      ) : null}
                    </div>
                  </div>
                  {canReview &&
                  plan.status === "pending_review" &&
                  plan.created_by !== user?.id ? (
                    <div className="flex flex-col gap-2 sm:flex-row">
                      <Input
                        aria-label={`Review note for ${plan.name}`}
                        value={reviewNote}
                        maxLength={2000}
                        onChange={(event) => setReviewNote(event.target.value)}
                        placeholder="Optional approval note; required when rejecting"
                      />
                      <Button
                        type="button"
                        size="sm"
                        disabled={reviewPlanMutation.isPending}
                        onClick={() =>
                          reviewPlanMutation.mutate({ planId: plan.id, decision: "approved" })
                        }
                      >
                        Approve
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={reviewPlanMutation.isPending || !reviewNote.trim()}
                        onClick={() =>
                          reviewPlanMutation.mutate({
                            planId: plan.id,
                            decision: "rejected",
                            note: reviewNote.trim(),
                          })
                        }
                      >
                        Reject
                      </Button>
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">No saved plans in your authorized scope.</p>
          )}
          {submitPlanMutation.isError ? (
            <p className="mt-3 text-sm text-destructive" role="alert">
              Could not submit plan: {submitPlanMutation.error.message}
            </p>
          ) : null}
          {reviewPlanMutation.isError ? (
            <p className="mt-3 text-sm text-destructive" role="alert">
              Could not review plan: {reviewPlanMutation.error.message}
            </p>
          ) : null}
        </CardContent>
      </Card>

      {detailsPlanId ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Plan snapshot details</CardTitle>
            <CardDescription>
              Stored constraints, scheduling inputs/results and maker-checker review metadata.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {selectedPlanQuery.isLoading ? (
              <LoadingState rows={2} />
            ) : selectedPlanQuery.isError ? (
              <ErrorState
                title="Plan details unavailable"
                message={selectedPlanQuery.error.message}
                onRetry={() => void selectedPlanQuery.refetch()}
              />
            ) : selectedPlanQuery.data ? (
              <PlanSnapshotDetails plan={selectedPlanQuery.data} />
            ) : null}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

function PlanSnapshotDetails({ plan }: { plan: DevelopmentBudgetPlanResponse }) {
  const scheduleResult = ((plan.schedule ?? {}) as {
    result?: {
      status?: string;
      scheduled?: Array<Record<string, unknown>>;
      unscheduled?: Array<Record<string, unknown>>;
      annual_remaining_budget_inr?: Record<string, number>;
    };
  }).result;
  const scheduled = scheduleResult?.scheduled ?? [];
  const unscheduled = scheduleResult?.unscheduled ?? [];
  const annualRemaining = scheduleResult?.annual_remaining_budget_inr ?? {};

  return (
    <div className="space-y-4 text-sm">
      <div className="grid gap-3 sm:grid-cols-3">
        <p>State: {plan.status.replaceAll("_", " ")}</p>
        <p>Budget: {formatInr(plan.budget_inr)}</p>
        <p>Selected cost: {formatInr(plan.result?.total_cost_inr)}</p>
        <p>Created by: {plan.created_by ?? "Unavailable"}</p>
        <p>Reviewed by: {plan.reviewed_by ?? "Not reviewed"}</p>
        <p>Reviewed at: {plan.reviewed_at ?? "Not reviewed"}</p>
      </div>
      {plan.review_note ? <p className="text-xs text-muted-foreground">Review note: {plan.review_note}</p> : null}

      {scheduled.length ? (
        <section className="space-y-2">
          <h3 className="font-medium">Scheduled annual interventions ({scheduled.length})</h3>
          <div className="overflow-x-auto rounded border border-border">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                <tr>
                  <th className="px-2 py-1.5 font-medium">Intervention</th>
                  <th className="px-2 py-1.5 font-medium">Fiscal years</th>
                  <th className="px-2 py-1.5 font-medium">Duration</th>
                  <th className="px-2 py-1.5 font-medium">Start-year cost</th>
                </tr>
              </thead>
              <tbody>
                {scheduled.map((item, idx) => (
                  <tr key={recordText(item, "recommendation_id") || idx} className="border-b border-border/60 last:border-0">
                    <td className="px-2 py-1.5">{recordText(item, "intervention_title")}</td>
                    <td className="px-2 py-1.5 tabular-nums">
                      {recordText(item, "start_year")}–{recordText(item, "end_year")}
                    </td>
                    <td className="px-2 py-1.5">
                      {recordText(item, "duration_months")} mo ({recordText(item, "duration_source")})
                    </td>
                    <td className="px-2 py-1.5 tabular-nums">
                      {formatInr(Number(recordText(item, "budgeted_cost_in_start_year_inr")))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {unscheduled.length ? (
        <section className="space-y-1">
          <h3 className="font-medium">Unscheduled interventions ({unscheduled.length})</h3>
          <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
            {unscheduled.map((item, idx) => (
              <li key={recordText(item, "recommendation_id") || idx}>
                {recordText(item, "recommendation_id")}: {recordText(item, "reason")}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {Object.keys(annualRemaining).length ? (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-muted-foreground">Annual remaining budget:</span>
          {Object.entries(annualRemaining).map(([year, remaining]) => (
            <Badge key={year} variant="outline">
              {year}: {formatInr(remaining)}
            </Badge>
          ))}
        </div>
      ) : null}

      <details className="rounded-md border border-border p-3">
        <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
          Raw stored constraints and schedule JSON
        </summary>
        <div className="mt-3 grid gap-4 lg:grid-cols-2">
          <section>
            <h4 className="mb-1 text-xs font-medium">Constraints</h4>
            <pre className="overflow-x-auto rounded-md bg-muted p-3 text-xs">
              {JSON.stringify(plan.constraints, null, 2)}
            </pre>
          </section>
          <section>
            <h4 className="mb-1 text-xs font-medium">Schedule inputs and result</h4>
            <pre className="overflow-x-auto rounded-md bg-muted p-3 text-xs">
              {JSON.stringify(plan.schedule, null, 2)}
            </pre>
          </section>
        </div>
      </details>
    </div>
  );
}
