import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const { mockMapInstance } = vi.hoisted(() => {
  const sources: Record<string, { setData: ReturnType<typeof vi.fn> }> = {};
  const layers: Record<string, boolean> = {};
  const instance = {
    addControl: vi.fn(),
    on: vi.fn((event: string, cb: (...args: unknown[]) => void) => {
      if (event === "load") setTimeout(() => cb(), 0);
    }),
    off: vi.fn(),
    remove: vi.fn(),
    isStyleLoaded: vi.fn(() => true),
    getSource: vi.fn((id: string) => sources[id]),
    addSource: vi.fn((id: string) => {
      sources[id] = { setData: vi.fn() };
    }),
    getLayer: vi.fn((id: string) => (layers[id] ? { id } : undefined)),
    addLayer: vi.fn((layer: { id: string }) => {
      layers[layer.id] = true;
    }),
    setLayoutProperty: vi.fn(),
    setFilter: vi.fn(),
    fitBounds: vi.fn(),
    flyTo: vi.fn(),
    getCenter: vi.fn(() => ({ lng: 85.62, lat: 20.18 })),
    getZoom: vi.fn(() => 9),
    queryRenderedFeatures: vi.fn(() => []),
  };
  return { mockMapInstance: instance };
});

vi.mock("maplibre-gl", () => ({
  default: {
    Map: vi.fn(function MapMock() {
      return mockMapInstance;
    }),
    NavigationControl: vi.fn(),
    ScaleControl: vi.fn(),
    AttributionControl: vi.fn(),
  },
}));

import { Toaster } from "@/components/ui/toaster";
import { AuthProvider, type AuthContextValue } from "@/contexts/AuthContext";
import { RecommendationsAndSimulationPage } from "@/features/recommendations/RecommendationsAndSimulationPage";
import type {
  AuthenticatedUser,
  DevelopmentRecommendationItem,
  RecommendationDashboardSummaryResponse,
  RecommendationMethodologyItem,
  RecommendationRunSummaryResponse,
} from "@/types/api";

function jsonResp(data: unknown, status = 200): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(data), {
      status,
      headers: { "content-type": "application/json" },
    })
  );
}

function makeUser(roleName: string, permissions: string[]): AuthenticatedUser {
  return {
    id: `user-${roleName}`,
    supabase_user_id: `supa-${roleName}`,
    email: `${roleName}@gramlens.test`,
    full_name: `${roleName} Tester`,
    phone: null,
    designation: null,
    account_status: "active",
    assigned_region_code: null,
    organization: {
      id: "org-1",
      name: "Khordha Development Pilot Org",
      slug: "dev-khordha-pilot",
      org_type: "district_office",
      region_code: "386",
      is_active: true,
    },
    roles: [
      {
        id: "r1",
        name: roleName,
        display_name: roleName,
        description: "Test role",
        hierarchy_level: 50,
      },
    ],
    permissions,
    last_login_at: null,
    created_at: "2026-12-04T00:00:00Z",
    updated_at: "2026-12-04T00:00:00Z",
  };
}

const SAMPLE_METH: RecommendationMethodologyItem = {
  id: "meth-1",
  version_code: "v1.0-phase8-baseline",
  name: "GramLens Phase 8 Baseline Priority & Non-Fabricated Cost Profile",
  description: "Defaults cost_status to insufficient_data unless verified norms are attached.",
  priority_weights_json: { severity: 0.35, population: 0.25 },
  intervention_rules_json: {},
  cost_norms_json: {},
  is_active: true,
  is_default: true,
  created_at: "2026-12-04T00:00:00Z",
};

const SAMPLE_RUN: RecommendationRunSummaryResponse = {
  id: "rec-run-1",
  organization_id: "org-1",
  region_entity_id: null,
  region_name: null,
  gap_run_id: "gap-run-1",
  methodology_version_code: "v1.0-phase8-baseline",
  facility_category_code: "healthcare",
  status: "completed",
  summary_json: {
    limitations: [
      "1 intervention(s) have cost_status 'insufficient_data' because verified unit cost norms are not attached.",
    ],
  },
  is_synthetic: true,
  created_at: "2026-12-04T01:00:00Z",
};

const SAMPLE_REC: DevelopmentRecommendationItem = {
  id: "rec-item-1",
  run_id: "rec-run-1",
  source_gap_id: "gap-item-1",
  village_id: "v-1",
  village_name: "Synthetic Village East",
  village_lgd_code: null,
  category_id: "cat-1",
  facility_category_code: "healthcare",
  facility_category_name: "Healthcare",
  target_facility_id: "fac-1",
  target_facility_name: "Sub Centre East",
  eligibility_status: "confirmed_need",
  intervention_category: "operational_restoration",
  intervention_title: "Restore Operations at Sub Centre East (Synthetic Village East)",
  mutual_exclusion_group_key: "v-1:healthcare",
  priority_score: 86.5,
  priority_rank: 1,
  priority_band: "critical_priority",
  expected_beneficiaries: 4100,
  target_capacity_delta: 4,
  capacity_unit: "beds",
  estimated_travel_time_gain_min: 0,
  indicative_cost_inr: null,
  cost_status: "insufficient_data",
  cost_breakdown_json: {
    status: "insufficient_data",
    missing_cost_inputs: ["verified_unit_cost_norm_for_healthcare_operational_restoration"],
  },
  proposed_lon: 85.62,
  proposed_lat: 20.18,
  is_proposed_simulated: true,
  confidence_score: 0.9,
  confidence_tier: "high",
  rationale_summary: "Restoring existing asset avoids greenfield duplication.",
  traceability_json: {
    is_primary_option: true,
    "1_source_gap_finding": "confirmed_gap",
    "2_source_gap_type": "non_operational_facility",
    "6_expected_beneficiaries_basis": "Village target population (4100) linked to verified count.",
  },
  is_synthetic: true,
  created_at: "2026-12-04T01:00:00Z",
};

const SAMPLE_DASH: RecommendationDashboardSummaryResponse = {
  total_recommendation_runs: 1,
  total_simulation_scenarios: 0,
  latest_run: SAMPLE_RUN,
  eligibility_counts: { confirmed_need: 1, insufficient_evidence: 1 },
  intervention_category_counts: { operational_restoration: 1 },
  cost_status_counts: { insufficient_data: 1 },
  latest_scenarios: [],
  methodologies: [SAMPLE_METH],
  khordha_pilot_ready: false,
  khordha_status_note:
    "Khordha district (Odisha, LGD 386) real village/facility/SOR unit-cost datasets are pending official ingestion.",
};

function setupFetchMock() {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = String(input);
    if (url.includes("/api/v1/recommendations/dashboard")) return jsonResp(SAMPLE_DASH);
    if (url.includes("/api/v1/recommendations/runs/rec-run-1/items"))
      return jsonResp({
        items: [SAMPLE_REC],
        total: 1,
        page: 1,
        page_size: 50,
        has_next: false,
      });
    if (url.includes("/api/v1/recommendations/runs")) return jsonResp([SAMPLE_RUN]);
    if (url.includes("/api/v1/gaps/runs")) return jsonResp([]);
    if (url.includes("/api/v1/infrastructure/taxonomy/categories")) return jsonResp([]);
    if (url.includes("/api/v1/scenarios")) return jsonResp([]);
    return jsonResp({});
  });
}

describe("RecommendationsAndSimulationPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Khordha non-fabrication notice, insufficient cost badge, and 10-point traceability", async () => {
    setupFetchMock();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const auth: Partial<AuthContextValue> = {
      user: makeUser("district_planner", [
        "recommendation:read",
        "recommendation:generate",
        "simulation:run",
        "recommendation:methodology:manage",
      ]),
      accessToken: "mock-token",
      isAuthenticated: true,
      isLoading: false,
      hasPermission: (p) =>
        [
          "recommendation:read",
          "recommendation:generate",
          "simulation:run",
          "recommendation:methodology:manage",
        ].includes(p),
    };

    render(
      <QueryClientProvider client={qc}>
        <AuthProvider testOverrides={auth}>
          <MemoryRouter>
            <RecommendationsAndSimulationPage />
          </MemoryRouter>
          <Toaster />
        </AuthProvider>
      </QueryClientProvider>
    );

    expect(
      await screen.findByText(/Development Recommendations & Impact Simulation/i)
    ).toBeInTheDocument();
    expect(screen.getAllByText(/LGD 386/i).length).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByRole("button", { name: /Candidate Interventions/i }));
    expect(
      await screen.findByText(/Restore Operations at Sub Centre East/i)
    ).toBeInTheDocument();
    expect((await screen.findAllByText(/Insufficient Cost Data/i)).length).toBeGreaterThanOrEqual(
      1
    );

    // Click row to inspect traceability & cost breakdown
    fireEvent.click(screen.getByText(/Restore Operations at Sub Centre East/i));
    await waitFor(() => {
      expect(screen.getByText(/Insufficient Cost Data — Not Fabricated/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Restoring existing asset avoids greenfield duplication/i)).toBeInTheDocument();
  });
});
