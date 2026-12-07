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
import { AccessibilityWorkspacePage } from "@/features/accessibility/AccessibilityWorkspacePage";
import type {
  AccessibilityDashboardSummaryResponse,
  AccessibilityMethodologyItem,
  AccessibilityRunResponse,
  AuthenticatedUser,
  GeoEntitySummary,
  RoadNetworkDatasetItem,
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
        display_name: roleName,
        description: "Test",
        hierarchy_level: roleName === "viewer" ? 10 : 60,
      },
    ],
    permissions,
    last_login_at: null,
    created_at: "2026-12-04T00:00:00Z",
    updated_at: "2026-12-04T00:00:00Z",
  };
}

function renderAccessibility(user: AuthenticatedUser) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const overrides: Partial<AuthContextValue> = {
    user,
    accessToken: "mock-token",
    isAuthenticated: true,
    isLoading: false,
    hasPermission: (p: string) => user.permissions.includes(p),
    hasAnyRole: (roles: string[]) => user.roles.some((r) => roles.includes(r.name)),
  };

  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider testOverrides={overrides}>
        <MemoryRouter>
          <AccessibilityWorkspacePage />
        </MemoryRouter>
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>
  );
}

const MOCK_DASH: AccessibilityDashboardSummaryResponse = {
  routing_engine_selected: "pgRouting-Aligned PostGIS Graph Engine (Option A)",
  routing_engine_rationale: "Selected Option A over Valhalla for zero extra cost & multi-tenant SQL.",
  total_road_datasets: 1,
  total_road_segments: 4,
  validated_network_datasets: 1,
  total_analysis_runs: 1,
  villages_evaluated: 2,
  villages_reachable_within_threshold: 1,
  villages_disconnected: 1,
  villages_insufficient_or_outdated: 0,
  facilities_analyzed: 1,
  service_areas_generated: 1,
  documented_population_total: 1200,
  documented_population_covered: 1200,
  latest_run_id: "run-1",
  methodology_version_code: "v1.0-phase6",
  notes: ["Straight-line geodesic distances are reported separately from road-network distances."],
};

const MOCK_DATASET: RoadNetworkDatasetItem = {
  id: "ds-1",
  organization_id: "org-1",
  region_entity_id: null,
  dataset_code: "syn_roads",
  name: "Synthetic QA Roads",
  version_number: 1,
  version_label: "v1",
  source_name: "QA Fixture",
  source_type: "synthetic_test_fixture",
  publication_date: null,
  license_info: "ODbL",
  source_crs: "EPSG:4326",
  snap_tolerance_meters: 25,
  epistemic_classification: "field_surveyed",
  topology_status: "issues_detected",
  is_active: true,
  is_synthetic: true,
  created_at: "2026-12-04T00:00:00Z",
  latest_topology_report: {
    id: "rep-1",
    dataset_id: "ds-1",
    total_segments: 5,
    valid_segments: 4,
    rejected_segments: 1,
    duplicate_segments: 0,
    snapped_endpoints: 1,
    junction_count: 6,
    connected_components_count: 2,
    largest_component_segments: 3,
    isolated_segments_count: 1,
    connectivity_ratio_pct: 75,
    rejections: [],
    notes: [],
    generated_at: "2026-12-04T00:00:00Z",
  },
};

const MOCK_RUN: AccessibilityRunResponse = {
  id: "run-1",
  organization_id: "org-1",
  region_entity_id: null,
  dataset_id: "ds-1",
  methodology_version_code: "v1.0-phase6",
  travel_mode: "motorized",
  season_mode: "dry",
  facility_category_code: "healthcare",
  threshold_minutes: 30,
  status: "completed",
  summary: { villages_evaluated: 2, documented_population_covered: 1200 },
  is_synthetic: true,
  created_at: "2026-12-04T00:00:00Z",
  village_results: [
    {
      id: "vr-1",
      run_id: "run-1",
      village_id: "v-1",
      village_name: "Synthetic Village East",
      village_lgd_code: "09010101",
      facility_category_code: "healthcare",
      nearest_facility_id: "fac-1",
      nearest_facility_name: "P6 Health Sub Centre",
      state: "calculated",
      straight_line_distance_m: 1100,
      network_distance_m: 1450,
      estimated_travel_time_min: 4.8,
      assumed_speed_kmh: 18.1,
      origin_snap_distance_m: 5,
      dest_snap_distance_m: 8,
      route_available: true,
      route_geojson: null,
      e2sfca_score: 33.3,
      e2sfca_state: "calculated",
      population_total: 1200,
      population_reference_year: 2025,
      facility_capacity_summary: { metrics: { beds: 4 } },
      confidence_score: 0.72,
      confidence_tier: "medium",
      limitations: ["Travel times are modeled speeds."],
      explainability: { "1_origin_location": { village_name: "Synthetic Village East" } },
      calculated_at: "2026-12-04T00:00:00Z",
    },
  ],
  service_areas: [
    {
      id: "sa-1",
      run_id: "run-1",
      facility_id: "fac-1",
      facility_name: "P6 Health Sub Centre",
      facility_category_code: "healthcare",
      travel_mode: "motorized",
      season_mode: "dry",
      threshold_minutes: 30,
      state: "calculated",
      covered_villages_count: 1,
      uncovered_villages_count: 0,
      disconnected_villages_count: 1,
      covered_population: 1200,
      area_sq_km: 4.5,
      covered_village_ids: ["v-1"],
      service_area_geojson: null,
      limitations: [],
      explainability: {},
      generated_at: "2026-12-04T00:00:00Z",
    },
  ],
};

const MOCK_VILLAGE: GeoEntitySummary = {
  id: "v-1",
  organization_id: "org-1",
  admin_level: "village",
  local_level_label: "Revenue Village",
  official_name: "Synthetic Village East",
  normalized_name: "synthetic village east",
  lgd_code: "09010101",
  lgd_status: "available",
  census_code: null,
  external_source_code: null,
  parent_id: null,
  parent_name: null,
  state_id: null,
  district_id: null,
  hierarchy_depth: 4,
  hierarchy_path: "Synthetic Village East",
  aliases: [],
  centroid: [78.035, 20.035],
  bbox: null,
  area_sq_km: 4.0,
  area_source: "synthetic",
  geometry_status: "valid",
  epistemic_tier: "synthetic_fixture",
  verification_status: "verified",
  confidence_score: 0.9,
  effective_date: null,
  is_synthetic: true,
  data_source_code: "synthetic_test_fixture",
  data_source_name: "QA Fixture",
};

const MOCK_METH: AccessibilityMethodologyItem = {
  id: "m-1",
  version_code: "v1.0-phase6",
  name: "Phase 6 GIS Accessibility Baseline",
  description: "Baseline methodology",
  travel_modes: { speed_basis: "model_assumption" },
  category_thresholds: { healthcare: { threshold_minutes: 30 } },
  e2sfca_config: {},
  is_active: true,
  is_default: true,
  created_at: "2026-12-04T00:00:00Z",
};

describe("Phase 6 AccessibilityWorkspacePage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("displays overview, village distances, service areas, methodology & hides restricted controls from viewer", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/accessibility/dashboard")) return jsonResp(MOCK_DASH);
      if (url.includes("/accessibility/networks/datasets")) return jsonResp([MOCK_DATASET]);
      if (url.includes("/accessibility/methodology/versions")) return jsonResp([MOCK_METH]);
      if (url.includes("/accessibility/runs/run-1")) return jsonResp(MOCK_RUN);
      if (url.includes("/accessibility/villages/v-1/history")) return jsonResp(MOCK_RUN.village_results);
      if (url.includes("/accessibility/networks/features")) {
        return jsonResp({ type: "FeatureCollection", features: [], metadata: {} });
      }
      if (url.includes("/geo/entities")) {
        return jsonResp({ items: [MOCK_VILLAGE], total: 1, page: 1, page_size: 100, has_next: false });
      }
      if (url.includes("/geo/features") || url.includes("/infrastructure/features")) {
        return jsonResp({ type: "FeatureCollection", features: [], metadata: {} });
      }
      if (url.includes("/infrastructure/facilities")) {
        return jsonResp({ items: [], total: 0, page: 1, page_size: 100, has_next: false });
      }
      return jsonResp({}, 404);
    });

    const viewer = makeUser("viewer", ["accessibility:read"]);
    renderAccessibility(viewer);

    await waitFor(() => {
      expect(screen.getByText(/Selected Routing Architecture:/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Run Accessibility Analysis/i })).not.toBeInTheDocument();

    // Village Accessibility tab
    fireEvent.click(screen.getByRole("tab", { name: "Village Accessibility" }));
    await waitFor(() => {
      expect(screen.getByText("1100 m")).toBeInTheDocument();
    });
    expect(screen.getByText("1450 m")).toBeInTheDocument();
    expect(screen.getByText("4.8 min")).toBeInTheDocument();

    // Facility Service Areas tab
    fireEvent.click(screen.getByRole("tab", { name: "Facility Service Areas" }));
    await waitFor(() => {
      expect(screen.getByText("P6 Health Sub Centre")).toBeInTheDocument();
    });

    // Methodology & Networks tab
    fireEvent.click(screen.getByRole("tab", { name: "Methodology & Networks" }));
    await waitFor(() => {
      expect(screen.getByText(/Valid: 4 \/ 5/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Upload & Validate Road Network/i })).not.toBeInTheDocument();
  });
});
