import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Toaster } from "@/components/ui/toaster";
import { AuthProvider, type AuthContextValue } from "@/contexts/AuthContext";
import { InfrastructureWorkspacePage } from "@/features/infrastructure/InfrastructureWorkspacePage";
import type {
  AuthenticatedUser,
  FacilityDetailResponse,
  FacilitySummaryItem,
  GeoEntitySummary,
  InfraIngestionBatchDetailResponse,
  InfraInventorySummaryResponse,
  InfrastructureCategoryItem,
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
    organization: {
      id: "org-1",
      name: "District Planning Unit",
      slug: "district-planning-unit",
      org_type: "district_office",
      region_code: "0901",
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
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  };
}

function renderInfraWorkspace(user: AuthenticatedUser) {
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
          <InfrastructureWorkspacePage />
        </MemoryRouter>
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>
  );
}

const CATEGORIES_FIXTURE: InfrastructureCategoryItem[] = [
  {
    id: "cat-edu",
    code: "education",
    name: "Education",
    description: "Schools and learning centres",
    icon_key: "graduation-cap",
    display_order: 1,
    attribute_schema: {
      properties: {
        board: { type: "string", enum: ["State Board", "CBSE", "NA"] },
      },
      additionalProperties: true,
    },
    capacity_metrics_schema: [
      {
        key: "classrooms",
        label: "Classrooms",
        unit: "rooms",
        value_type: "integer",
        min: 0,
      },
    ],
    is_system: true,
    is_active: true,
    facility_types: [
      {
        id: "ft-ps",
        category_id: "cat-edu",
        code: "primary_school",
        name: "Primary School",
        description: "Primary school",
        extra_attribute_schema: {
          properties: {
            midday_meal_kitchen: { type: "boolean" },
          },
        },
        is_system: true,
        is_active: true,
      },
    ],
  },
  {
    id: "cat-health",
    code: "healthcare",
    name: "Healthcare",
    description: "Clinics and sub-centres",
    icon_key: "heart-pulse",
    display_order: 2,
    attribute_schema: {
      properties: {
        ambulance_available: { type: "boolean" },
      },
    },
    capacity_metrics_schema: [
      { key: "beds", label: "Beds", unit: "beds", value_type: "integer", min: 0 },
    ],
    is_system: true,
    is_active: true,
    facility_types: [
      {
        id: "ft-hsc",
        category_id: "cat-health",
        code: "health_sub_centre",
        name: "Health Sub Centre",
        description: "Sub-centre",
        extra_attribute_schema: {
          properties: {
            midday_meal_kitchen: { type: "boolean" },
          },
        },
        is_system: true,
        is_active: true,
      },
    ],
  },
];

const GEO_ENTITIES_FIXTURE: PaginatedResponse<GeoEntitySummary> = {
  items: [
    {
      id: "geo-v1",
      organization_id: null,
      admin_level: "village",
      local_level_label: null,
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
      hierarchy_depth: 3,
      hierarchy_path: "geo-v1",
      aliases: [],
      centroid: [78.03, 20.03],
      bbox: [78.01, 20.01, 78.06, 20.06],
      area_sq_km: 12.0,
      area_source: "calculated_epsg7755",
      geometry_status: "valid",
      epistemic_tier: "synthetic_fixture",
      verification_status: "unverified",
      confidence_score: 0.4,
      effective_date: null,
      is_synthetic: true,
      data_source_code: "synthetic_test_fixture",
      data_source_name: "Synthetic Fixtures",
    },
  ],
  total: 1,
  page: 1,
  page_size: 100,
  has_next: false,
};

const FACILITY_SUMMARY: FacilitySummaryItem = {
  id: "fac-1",
  organization_id: "org-1",
  facility_name: "Synthetic Primary School Alpha",
  category_id: "cat-edu",
  category_code: "education",
  category_name: "Education",
  facility_type_id: "ft-ps",
  facility_type_code: "primary_school",
  facility_type_name: "Primary School",
  geographic_entity: {
    id: "geo-v1",
    official_name: "Synthetic Village East",
    admin_level: "village",
    lgd_code: "09010101",
  },
  latitude: 20.035,
  longitude: 78.035,
  ownership_type: "government",
  managing_authority: "District Education Dept",
  external_identifier: "UDISE-SYN-01",
  operational_status: "operational",
  physical_condition: "fair",
  verification_status: "pending_verification",
  epistemic_classification: "field_surveyed",
  data_quality_status: "needs_review",
  data_quality_issues: ["Conflicting physical condition observation"],
  last_verified_at: null,
  is_synthetic: true,
  is_active: true,
  has_conflicting_sources: true,
  updated_at: "2026-12-03T10:00:00Z",
};

const FACILITY_DETAIL: FacilityDetailResponse = {
  ...FACILITY_SUMMARY,
  description: "Two-block primary school",
  address: "East Ward",
  establishment_year: 1998,
  facility_reference_code: "REF-01",
  operational_notes: "Open regular school hours",
  operational_updated_at: "2026-12-03T09:00:00Z",
  condition_notes: "Roof needs minor repair",
  condition_assessed_at: "2026-12-03T09:00:00Z",
  attributes: { board: "State Board" },
  capacity_metrics: [
    {
      id: "cm-1",
      metric_key: "classrooms",
      metric_label: "Classrooms",
      numeric_value: 4,
      text_value: null,
      unit: "rooms",
      measurement_date: null,
      provenance_record_id: null,
      updated_at: "2026-12-03T09:00:00Z",
    },
  ],
  service_coverages: [
    {
      id: "cov-1",
      households_served: 120,
      population_served: 540,
      villages_served_count: 1,
      served_geographic_entity_ids: ["geo-v1"],
      coverage_description: "Village East",
      service_area_sq_km: null,
      coverage_basis: "reported",
      source_name: "Field Survey",
      measurement_date: null,
      created_at: "2026-12-03T09:00:00Z",
    },
  ],
  provenance_records: [
    {
      id: "prov-1",
      facility_id: "fac-1",
      source_type: "field_survey",
      source_name: "Field Inspection Nov",
      source_organization: "Block Office",
      source_url: null,
      collection_date: null,
      publication_date: null,
      last_verification_date: null,
      ingestion_method: "manual_entry",
      external_identifier: "UDISE-SYN-01",
      supporting_document_ref: null,
      source_checksum: null,
      import_batch_id: null,
      epistemic_classification: "field_surveyed",
      verification_status: "pending_verification",
      is_conflicting: true,
      conflict_notes: "physical_condition mismatch: existing='fair' vs observed='poor'",
      observed_payload: { physical_condition: "poor" },
      reviewed_by: null,
      reviewed_at: null,
      review_notes: null,
      created_at: "2026-12-03T09:00:00Z",
    },
  ],
  history: [
    {
      id: "hist-1",
      change_type: "facility_created",
      previous_values: {},
      new_values: { operational_status: "operational", physical_condition: "fair" },
      reason: "Initial registration",
      provenance_record_id: null,
      changed_by: "user-district_planner",
      changed_at: "2026-12-03T09:00:00Z",
    },
  ],
  created_at: "2026-12-03T09:00:00Z",
};

const SUMMARY_FIXTURE: InfraInventorySummaryResponse = {
  pilot_district_status: "NOT_DECIDED",
  total_facilities: 1,
  official_facilities: 0,
  synthetic_facilities: 1,
  pending_verification_count: 1,
  conflicting_source_count: 1,
  by_category: [{ category_code: "education", category_name: "Education", count: 1 }],
  by_facility_type: [
    {
      category_code: "education",
      facility_type_code: "primary_school",
      facility_type_name: "Primary School",
      count: 1,
    },
  ],
  by_operational_status: { operational: 1 },
  by_physical_condition: { fair: 1 },
  by_verification_status: { pending_verification: 1 },
  recently_updated: [FACILITY_SUMMARY],
  recent_batches: [],
};

describe("InfrastructureWorkspacePage & Phase 4 Components", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
  });

  function mockStandardFetch(extraHandler?: (url: string, init?: RequestInit) => Response | null) {
    return vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (extraHandler) {
        const custom = extraHandler(url, init);
        if (custom) return Promise.resolve(custom);
      }
      if (url.includes("/infrastructure/taxonomy/categories")) {
        return Promise.resolve(
          new Response(JSON.stringify(CATEGORIES_FIXTURE), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/geo/entities")) {
        return Promise.resolve(
          new Response(JSON.stringify(GEO_ENTITIES_FIXTURE), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/infrastructure/summary")) {
        return Promise.resolve(
          new Response(JSON.stringify(SUMMARY_FIXTURE), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/infrastructure/ingestion/batches")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 15, has_next: false }),
            { status: 200, headers: { "content-type": "application/json" } }
          )
        );
      }
      if (url.match(/\/infrastructure\/facilities\/fac-1$/)) {
        return Promise.resolve(
          new Response(JSON.stringify(FACILITY_DETAIL), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/infrastructure/facilities")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [FACILITY_SUMMARY],
              total: 1,
              page: 1,
              page_size: 20,
              has_next: false,
            }),
            { status: 200, headers: { "content-type": "application/json" } }
          )
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });
  }

  it("hides creation & ingestion tabs for read-only viewer while displaying directory & detail", async () => {
    mockStandardFetch();
    const viewer = makeUser("viewer", ["infra:read", "geo:read"]);
    renderInfraWorkspace(viewer);

    expect(await screen.findByText("Synthetic Primary School Alpha")).toBeInTheDocument();
    expect(screen.getByText("Conflict")).toBeInTheDocument();

    // Viewer must NOT see Add Facility or Data Import tab
    expect(screen.queryByRole("button", { name: /Add Facility/i })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Data Import" })).toBeNull();

    // Clicking facility opens detail drawer without verify/mutation actions
    fireEvent.click(screen.getByText("Synthetic Primary School Alpha"));
    expect(await screen.findByText(/Reported Service Coverage/i)).toBeInTheDocument();
    expect(screen.getByText(/Field Inspection Nov/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save Operational Status/i })).toBeNull();
    expect(screen.queryByText(/Authorized Verification Sign-Off/i)).toBeNull();
  });

  it("supports directory filtering, conditional create form fields, and verification sign-off for planner", async () => {
    const fetchSpy = mockStandardFetch((url, init) => {
      if (url.endsWith("/infrastructure/facilities/fac-1/verify") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            ...FACILITY_DETAIL,
            verification_status: "verified",
            has_conflicting_sources: false,
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      return null;
    });

    const planner = makeUser("district_planner", [
      "infra:read",
      "infra:create",
      "infra:update",
      "infra:verify",
      "infra:ingest:upload",
      "infra:ingest:commit",
    ]);
    renderInfraWorkspace(planner);

    expect(await screen.findByText("Synthetic Primary School Alpha")).toBeInTheDocument();

    // Category filter updates query string
    fireEvent.change(screen.getByLabelText("Filter by category"), {
      target: { value: "healthcare" },
    });
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("category_code=healthcare"),
        expect.anything()
      );
    });

    // Open Add Facility modal and verify dynamic category + type extra attribute fields
    fireEvent.click(screen.getByRole("button", { name: /Add Facility/i }));
    expect(await screen.findByLabelText(/Classrooms \(rooms\)/i)).toBeInTheDocument();
    expect(screen.getByText(/midday meal kitchen/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Infrastructure Category \*/i), {
      target: { value: "cat-health" },
    });
    expect(await screen.findByLabelText(/Beds \(beds\)/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    // Verification Queue tab & verification sign-off
    fireEvent.click(screen.getByRole("tab", { name: "Verification & Conflicts" }));
    expect(await screen.findByText(/Verification & Source-Conflict Queue/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Review & Verify/i }));
    expect(await screen.findByText(/Authorized Verification Sign-Off/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Apply Decision/i }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("/infrastructure/facilities/fac-1/verify"),
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("uploads CSV preview and performs explicit commit in Data Import tab", async () => {
    const previewBatch: InfraIngestionBatchDetailResponse = {
      batch: {
        id: "batch-1",
        organization_id: "org-1",
        uploaded_by_user_id: "user-1",
        committed_by_user_id: null,
        filename: "schools.csv",
        file_format: "csv",
        file_checksum_sha256: "abc",
        source_type: "government_dataset",
        source_name: "Departmental Export",
        source_organization: null,
        epistemic_classification: "official_unverified_recent",
        is_synthetic: true,
        status: "validated",
        column_mapping: {},
        total_records: 2,
        valid_records: 1,
        invalid_records: 1,
        duplicate_records: 0,
        conflict_records: 0,
        imported_records: 0,
        updated_records: 0,
        rejected_records: 1,
        skipped_protected_records: 0,
        created_at: "2026-12-03T10:00:00Z",
        committed_at: null,
      },
      preview_rows: [
        {
          row_index: 1,
          status: "valid",
          facility_name: "Synthetic School Preview",
          category_code: "education",
          geographic_entity: "Synthetic Village East",
        },
        {
          row_index: 2,
          status: "rejected",
          facility_name: "Bad Row",
          reason: "Invalid latitude",
        },
      ],
      rejections: [],
      detected_columns: ["facility_name", "category_code"],
    };

    const fetchSpy = mockStandardFetch((url) => {
      if (url.includes("/infrastructure/ingestion/upload")) {
        return new Response(JSON.stringify(previewBatch), {
          status: 201,
          headers: { "content-type": "application/json" },
        });
      }
      if (url.includes("/infrastructure/ingestion/batches/batch-1/commit")) {
        return new Response(
          JSON.stringify({
            ...previewBatch,
            batch: { ...previewBatch.batch, status: "committed", imported_records: 1 },
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      return null;
    });

    const planner = makeUser("district_planner", [
      "infra:read",
      "infra:ingest:upload",
      "infra:ingest:commit",
    ]);
    renderInfraWorkspace(planner);

    fireEvent.click(await screen.findByRole("tab", { name: "Data Import" }));
    const fileInput = screen.getByLabelText(/Dataset File/i) as HTMLInputElement;
    const csvFile = new File(["facility_name\nSynthetic School Preview"], "schools.csv", {
      type: "text/csv",
    });
    fireEvent.change(fileInput, { target: { files: [csvFile] } });
    fireEvent.click(screen.getByRole("button", { name: /Upload & Preview Validation/i }));

    expect(await screen.findByTestId("infra-ingestion-preview")).toBeInTheDocument();
    expect(screen.getByText("Synthetic School Preview")).toBeInTheDocument();
    expect(screen.getByText("Invalid latitude")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Commit Validated Import/i }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("/infrastructure/ingestion/batches/batch-1/commit"),
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("displays ErrorState cleanly when facilities API returns server error", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/infrastructure/taxonomy/categories")) {
        return Promise.resolve(
          new Response(JSON.stringify(CATEGORIES_FIXTURE), {
            status: 200,
            headers: { "content-type": "application/json" },
          })
        );
      }
      if (url.includes("/infrastructure/facilities")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              error: { code: "DB_UNAVAILABLE", message: "Spatial database connection timeout" },
            }),
            { status: 503, headers: { "content-type": "application/json" } }
          )
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ items: [], total: 0, page: 1, page_size: 20, has_next: false }),
          {
            status: 200,
            headers: { "content-type": "application/json" },
          }
        )
      );
    });

    const viewer = makeUser("viewer", ["infra:read"]);
    renderInfraWorkspace(viewer);

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load facilities");
    expect(screen.getByText(/Spatial database connection timeout/i)).toBeInTheDocument();
  });
});
