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
      if (event === "load") {
        setTimeout(() => cb(), 0);
      }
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
    getCenter: vi.fn(() => ({ lng: 78.96, lat: 21.59 })),
    getZoom: vi.fn(() => 4.1),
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
import { DevelopersPage } from "@/features/about/DevelopersPage";
import { GapIntelligenceWorkspacePage } from "@/features/gaps/GapIntelligenceWorkspacePage";
import type {
  AuthenticatedUser,
  GapDashboardSummaryResponse,
  GapMethodologyItem,
  GapRunSummaryResponse,
  RegionalGapSummaryItem,
  VillageGapItem,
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
      name: "Khordha Dev Org",
      slug: "khordha-dev-org",
      org_type: "district_office",
      region_code: "386",
      is_active: true,
    },
    roles: [
      {
        id: `role-${roleName}`,
        name: roleName,
        display_name: roleName === "viewer" ? "Viewer" : "District Planner",
        description: "Test role",
        hierarchy_level: roleName === "viewer" ? 10 : 60,
      },
    ],
    permissions,
    last_login_at: null,
    created_at: "2026-12-04T00:00:00Z",
    updated_at: "2026-12-04T00:00:00Z",
  };
}

describe("Phase 7 GapIntelligenceWorkspacePage & DevelopersPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  const sampleDash: GapDashboardSummaryResponse = {
    total_runs: 1,
    active_methodology_version: "v1.0-phase7-plain",
    active_terrain_profile: "plain",
    latest_run: {
      id: "run-1",
      organization_id: "org-1",
      region_entity_id: null,
      methodology_version_code: "v1.0-phase7-plain",
      terrain_profile: "plain",
      accessibility_run_id: null,
      facility_category_code: null,
      status: "completed",
      summary: {},
      is_synthetic: true,
      created_at: "2026-12-04T10:00:00Z",
    },
    epistemic_counts: {
      confirmed_gap: 1,
      suspected_gap: 1,
      insufficient_data: 2,
      not_assessed: 0,
      no_identified_gap: 1,
    },
    gap_type_counts: { poor_condition: 1, insufficient_capacity: 1 },
    severity_band_counts: { high: 1, moderate: 1, undetermined: 2 },
    khordha_status: {
      district: "Khordha",
      lgd_code: "386",
      non_synthetic_khordha_geo_entities: 0,
      non_synthetic_gap_evaluations: 0,
    },
  };

  const sampleMeth: GapMethodologyItem[] = [
    {
      id: "meth-1",
      version_code: "v1.0-phase7-plain",
      name: "Plain Norm Profile",
      description: "IPHS/RTE/JJM rules",
      terrain_profile: "plain",
      category_norms_json: {},
      severity_weights_json: {},
      is_active: true,
      is_default: true,
      created_at: "2026-12-04T00:00:00Z",
    },
  ];

  const sampleRuns: GapRunSummaryResponse[] = [sampleDash.latest_run!];

  const sampleRegional: RegionalGapSummaryItem[] = [
    {
      id: "reg-sum-1",
      run_id: "run-1",
      region_entity_id: "blk-1",
      region_name: "Synthetic Block",
      region_lgd_code: "99002",
      admin_level: "block",
      total_villages_count: 2,
      confirmed_gap_evaluations: 1,
      suspected_gap_evaluations: 1,
      insufficient_data_evaluations: 2,
      not_assessed_evaluations: 0,
      no_gap_evaluations: 1,
      affected_villages_count: 2,
      villages_with_incomplete_data_count: 2,
      avg_severity_score: 64.5,
      max_severity_score: 72.0,
      affected_population_confirmed_or_suspected: 1200,
      villages_missing_population_count: 1,
      data_completeness_pct: 60.0,
      category_breakdown: {},
      limitations: ["1 village lacks population record"],
      is_synthetic: true,
      generated_at: "2026-12-04T10:00:00Z",
    },
  ];

  const sampleGaps: VillageGapItem[] = [
    {
      id: "vg-1",
      run_id: "run-1",
      village_id: "v-1",
      village_name: "Synthetic Village East",
      village_lgd_code: "990001",
      category_id: "cat-hc",
      facility_category_code: "healthcare",
      facility_category_name: "Healthcare",
      primary_facility_id: "fac-1",
      primary_facility_name: "East Health Centre",
      finding_status: "confirmed_gap",
      gap_type: "poor_condition",
      triggered_dimensions: ["poor_condition"],
      severity_score: 72.0,
      severity_band: "high",
      population_total: 1200,
      population_reference_year: 2025,
      demand_value: 1200,
      supply_value: 2,
      deficit_value: null,
      travel_time_minutes: 12.4,
      network_distance_m: 1500,
      e2sfca_score: 1.5,
      facility_condition_score: 38.0,
      confidence_score: 0.85,
      confidence_tier: "verified",
      classification_reason: "Approved inspection recorded poor condition.",
      missing_or_outdated_inputs: [],
      norm_used: {
        norm_authority_type: "official_standard",
        norm_source: "IPHS 2022",
      },
      explainability: { "9_classification_reason": "Approved inspection recorded poor condition." },
      is_synthetic: true,
      detected_at: "2026-12-04T10:00:00Z",
    },
  ];

  function setupFetchMock() {
    return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/gaps/dashboard")) return jsonResp(sampleDash);
      if (url.includes("/gaps/methodology/versions")) return jsonResp(sampleMeth);
      if (url.includes("/gaps/runs")) return jsonResp(sampleRuns);
      if (url.includes("/gaps/regions")) return jsonResp(sampleRegional);
      if (url.includes("/gaps/villages")) {
        return jsonResp({
          items: sampleGaps,
          total: 1,
          page: 1,
          page_size: 100,
          has_next: false,
        });
      }
      if (url.includes("/gaps/features")) {
        return jsonResp({ type: "FeatureCollection", features: [], metadata: {} });
      }
      if (url.includes("/geo/features")) {
        return jsonResp({ type: "FeatureCollection", features: [], metadata: {} });
      }
      if (url.includes("/geo/entities")) {
        return jsonResp({ items: [], total: 0, page: 1, page_size: 100, has_next: false });
      }
      if (url.includes("/infrastructure/taxonomy/categories")) {
        return jsonResp([]);
      }
      if (url.includes("/accessibility/dashboard")) {
        return jsonResp({ latest_run_id: null });
      }
      return jsonResp({});
    });
  }

  it("renders epistemic gap metrics, regional summary, evidence details & enforces viewer guard", async () => {
    setupFetchMock();

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const viewer = makeUser("viewer", ["gap:read"]);
    const auth: Partial<AuthContextValue> = {
      user: viewer,
      accessToken: "tok",
      isAuthenticated: true,
      isLoading: false,
      hasPermission: (p) => viewer.permissions.includes(p),
      hasAnyRole: () => false,
    };

    render(
      <QueryClientProvider client={qc}>
        <AuthProvider testOverrides={auth}>
          <MemoryRouter>
            <GapIntelligenceWorkspacePage />
            <Toaster />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Confirmed Gaps")).toBeInTheDocument();
    });
    expect(screen.getByText("Insufficient Data")).toBeInTheDocument();
    expect(screen.getByText("Synthetic Block")).toBeInTheDocument();
    // Viewer must not see Execute Gap Audit launcher
    expect(screen.queryByRole("button", { name: /Execute Gap Audit/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Village Gaps & Evidence/i }));
    await waitFor(() => {
      expect(screen.getAllByText(/Synthetic Village East/i).length).toBeGreaterThan(0);
    });
    fireEvent.click(screen.getAllByText(/Synthetic Village East/i)[0]);
    expect(screen.getByText(/IPHS 2022/i)).toBeInTheDocument();
  });

  it("renders DevelopersPage with exact team member names", () => {
    render(
      <MemoryRouter>
        <DevelopersPage />
      </MemoryRouter>
    );
    expect(screen.getByText("Development Team")).toBeInTheDocument();
    expect(screen.getByText("Ishan Kumar Yadav")).toBeInTheDocument();
    expect(screen.getByText("Ayushi Kesarwani")).toBeInTheDocument();
    expect(screen.getAllByText("Third-year B.Tech, Computer Science and Engineering")).toHaveLength(2);
    expect(screen.getByText("Backend Developer")).toBeInTheDocument();
    expect(screen.getByText("Frontend Developer")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Designs and develops GramLens's backend architecture, APIs, database integrations and geospatial intelligence services, focusing on reliable data processing and scalable application functionality."
      )
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Develops GramLens's user-facing experience, bringing its features to life through clean interfaces, intuitive navigation, responsive page designs and interactive data visualizations."
      )
    ).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Ishan Kumar Yadav" })).toHaveAttribute(
      "src",
      "/developers/ishan-kumar-yadav.jpg"
    );
    expect(screen.getByRole("img", { name: "Ayushi Kesarwani" })).toHaveAttribute(
      "src",
      "/developers/ayushi-kesarwani.jpg"
    );
    expect(screen.getByText("Project Information")).toBeInTheDocument();
  });
});
