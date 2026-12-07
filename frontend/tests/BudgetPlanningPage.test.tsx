import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BudgetPlanningPage } from "@/features/planning/BudgetPlanningPage";

const {
  listRuns,
  optimizePortfolio,
  createBudgetPlan,
  updateBudgetPlan,
  listBudgetPlans,
  getBudgetPlan,
  compareBudgetPlans,
  submitBudgetPlan,
  reviewBudgetPlan,
} = vi.hoisted(() => ({
  listRuns: vi.fn(),
  optimizePortfolio: vi.fn(),
  createBudgetPlan: vi.fn(),
  updateBudgetPlan: vi.fn(),
  listBudgetPlans: vi.fn(),
  getBudgetPlan: vi.fn(),
  compareBudgetPlans: vi.fn(),
  submitBudgetPlan: vi.fn(),
  reviewBudgetPlan: vi.fn(),
}));

vi.mock("@/contexts/auth-context", () => ({
  useAuth: () => ({ hasPermission: () => true, user: { id: "user-1" } }),
}));

vi.mock("@/services/recommendationService", () => ({
  recommendationService: { listRuns },
}));

vi.mock("@/services/intelligenceService", () => ({
  intelligenceService: {
    optimizePortfolio,
    createBudgetPlan,
    updateBudgetPlan,
    listBudgetPlans,
    getBudgetPlan,
    compareBudgetPlans,
    submitBudgetPlan,
    reviewBudgetPlan,
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <BudgetPlanningPage />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("BudgetPlanningPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listRuns.mockResolvedValue([
      {
        id: "run-1",
        region_name: "Khordha",
        methodology_version_code: "v1.0",
        is_synthetic: false,
      },
    ]);
    optimizePortfolio.mockResolvedValue({
      status: "partially_calculated",
      selected: [
        {
          recommendation_id: "rec-1",
          intervention_title: "Upgrade water facility",
          village_id: "village-1",
          cost_inr: 100,
          cost_status: "user_configured",
          cost_source: "District SOR 2025",
        },
      ],
      excluded: [],
      missing_cost_inputs: [
        {
          recommendation_id: "rec-2",
          intervention_title: "Health facility upgrade",
          cost_status: "insufficient_data",
          reason: "Cost evidence is incomplete.",
        },
      ],
      budget_inr: 200,
      total_cost_inr: 100,
      remaining_budget_inr: 100,
      deduplicated_beneficiary_count: 1,
      method: "Exact optimizer",
      limitations: ["Configured cost is not a sanctioned DPR."],
    });
    listBudgetPlans.mockResolvedValue([]);
    getBudgetPlan.mockResolvedValue({
      id: "plan-1",
      name: "Khordha water plan",
      status: "draft",
      constraints: {},
      schedule: { inputs: {} },
      result: { status: "calculated" },
      created_by: "user-1",
      reviewed_by: null,
      reviewed_at: null,
      review_note: null,
      budget_inr: 200,
    });
    compareBudgetPlans.mockResolvedValue({
      plan_a: { id: "plan-a", name: "Plan A" },
      plan_b: { id: "plan-b", name: "Plan B" },
      only_in_a: ["rec-a"],
      only_in_b: ["rec-b"],
      shared_recommendations: ["rec-shared"],
      budget_delta_inr: 100,
    });
    reviewBudgetPlan.mockResolvedValue({
      id: "plan-1",
      name: "Khordha water plan",
      status: "rejected",
      created_by: "user-2",
    });
    createBudgetPlan.mockResolvedValue({
      id: "plan-1",
      name: "Khordha water plan",
      status: "draft",
      created_by: "user-1",
      budget_inr: 200,
      created_at: null,
    });
    updateBudgetPlan.mockResolvedValue({
      id: "plan-1",
      name: "Khordha water plan revised",
      status: "draft",
      created_by: "user-1",
      budget_inr: 250,
      created_at: null,
    });
    submitBudgetPlan.mockResolvedValue({
      id: "plan-1",
      name: "Khordha water plan",
      status: "pending_review",
      created_by: "user-1",
      budget_inr: 200,
      created_at: null,
    });
  });

  it("submits a budget and shows selected costs and unknown-cost exclusions", async () => {
    renderPage();

    const budget = await screen.findByRole("spinbutton", { name: "Budget ceiling in INR" });
    fireEvent.change(budget, { target: { value: "200" } });
    const submit = screen.getByRole("button", { name: "Optimize portfolio" });
    await waitFor(() => expect(submit).toBeEnabled());
    fireEvent.click(submit);

    await waitFor(() =>
      expect(optimizePortfolio).toHaveBeenCalledWith({
        recommendation_run_id: "run-1",
        budget_inr: 200,
        constraints: { sector_min_inr: {}, sector_max_inr: {} },
      })
    );
    expect(await screen.findAllByText("Upgrade water facility")).toHaveLength(2);
    expect(screen.getByText("District SOR 2025")).toBeInTheDocument();
    expect(screen.getByText("Costs left unknown (1)")).toBeInTheDocument();
    expect(screen.getByText("Health facility upgrade")).toBeInTheDocument();
  });

  it("surfaces run-list failures instead of showing an empty success state", async () => {
    listRuns.mockRejectedValue(new Error("Service unavailable"));
    renderPage();

    expect(await screen.findByText("Service unavailable")).toBeInTheDocument();
  });

  it("persists an optimized budget as a draft plan", async () => {
    renderPage();
    fireEvent.change(await screen.findByRole("spinbutton", { name: "Budget ceiling in INR" }), {
      target: { value: "200" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Optimize portfolio" }));
    await screen.findAllByText("Upgrade water facility");

    fireEvent.change(screen.getByRole("textbox", { name: "Plan name" }), {
      target: { value: "Khordha water plan" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save draft snapshot" }));

    await waitFor(() =>
      expect(createBudgetPlan).toHaveBeenCalledWith({
        recommendation_run_id: "run-1",
        name: "Khordha water plan",
        budget_inr: 200,
        constraints: { sector_min_inr: {}, sector_max_inr: {} },
        annual_budgets: [],
        duration_inputs: {},
        dependencies: [],
      })
    );
    expect(listBudgetPlans).toHaveBeenCalled();
  });

  it("saves advanced constraints and source-backed schedule inputs", async () => {
    renderPage();
    fireEvent.change(await screen.findByRole("spinbutton", { name: "Budget ceiling in INR" }), {
      target: { value: "200" },
    });
    fireEvent.click(screen.getByText("Sector and village allocation constraints"));
    fireEvent.change(screen.getByRole("textbox", { name: "Sector minimums" }), {
      target: { value: "healthcare=100" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Optimize portfolio" }));
    await screen.findAllByText("Upgrade water facility");
    expect(optimizePortfolio).toHaveBeenCalledWith({
      recommendation_run_id: "run-1",
      budget_inr: 200,
      constraints: {
        sector_min_inr: { healthcare: 100 },
        sector_max_inr: {},
      },
    });

    fireEvent.change(screen.getByRole("textbox", { name: "Plan name" }), {
      target: { value: "Constrained Khordha plan" },
    });
    fireEvent.click(screen.getByText("Source-backed multi-year schedule"));
    fireEvent.change(screen.getByRole("textbox", { name: "Annual budget envelopes" }), {
      target: { value: "2027=200" },
    });
    fireEvent.change(screen.getByRole("spinbutton", { name: "Duration months for rec-1" }), {
      target: { value: "6" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Duration source for rec-1" }), {
      target: { value: "Approved work schedule" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save draft snapshot" }));

    await waitFor(() =>
      expect(createBudgetPlan).toHaveBeenCalledWith({
        recommendation_run_id: "run-1",
        name: "Constrained Khordha plan",
        budget_inr: 200,
        constraints: {
          sector_min_inr: { healthcare: 100 },
          sector_max_inr: {},
        },
        annual_budgets: [{ year: 2027, budget_inr: 200 }],
        duration_inputs: { "rec-1": { months: 6, source: "Approved work schedule" } },
        dependencies: [],
      })
    );
  });

  it("invalidates the preview when constraints change after optimization", async () => {
    renderPage();
    fireEvent.change(await screen.findByRole("spinbutton", { name: "Budget ceiling in INR" }), {
      target: { value: "200" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Optimize portfolio" }));
    await screen.findAllByText("Upgrade water facility");

    fireEvent.click(screen.getByText("Sector and village allocation constraints"));
    fireEvent.change(screen.getByRole("textbox", { name: "Sector minimums" }), {
      target: { value: "healthcare=100" },
    });

    expect(screen.queryByRole("region", { name: "Optimization results" })).not.toBeInTheDocument();
  });

  it("compares saved snapshots from the selected plan list", async () => {
    listBudgetPlans.mockResolvedValue([
      {
        id: "plan-a",
        name: "Plan A",
        status: "draft",
        organization_id: "org-1",
        region_entity_id: "region-1",
        budget_inr: 100,
        created_at: null,
      },
      {
        id: "plan-b",
        name: "Plan B",
        status: "approved",
        organization_id: "org-1",
        region_entity_id: "region-1",
        budget_inr: 200,
        created_at: null,
      },
    ]);
    renderPage();

    fireEvent.change(await screen.findByRole("combobox", { name: "Compare plan A" }), {
      target: { value: "plan-a" },
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Compare plan B" }), {
      target: { value: "plan-b" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Compare snapshots" }));

    await waitFor(() => expect(compareBudgetPlans).toHaveBeenCalledWith("plan-a", "plan-b"));
    expect(await screen.findByText("Shared recommendations: 1")).toBeInTheDocument();
    expect(screen.getByText("Only in A: 1")).toBeInTheDocument();
  });

  it("loads saved plan details and allows authorized rejection with a note", async () => {
    listBudgetPlans.mockResolvedValue([
      {
        id: "plan-1",
        name: "Khordha water plan",
        status: "pending_review",
        organization_id: "org-1",
        region_entity_id: "region-1",
        created_by: "user-2",
        budget_inr: 200,
        created_at: null,
      },
    ]);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "View details for Khordha water plan" })
    );
    expect(await screen.findByText("Plan snapshot details")).toBeInTheDocument();
    expect(getBudgetPlan).toHaveBeenCalledWith("plan-1");

    fireEvent.change(screen.getByRole("textbox", { name: "Review note for Khordha water plan" }), {
      target: { value: "Please correct the evidence references." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    await waitFor(() =>
      expect(reviewBudgetPlan).toHaveBeenCalledWith(
        "plan-1",
        "rejected",
        "Please correct the evidence references."
      )
    );
  });

  it("lets a plan creator submit their draft for review", async () => {
    listBudgetPlans.mockResolvedValue([
      {
        id: "plan-1",
        name: "Khordha water plan",
        status: "draft",
        created_by: "user-1",
        budget_inr: 200,
        created_at: null,
      },
    ]);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Submit for review" }));

    await waitFor(() => expect(submitBudgetPlan).toHaveBeenCalledWith("plan-1"));
    expect(listBudgetPlans).toHaveBeenCalled();
  });

  it("lets a plan creator load and update an existing draft plan", async () => {
    listBudgetPlans.mockResolvedValue([
      {
        id: "plan-1",
        name: "Khordha water plan",
        recommendation_run_id: "run-1",
        status: "draft",
        created_by: "user-1",
        budget_inr: 200,
        constraints: {},
        schedule: { inputs: { annual_budgets: [], duration_inputs: {}, dependencies: [] } },
        result: { status: "calculated", selected: [], total_cost_inr: 100 },
        created_at: null,
      },
    ]);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Edit draft Khordha water plan" }));
    expect(await screen.findByText("Update draft plan snapshot")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("textbox", { name: "Plan name" }), {
      target: { value: "Khordha water plan revised" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update draft snapshot" }));

    await waitFor(() =>
      expect(updateBudgetPlan).toHaveBeenCalledWith("plan-1", {
        name: "Khordha water plan revised",
        budget_inr: 200,
        constraints: { sector_min_inr: {}, sector_max_inr: {} },
        annual_budgets: [],
        duration_inputs: {},
        dependencies: [],
      })
    );
  });
});
