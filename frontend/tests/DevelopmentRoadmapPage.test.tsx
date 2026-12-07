import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DevelopmentRoadmapPage } from "@/features/planning/DevelopmentRoadmapPage";
import type { DevelopmentBudgetPlanResponse } from "@/services/intelligenceService";

const {
  listRuns,
  listRunItems,
  listBudgetPlans,
  previewRoadmapSchedule,
  createBudgetPlan,
  updateBudgetPlan,
  updateProjectProgress,
  compareBudgetPlans,
  submitBudgetPlan,
  reviewBudgetPlan,
  mockUseAuth,
} = vi.hoisted(() => ({
  listRuns: vi.fn(),
  listRunItems: vi.fn(),
  listBudgetPlans: vi.fn(),
  previewRoadmapSchedule: vi.fn(),
  createBudgetPlan: vi.fn(),
  updateBudgetPlan: vi.fn(),
  updateProjectProgress: vi.fn(),
  compareBudgetPlans: vi.fn(),
  submitBudgetPlan: vi.fn(),
  reviewBudgetPlan: vi.fn(),
  mockUseAuth: vi.fn(),
}));

vi.mock("@/contexts/auth-context", () => ({
  useAuth: () => mockUseAuth(),
}));

vi.mock("@/services/recommendationService", () => ({
  recommendationService: { listRuns, listRunItems },
}));

vi.mock("@/services/intelligenceService", () => ({
  intelligenceService: {
    listBudgetPlans,
    previewRoadmapSchedule,
    createBudgetPlan,
    updateBudgetPlan,
    updateProjectProgress,
    compareBudgetPlans,
    submitBudgetPlan,
    reviewBudgetPlan,
  },
}));

function makePlanFixture(
  overrides: Partial<DevelopmentBudgetPlanResponse> = {}
): DevelopmentBudgetPlanResponse {
  return {
    id: "plan-1",
    organization_id: "org-1",
    region_entity_id: null,
    recommendation_run_id: "run-1",
    created_by: "planner-1",
    name: "Khordha 2-Year Roadmap",
    budget_inr: 900000,
    constraints: {},
    result: {
      status: "ok",
      selected: [],
      excluded: [],
      missing_cost_inputs: [],
      budget_inr: 900000,
      total_cost_inr: 500000,
      deduplicated_beneficiary_count: 1,
      method: "Deterministic test fixture",
      limitations: [],
    },
    schedule: {
      annual_budgets: [
        { year: 2027, budget_inr: 500000 },
        { year: 2028, budget_inr: 400000 },
      ],
      duration_inputs: {
        "rec-1": { months: 12, source: "PHE SOR 2026" },
      },
      dependencies: [],
      result: {
        status: "partially_scheduled",
        scheduled: [
          {
            recommendation_id: "rec-1",
            intervention_title: "Piped Water Supply",
            start_year: 2027,
            start_month: 1,
            end_year: 2027,
            end_month: 12,
            start_period: "FY2027-M01",
            end_period: "FY2027-M12",
          },
        ],
        unscheduled: [
          {
            recommendation_id: "rec-2",
            reason: "Duration is not configured; no duration is inferred.",
          },
        ],
        conflicts: [
          {
            recommendation_id: "rec-2",
            conflict_type: "missing_duration",
            message: "Duration missing for School Upgrade.",
          },
        ],
      },
    },
    projects: [
      {
        id: "proj-1",
        plan_id: "plan-1",
        recommendation_id: "rec-1",
        village_id: "vil-1",
        facility_category_code: "drinking_water",
        intervention_title: "Piped Water Supply",
        priority_score: 92,
        expected_beneficiaries: 450,
        cost_inr: 500000,
        cost_status: "user_configured",
        cost_source: "PHE SOR 2026",
        duration_months: 12,
        duration_source: "PHE SOR 2026",
        depends_on_recommendation_ids: [],
        scheduled_start_year: 2027,
        scheduled_start_month: 1,
        scheduled_end_year: 2027,
        scheduled_end_month: 12,
        start_period: "FY2027-M01",
        end_period: "FY2027-M12",
        schedule_status: "scheduled",
        schedule_reason: null,
        implementation_status: "not_started",
        progress_pct: null,
        progress_source: null,
        progress_notes: null,
        status_updated_at: null,
      },
      {
        id: "proj-2",
        plan_id: "plan-1",
        recommendation_id: "rec-2",
        village_id: "vil-2",
        facility_category_code: "education",
        intervention_title: "School Upgrade",
        priority_score: 74,
        expected_beneficiaries: 260,
        cost_inr: 350000,
        cost_status: "estimated",
        cost_source: "PWD Estimate",
        duration_months: null,
        duration_source: null,
        depends_on_recommendation_ids: ["rec-1"],
        scheduled_start_year: null,
        scheduled_start_month: null,
        scheduled_end_year: null,
        scheduled_end_month: null,
        start_period: null,
        end_period: null,
        schedule_status: "unscheduled",
        schedule_reason: "Duration missing for School Upgrade.",
        implementation_status: "unable_to_verify",
        progress_pct: null,
        progress_source: null,
        progress_notes: null,
        status_updated_at: null,
      },
    ],
    roadmap_summary: {
      total_projects: 2,
      scheduled_count: 1,
      unscheduled_count: 1,
      conflict_count: 1,
      yearly_allocations: [
        {
          year: 2027,
          budget_inr: 500000,
          allocated_inr: 500000,
          remaining_inr: 0,
          project_count: 1,
          beneficiary_villages_count: 1,
          expected_beneficiaries_sum: 450,
        },
        {
          year: 2028,
          budget_inr: 400000,
          allocated_inr: 0,
          remaining_inr: 400000,
          project_count: 0,
          beneficiary_villages_count: 0,
          expected_beneficiaries_sum: 0,
        },
      ],
      total_scheduled_cost_inr: 500000,
      scheduled_beneficiary_villages: 1,
      verified_progress_count: 0,
      average_verified_progress_pct: null,
      implementation_status_counts: { not_started: 1, unable_to_verify: 1 },
    },
    status: "draft",
    reviewed_by: null,
    reviewed_at: null,
    review_note: null,
    is_synthetic: false,
    created_at: "2026-12-06T10:00:00Z",
    updated_at: "2026-12-06T10:00:00Z",
    ...overrides,
  };
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <DevelopmentRoadmapPage />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("DevelopmentRoadmapPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockUseAuth.mockReturnValue({
      user: {
        id: "planner-1",
        roles: [{ name: "district_planner" }],
      },
      hasPermission: (perm: string) =>
        perm === "recommendation:read" || perm === "planning:simulate",
    });
    listRuns.mockResolvedValue([
      {
        id: "run-1",
        region_name: "Khordha",
        methodology_version_code: "v1.0",
        is_synthetic: false,
      },
    ]);
    listRunItems.mockResolvedValue({
      items: [
        {
          id: "rec-1",
          intervention_title: "Piped Water Supply",
          facility_category_code: "drinking_water",
          priority_score: 92,
          indicative_cost_inr: 500000,
          cost_status: "user_configured",
        },
        {
          id: "rec-2",
          intervention_title: "School Upgrade",
          facility_category_code: "education",
          priority_score: 74,
          indicative_cost_inr: 350000,
          cost_status: "estimated",
        },
      ],
    });
    listBudgetPlans.mockResolvedValue([makePlanFixture()]);
  });

  it("renders empty and error states accurately", async () => {
    listBudgetPlans.mockRejectedValueOnce(new Error("Plans service unreachable"));
    renderPage();

    expect(await screen.findByText("Roadmap scenarios unavailable")).toBeInTheDocument();
    expect(screen.getByText("Plans service unreachable")).toBeInTheDocument();

    listBudgetPlans.mockResolvedValueOnce([]);
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No saved roadmap scenarios yet")).toBeInTheDocument();
  });

  it("displays persisted schedule, conflicts, and requires provenance on progress updates", async () => {
    updateProjectProgress.mockResolvedValue({
      ...makePlanFixture().projects![0],
      implementation_status: "in_progress",
      progress_pct: 40,
      progress_source: "JE site inspection",
    });

    renderPage();
    expect(await screen.findByText("FY2027-M01 → FY2027-M12")).toBeInTheDocument();
    expect(
      screen.getAllByText(/Duration missing for School Upgrade/).length
    ).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getAllByRole("button", { name: "Update progress" })[0]);
    fireEvent.change(screen.getByLabelText("Implementation status"), {
      target: { value: "in_progress" },
    });
    fireEvent.change(screen.getByLabelText("Progress percentage"), {
      target: { value: "40" },
    });

    // Missing verification source must fail closed on the client before mutating
    fireEvent.click(screen.getByRole("button", { name: "Save progress update" }));
    expect(
      await screen.findByText(/Verification source is required when recording implementation progress/i)
    ).toBeInTheDocument();
    expect(updateProjectProgress).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Progress verification source"), {
      target: { value: "JE site inspection" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save progress update" }));

    await waitFor(() =>
      expect(updateProjectProgress).toHaveBeenCalledWith("plan-1", "rec-1", {
        implementation_status: "in_progress",
        progress_pct: 40,
        progress_source: "JE site inspection",
        progress_notes: null,
      })
    );
  });

  it("previews multi-year schedule conflicts, saves roadmap scenarios, and compares them", async () => {
    const planA = makePlanFixture();
    const planB = makePlanFixture({
      id: "plan-2",
      name: "Khordha Phase B",
      status: "approved",
    });
    listBudgetPlans.mockResolvedValue([planA, planB]);
    previewRoadmapSchedule.mockResolvedValue({
      recommendation_run_id: "run-1",
      candidate_count: 2,
      schedule: {
        status: "scheduled",
        scheduled: [
          {
            recommendation_id: "rec-1",
            intervention_title: "Piped Water Supply",
            start_period: "FY2027-M01",
            end_period: "FY2027-M12",
            duration_months: 12,
            duration_source: "PHE SOR 2026",
            budgeted_cost_in_start_year_inr: 500000,
          },
        ],
        unscheduled: [],
        conflicts: [],
        annual_remaining_budget_inr: { 2027: 0 },
        yearly_allocations: [],
        total_scheduled_cost_inr: 500000,
        total_expected_beneficiaries: 450,
      },
    });
    createBudgetPlan.mockResolvedValue(planB);
    compareBudgetPlans.mockResolvedValue({
      plan_a_id: "plan-1",
      plan_b_id: "plan-2",
      plan_a_name: "Khordha 2-Year Roadmap",
      plan_b_name: "Khordha Phase B",
      budget_delta_inr: 0,
      cost_delta_inr: 250000,
      beneficiary_delta: 1,
      shared_recommendations: ["rec-1"],
      only_in_a: [],
      only_in_b: ["rec-2"],
      plan_a_scheduled_count: 1,
      plan_b_scheduled_count: 2,
      plan_a_schedule_years: [2027],
      plan_b_schedule_years: [2027, 2028],
      item_diffs: [
        {
          recommendation_id: "rec-2",
          intervention_title: "School Upgrade",
          village_id: "vil-2",
          facility_category_code: "education",
          membership: "only_in_b",
          plan_a_cost_inr: null,
          plan_b_cost_inr: 350000,
          plan_a_start_year: null,
          plan_b_start_year: 2028,
        },
      ],
    });

    renderPage();
    expect(await screen.findByText("Multi-year schedule builder")).toBeInTheDocument();
    expect(await screen.findByText(/Priority 92\.0/)).toBeInTheDocument();

    const rec1Checkbox = screen
      .getByText(/Priority 92\.0/)
      .closest("label")!
      .querySelector('input[type="checkbox"]') as HTMLInputElement;
    fireEvent.click(rec1Checkbox);

    fireEvent.change(await screen.findByLabelText("Duration months for rec-1"), {
      target: { value: "12" },
    });
    fireEvent.change(screen.getByLabelText("Duration source for rec-1"), {
      target: { value: "PHE SOR 2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview multi-year schedule" }));

    expect(
      await screen.findByRole("region", { name: "Multi-year schedule preview" })
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Roadmap scenario name"), {
      target: { value: "Roadmap Test Save" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save roadmap scenario" }));
    await waitFor(() => expect(createBudgetPlan).toHaveBeenCalledTimes(1));

    fireEvent.change(screen.getByLabelText("Roadmap scenario A"), {
      target: { value: "plan-1" },
    });
    fireEvent.change(screen.getByLabelText("Roadmap scenario B"), {
      target: { value: "plan-2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Compare roadmaps" }));

    expect(await screen.findByText(/A: 1 vs B: 2/)).toBeInTheDocument();
    expect(screen.getByText("2027 vs 2027, 2028")).toBeInTheDocument();
  });

  it("enforces read-only roadmap mode for public_demo / viewer users", async () => {
    mockUseAuth.mockReturnValue({
      user: {
        id: "demo-1",
        roles: [{ name: "public_demo" }],
      },
      hasPermission: (perm: string) => perm === "recommendation:read",
    });

    renderPage();
    expect(await screen.findByText(/Read-only roadmap access/i)).toBeInTheDocument();
    expect(await screen.findByText("FY2027-M01 → FY2027-M12")).toBeInTheDocument();
    expect(screen.queryByText("Multi-year schedule builder")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Update progress" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit draft roadmap" })).not.toBeInTheDocument();
  });
});
