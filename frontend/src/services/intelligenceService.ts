import { apiRequest } from "@/services/apiClient";

export interface PortfolioPlanningResponse {
  status: string;
  selected: Array<Record<string, unknown>>;
  excluded: Array<Record<string, unknown>>;
  missing_cost_inputs: Array<Record<string, unknown>>;
  budget_inr: number | null;
  total_cost_inr: number | null;
  remaining_budget_inr?: number;
  deduplicated_beneficiary_count: number | null;
  beneficiary_estimate_status?: string;
  sector_allocations_inr?: Record<string, number>;
  village_budget_cap_inr?: number;
  method: string;
  limitations: string[];
}

export interface RoadmapProjectResponse {
  id: string;
  plan_id: string;
  recommendation_id: string;
  village_id: string;
  intervention_title: string;
  facility_category_code: string;
  priority_score: number | null;
  expected_beneficiaries: number | null;
  cost_inr: number | null;
  cost_status: string;
  cost_source: string | null;
  duration_months: number | null;
  duration_source: string | null;
  depends_on_recommendation_ids: string[];
  scheduled_start_year: number | null;
  scheduled_start_month: number | null;
  scheduled_end_year: number | null;
  scheduled_end_month: number | null;
  start_period: string | null;
  end_period: string | null;
  schedule_status: "scheduled" | "unscheduled" | "conflict";
  schedule_reason: string | null;
  implementation_status:
    | "not_started"
    | "in_progress"
    | "delayed"
    | "completed"
    | "unable_to_verify";
  progress_pct: number | null;
  progress_source: string | null;
  progress_notes: string | null;
  status_updated_at: string | null;
}

export interface YearlyAllocationItem {
  year: number;
  budget_inr: number;
  allocated_inr: number;
  remaining_inr: number;
  project_count: number;
  beneficiary_villages_count: number;
  expected_beneficiaries_sum: number;
}

export interface ScheduleConflictItem {
  conflict_type: string;
  recommendation_id: string | null;
  related_recommendation_ids: string[];
  message: string;
}

export interface RoadmapSummaryResponse {
  total_projects: number;
  scheduled_count: number;
  unscheduled_count: number;
  conflict_count: number;
  total_scheduled_cost_inr: number;
  scheduled_beneficiary_villages: number;
  verified_progress_count: number;
  average_verified_progress_pct: number | null;
  implementation_status_counts: Record<string, number>;
  yearly_allocations: YearlyAllocationItem[];
}

export interface SchedulePreviewResponse {
  optimization_status: string;
  selected: Array<Record<string, unknown>>;
  missing_cost_inputs: Array<Record<string, unknown>>;
  total_cost_inr: number | null;
  deduplicated_beneficiary_count: number | null;
  schedule: {
    status: string;
    scheduled: Array<Record<string, unknown>>;
    unscheduled: Array<{ recommendation_id: string; reason: string }>;
    conflicts: ScheduleConflictItem[];
    yearly_allocations: YearlyAllocationItem[];
    annual_remaining_budget_inr: Record<string, number>;
    total_scheduled_cost_inr: number;
    total_expected_beneficiaries: number;
    limitations: string[];
  };
}

export interface DevelopmentBudgetPlanResponse {
  id: string;
  name: string;
  status: string;
  organization_id: string | null;
  region_entity_id: string | null;
  recommendation_run_id: string;
  budget_inr: number | null;
  constraints: Record<string, unknown>;
  schedule: Record<string, unknown>;
  result: PortfolioPlanningResponse;
  projects?: RoadmapProjectResponse[];
  roadmap_summary?: RoadmapSummaryResponse;
  is_synthetic: boolean;
  created_at: string | null;
  updated_at: string | null;
  created_by: string | null;
  reviewed_by: string | null;
  review_note: string | null;
  reviewed_at: string | null;
}

export interface BudgetPlanCreatePayload {
  recommendation_run_id: string;
  name: string;
  budget_inr: number;
  selected_recommendation_ids?: string[];
  constraints?: {
    sector_min_inr?: Record<string, number>;
    sector_max_inr?: Record<string, number>;
    max_village_budget_share_pct?: number;
  };
  annual_budgets?: Array<{ year: number; budget_inr: number }>;
  duration_inputs?: Record<string, { months: number; source: string }>;
  dependencies?: Array<{
    recommendation_id: string;
    depends_on_recommendation_id: string;
  }>;
}

export interface BudgetPlanComparisonItemDiff {
  recommendation_id: string;
  intervention_title: string | null;
  facility_category_code: string | null;
  cost_inr: number | null;
  plan_a_start_year?: number | null;
  plan_b_start_year?: number | null;
  membership: "shared" | "only_in_a" | "only_in_b";
}

export interface BudgetPlanComparisonResponse {
  plan_a: DevelopmentBudgetPlanResponse;
  plan_b: DevelopmentBudgetPlanResponse;
  only_in_a: string[];
  only_in_b: string[];
  shared_recommendations: string[];
  budget_delta_inr: number | null;
  plan_a_total_cost_inr?: number | null;
  plan_b_total_cost_inr?: number | null;
  cost_delta_inr?: number | null;
  plan_a_beneficiaries?: number | null;
  plan_b_beneficiaries?: number | null;
  beneficiary_delta?: number | null;
  plan_a_scheduled_count?: number;
  plan_b_scheduled_count?: number;
  plan_a_schedule_years?: number[];
  plan_b_schedule_years?: number[];
  item_diffs?: BudgetPlanComparisonItemDiff[];
}

export interface MLSuitabilityResponse {
  status: string;
  model_status: string;
  population_observations: number;
  gap_labels: number;
  recommendation_records: number;
  conclusion: string;
  missing_requirements: string[];
  current_authority: string;
}

export interface AnalystResponse {
  status: string;
  answer: string;
  question: string;
  facts: Array<Record<string, unknown>>;
  assumptions: unknown[];
  sources: Array<Record<string, unknown>>;
  limitations: string[];
  is_llm_generated: boolean;
}

export const intelligenceService = {
  optimizePortfolio(payload: {
    recommendation_run_id: string;
    budget_inr?: number | null;
    constraints?: BudgetPlanCreatePayload["constraints"];
  }): Promise<PortfolioPlanningResponse> {
    return apiRequest<PortfolioPlanningResponse>("/intelligence/planning/optimize", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  previewRoadmapSchedule(payload: {
    recommendation_run_id: string;
    recommendation_ids?: string[];
    budget_inr?: number | null;
    constraints?: BudgetPlanCreatePayload["constraints"];
    annual_budgets: Array<{ year: number; budget_inr: number }>;
    duration_inputs: Record<string, { months: number; source: string }>;
    dependencies: Array<{ recommendation_id: string; depends_on_recommendation_id: string }>;
  }): Promise<SchedulePreviewResponse> {
    return apiRequest<SchedulePreviewResponse>("/intelligence/planning/schedule/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  createBudgetPlan(payload: BudgetPlanCreatePayload): Promise<DevelopmentBudgetPlanResponse> {
    return apiRequest<DevelopmentBudgetPlanResponse>("/intelligence/planning/plans", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateBudgetPlan(
    planId: string,
    payload: Partial<Omit<BudgetPlanCreatePayload, "recommendation_run_id">>
  ): Promise<DevelopmentBudgetPlanResponse> {
    return apiRequest<DevelopmentBudgetPlanResponse>(
      `/intelligence/planning/plans/${encodeURIComponent(planId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    );
  },

  updateProjectProgress(
    planId: string,
    recommendationId: string,
    payload: {
      implementation_status: RoadmapProjectResponse["implementation_status"];
      progress_pct: number | null;
      progress_source?: string | null;
      progress_notes?: string | null;
    }
  ): Promise<DevelopmentBudgetPlanResponse> {
    return apiRequest<DevelopmentBudgetPlanResponse>(
      `/intelligence/planning/plans/${encodeURIComponent(planId)}/projects/${encodeURIComponent(recommendationId)}/progress`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    );
  },

  listBudgetPlans(): Promise<DevelopmentBudgetPlanResponse[]> {
    return apiRequest<DevelopmentBudgetPlanResponse[]>("/intelligence/planning/plans?limit=50");
  },

  getBudgetPlan(planId: string): Promise<DevelopmentBudgetPlanResponse> {
    return apiRequest<DevelopmentBudgetPlanResponse>(
      `/intelligence/planning/plans/${encodeURIComponent(planId)}`
    );
  },

  compareBudgetPlans(planAId: string, planBId: string): Promise<BudgetPlanComparisonResponse> {
    return apiRequest<BudgetPlanComparisonResponse>("/intelligence/planning/plans/compare", {
      method: "POST",
      body: JSON.stringify({ plan_a_id: planAId, plan_b_id: planBId }),
    });
  },

  submitBudgetPlan(planId: string): Promise<DevelopmentBudgetPlanResponse> {
    return apiRequest<DevelopmentBudgetPlanResponse>(
      `/intelligence/planning/plans/${encodeURIComponent(planId)}/submit`,
      { method: "POST" }
    );
  },

  reviewBudgetPlan(
    planId: string,
    decision: "approved" | "rejected",
    note?: string
  ): Promise<DevelopmentBudgetPlanResponse> {
    return apiRequest<DevelopmentBudgetPlanResponse>(
      `/intelligence/planning/plans/${encodeURIComponent(planId)}/review`,
      {
        method: "POST",
        body: JSON.stringify({ decision, note }),
      }
    );
  },

  getMLSuitability(): Promise<MLSuitabilityResponse> {
    return apiRequest<MLSuitabilityResponse>("/intelligence/ml-suitability");
  },

  askVillage(payload: {
    village_id: string;
    question: string;
  }): Promise<AnalystResponse> {
    return apiRequest<AnalystResponse>("/intelligence/analyst/village", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
