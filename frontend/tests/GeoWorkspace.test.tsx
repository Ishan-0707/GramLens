import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const { mockMapInstance } = vi.hoisted(() => {
  const sources: Record<string, { setData: ReturnType<typeof vi.fn> }> = {};
  const layers: Record<string, boolean> = {};
  const handlers: Record<string, Array<(...args: unknown[]) => void>> = {};

  const instance = {
    addControl: vi.fn(),
    on: vi.fn((event: string, cb: (...args: unknown[]) => void) => {
      handlers[event] = handlers[event] || [];
      handlers[event].push(cb);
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

vi.mock("maplibre-gl", () => {
  return {
    default: {
      Map: vi.fn(function MapMock() {
        return mockMapInstance;
      }),
      NavigationControl: vi.fn(),
      ScaleControl: vi.fn(),
      AttributionControl: vi.fn(),
    },
  };
});

import { Toaster } from "@/components/ui/toaster";
import { AuthProvider, type AuthContextValue } from "@/contexts/AuthContext";
import { GeoWorkspacePage } from "@/features/geo/GeoWorkspacePage";
import type {
  AuthenticatedUser,
  DataSourceListItem,
  GeoEntityDetailResponse,
  GeoEntitySummary,
  GeoJsonFeatureCollection,
  GeoStatusResponse,
  PaginatedResponse,
} from "@/types/api";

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
    organization: null,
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
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  };
}

function renderGeoWorkspace(user: AuthenticatedUser) {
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
          <GeoWorkspacePage />
        </MemoryRouter>
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>
  );
}

const SOURCES_FIXTURE: DataSourceListItem[] = [
  {
    id: "ds-1",
    code: "synthetic_test_fixture",
    name: "GramLens Synthetic Test Fixtures",
    source_type: "synthetic_fixture",
    authority_name: "QA",
    source_url: null,
    license: "Internal",
    default_epistemic_tier: "synthetic_fixture",
    description: "Test fixtures",
    is_official: false,
    entity_count: 2,
  },
];

const VILLAGE_SUMMARY: GeoEntitySummary = {
  id: "ent-village-1",
  organization_id: null,
  admin_level: "village",
  local_level_label: null,
  official_name: "Synthetic Village East",
  normalized_name: "synthetic village east",
  lgd_code: "09010101",
  lgd_status: "available",
  census_code: "C-101",
  external_source_code: null,
  parent_id: "ent-block-1",
  parent_name: "Synthetic Block",
  state_id: "ent-state-1",
  district_id: "ent-dist-1",
  hierarchy_depth: 3,
  hierarchy_path: "ent-state-1/ent-dist-1/ent-block-1/ent-village-1",
  aliases: ["Purba Test"],
  centroid: [78.03, 20.03],
  bbox: [78.01, 20.01, 78.06, 20.06],
  area_sq_km: 28.5,
  area_source: "calculated_epsg7755",
  geometry_status: "valid",
  epistemic_tier: "synthetic_fixture",
  verification_status: "unverified",
  confidence_score: 0.4,
  effective_date: null,
  is_synthetic: true,
  data_source_code: "synthetic_test_fixture",
  data_source_name: "GramLens Synthetic Test Fixtures",
};

const HAMLET_NO_BOUNDARY: GeoEntitySummary = {
  ...VILLAGE_SUMMARY,
  id: "ent-hamlet-2",
  official_name: "Unmapped Hamlet",
  normalized_name: "unmapped hamlet",
  lgd_code: null,
  lgd_status: "unavailable",
  bbox: [78.07, 20.07, 78.07, 20.07],
  area_sq_km: null,
  area_source: "unavailable",
  geometry_status: "missing",
};

const EMPTY_FC: GeoJsonFeatureCollection = {
  type: "FeatureCollection",
  features: [],
  metadata: {},
};

describe("GeoWorkspacePage, MapCanvas & Ingestion Controls", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
  });

  it("shows empty pilot state when no entities are loaded and hides ingestion from viewer", async () => {
    const emptyStatus: GeoStatusResponse = {
      pilot_district_status: "NOT_DECIDED",
      pilot_policy_note: "Pilot district awaiting formal selection.",
      official_dataset_ready: false,
      total_entities: 0,
      official_entities: 0,
      synthetic_entities: 0,
      counts_by_level: {},
      last_ingestion_at: null,
      supported_formats: ["GeoJSON (.geojson/.json)"],
      storage_crs: "EPSG:4326",
      area_calculation_crs: "EPSG:7755",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/geo/status")) {
        return Promise.resolve(
          new Response(JSON.stringify(emptyStatus), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/geo/sources")) {
        return Promise.resolve(
          new Response(JSON.stringify(SOURCES_FIXTURE), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/geo/features")) {
        return Promise.resolve(
          new Response(JSON.stringify(EMPTY_FC), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ items: [], total: 0, page: 1, page_size: 50, has_next: false }),
          { status: 200, headers: { "content-type": "application/json" } }
        )
      );
    });

    renderGeoWorkspace(makeUser("viewer", ["workspace:read", "geo:read"]));

    await waitFor(() => {
      expect(screen.getByText("No Geographic Entities Loaded")).toBeInTheDocument();
    });
    expect(screen.getByText(/Pilot District: NOT_DECIDED/i)).toBeInTheDocument();
    expect(screen.queryByText(/VITE_MAP_STYLE_URL is not configured/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Import Geographic Dataset/i })).not.toBeInTheDocument();
  });

  it("supports search, region inspection, missing boundary notice, layer toggles, and planner ingestion", async () => {
    const populatedStatus: GeoStatusResponse = {
      pilot_district_status: "NOT_DECIDED",
      pilot_policy_note: "Pilot district awaiting formal selection.",
      official_dataset_ready: false,
      total_entities: 2,
      official_entities: 0,
      synthetic_entities: 2,
      counts_by_level: { village: 2 },
      last_ingestion_at: "2026-12-03T00:00:00Z",
      supported_formats: ["GeoJSON (.geojson/.json)"],
      storage_crs: "EPSG:4326",
      area_calculation_crs: "EPSG:7755",
    };

    const hamletDetail: GeoEntityDetailResponse = {
      ...HAMLET_NO_BOUNDARY,
      ancestors: [
        { id: "ent-state-1", admin_level: "state", official_name: "Synthetic State", lgd_code: "09" },
      ],
      children_count: 0,
      geometry_repair_note: null,
      source_crs: "EPSG:4326",
      source_record_ref: "row:4",
      properties: {},
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    };

    const pagePayload: PaginatedResponse<GeoEntitySummary> = {
      items: [VILLAGE_SUMMARY, HAMLET_NO_BOUNDARY],
      total: 2,
      page: 1,
      page_size: 50,
      has_next: false,
    };

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/geo/status")) {
        return Promise.resolve(
          new Response(JSON.stringify(populatedStatus), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/geo/sources")) {
        return Promise.resolve(
          new Response(JSON.stringify(SOURCES_FIXTURE), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes(`/geo/entities/${HAMLET_NO_BOUNDARY.id}/children`)) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 100, has_next: false }),
            { status: 200, headers: { "content-type": "application/json" } }
          )
        );
      }
      if (url.includes(`/geo/entities/${HAMLET_NO_BOUNDARY.id}`)) {
        return Promise.resolve(
          new Response(JSON.stringify(hamletDetail), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/geo/entities")) {
        return Promise.resolve(
          new Response(JSON.stringify(pagePayload), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify(EMPTY_FC), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      );
    });

    renderGeoWorkspace(
      makeUser("district_planner", ["workspace:read", "geo:read", "geo:ingest"])
    );

    await waitFor(() => {
      expect(screen.getByText("Unmapped Hamlet")).toBeInTheDocument();
    });

    // Click entity lacking polygon boundary and verify missing-boundary alert renders
    fireEvent.click(screen.getByText("Unmapped Hamlet"));
    await waitFor(() => {
      expect(screen.getByTestId("region-detail-panel")).toBeInTheDocument();
    });
    expect(screen.getByText(/Boundary Polygon Unavailable/i)).toBeInTheDocument();
    expect(screen.getByText("LGD Unavailable")).toBeInTheDocument();

    // Toggle layer visibility checkbox
    const boundariesCheckbox = screen.getByLabelText("Boundaries");
    fireEvent.click(boundariesCheckbox);
    await waitFor(() => {
      expect(mockMapInstance.setLayoutProperty).toHaveBeenCalled();
    });

    // District planner sees ingestion button and can open upload dialog
    fireEvent.click(screen.getByRole("button", { name: /Import Geographic Dataset/i }));
    expect(
      screen.getByRole("dialog", { name: /Import Geographic Dataset/i })
    ).toBeInTheDocument();
  });

  it("renders ErrorState when backend geographic API is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Offline"));
    renderGeoWorkspace(makeUser("viewer", ["workspace:read", "geo:read"]));

    await waitFor(() => {
      expect(screen.getByText("Geographic Workspace Unavailable")).toBeInTheDocument();
    });
  });

  it("renders verified LGD entities, supports pagination, and surfaces API search errors", async () => {
    const activeStatus: GeoStatusResponse = {
      pilot_district_status: "KHORDHA_ODISHA_PILOT_ACTIVE",
      pilot_policy_note: "Pilot district active.",
      official_dataset_ready: true,
      total_entities: 2,
      official_entities: 2,
      synthetic_entities: 0,
      counts_by_level: { state: 1, district: 1 },
      last_ingestion_at: "2026-12-06T00:00:00Z",
      supported_formats: ["GeoJSON (.geojson/.json)"],
      storage_crs: "EPSG:4326",
      area_calculation_crs: "EPSG:7755",
    };

    const khordhaSummary: GeoEntitySummary = {
      ...VILLAGE_SUMMARY,
      id: "ent-khordha",
      admin_level: "district",
      official_name: "Khordha",
      normalized_name: "khordha",
      lgd_code: "386",
      lgd_status: "verified",
      census_code: "2117",
      is_synthetic: false,
      epistemic_tier: "verified",
      verification_status: "verified",
    };

    const page2Item: GeoEntitySummary = {
      ...VILLAGE_SUMMARY,
      id: "ent-village-page2",
      official_name: "Page Two Village",
      normalized_name: "page two village",
      is_synthetic: false,
    };

    let failEntities = false;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/geo/status")) {
        return Promise.resolve(
          new Response(JSON.stringify(activeStatus), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/geo/sources")) {
        return Promise.resolve(
          new Response(JSON.stringify(SOURCES_FIXTURE), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/geo/entities")) {
        if (failEntities) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                error: {
                  code: "INTERNAL_SERVER_ERROR",
                  message: "Search query failed on server.",
                  details: [],
                  request_id: "req-1",
                },
              }),
              { status: 500, headers: { "content-type": "application/json" } }
            )
          );
        }
        const isPage2 = url.includes("page=2");
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [isPage2 ? page2Item : khordhaSummary],
              total: 2,
              page: isPage2 ? 2 : 1,
              page_size: 100,
              has_next: !isPage2,
            }),
            { status: 200, headers: { "content-type": "application/json" } }
          )
        );
      }
      return Promise.resolve(
        new Response(JSON.stringify(EMPTY_FC), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      );
    });

    renderGeoWorkspace(makeUser("public_demo", ["workspace:read", "geo:read"]));

    await waitFor(() => {
      expect(screen.getByText("Khordha")).toBeInTheDocument();
    });
    expect(screen.getByText(/Official Entities: 2/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => {
      expect(screen.getByText("Page Two Village")).toBeInTheDocument();
    });

    failEntities = true;
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    await waitFor(() => {
      expect(screen.getByText("Search Failed")).toBeInTheDocument();
    });
    expect(screen.getByText("Search query failed on server.")).toBeInTheDocument();
  });
});
