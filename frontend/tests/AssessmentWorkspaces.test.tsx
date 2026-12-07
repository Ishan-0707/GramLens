import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Toaster } from "@/components/ui/toaster";
import { AuthProvider, type AuthContextValue } from "@/contexts/AuthContext";
import { AssessmentWorkspacePage } from "@/features/assessment/AssessmentWorkspacePage";
import { VillageProfileWorkspacePage } from "@/features/assessment/VillageProfileWorkspacePage";
import type {
  AssessmentDashboardSummaryResponse,
  AssessmentMethodologyVersionItem,
  AssessmentTemplateItem,
  AuthenticatedUser,
  FacilityAssessmentItem,
  FacilitySummaryItem,
  GeoEntitySummary,
  KhordhaPilotReadinessResponse,
  RegionalProfileResponse,
  VillageProfileResponse,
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
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  };
}

function renderWithAuth(user: AuthenticatedUser, ui: React.ReactElement) {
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
        <MemoryRouter>{ui}</MemoryRouter>
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>
  );
}

const MOCK_DASHBOARD: AssessmentDashboardSummaryResponse = {
  total_villages: 4,
  assessed_villages: 1,
  partially_assessed_villages: 1,
  unassessed_villages: 2,
  total_assessments: 2,
  draft_assessments: 1,
  pending_review_assessments: 1,
  approved_assessments: 0,
  rejected_assessments: 0,
  avg_data_completeness_pct: 62.5,
  confidence_distribution: { high: 0, medium: 1, low: 0, insufficient: 1 },
  category_summaries: [
    {
      category_code: "education",
      category_name: "Education",
      assessed_facilities: 1,
      avg_condition_score: 84.5,
    },
    {
      category_code: "healthcare",
      category_name: "Healthcare",
      assessed_facilities: 0,
      avg_condition_score: null,
    },
  ],
  methodology_version_code: "v1.0-phase5",
};

const MOCK_VERSIONS: AssessmentMethodologyVersionItem[] = [
  {
    id: "ver-1",
    version_code: "v1.0-phase5",
    name: "Phase 5 Baseline",
    description: "Initial rural methodology",
    scoring_policy_json: {},
    is_active: true,
    is_default: true,
    created_at: "2026-12-03T00:00:00Z",
  },
];

const MOCK_TEMPLATES: AssessmentTemplateItem[] = [
  {
    id: "tpl-edu",
    methodology_version_id: "ver-1",
    methodology_version_code: "v1.0-phase5",
    category_id: "cat-edu",
    category_code: "education",
    code: "education_assessment_v1",
    name: "Education Facility Assessment",
    description: "Evaluates school infrastructure",
    checklist_schema_json: {},
    is_system: true,
    is_active: true,
    criteria: [
      {
        id: "c1",
        criterion_code: "edu_drinking_water_available",
        name: "Safe Drinking Water Functional",
        description: "Potable drinking water inside school",
        applicable_facility_type_codes: [],
        measurement_definition: "Observed tap/pump",
        data_type: "boolean",
        unit: null,
        assessment_method: "Inspection",
        acceptable_values_json: {},
        threshold_json: { expected: true },
        threshold_authority_type: "official_standard",
        threshold_source: "RTE Act 2009 Schedule",
        threshold_publication_date: "2009-08-26",
        threshold_applicability: "Primary schools",
        required_evidence: "Photo",
        freshness_max_days: 180,
        confidence_requirement: "medium",
        weight: 0.5,
        display_order: 10,
      },
    ],
  },
];

const MOCK_FACILITY: FacilitySummaryItem = {
  id: "fac-1",
  organization_id: "org-1",
  facility_name: "Rampur Primary School",
  category_id: "cat-edu",
  category_code: "education",
  category_name: "Education",
  facility_type_id: "type-1",
  facility_type_code: "primary_school",
  facility_type_name: "Primary School",
  geographic_entity: { id: "v-1", official_name: "Rampur", admin_level: "village", lgd_code: "9001" },
  latitude: 20.1,
  longitude: 85.6,
  ownership_type: "government",
  managing_authority: "SME Odisha",
  external_identifier: null,
  operational_status: "operational",
  physical_condition: "good",
  verification_status: "verified",
  epistemic_classification: "field_surveyed",
  data_quality_status: "complete",
  data_quality_issues: [],
  last_verified_at: null,
  is_synthetic: true,
  is_active: true,
  has_conflicting_sources: false,
  updated_at: "2026-12-03T00:00:00Z",
};

const MOCK_ASSESSMENT: FacilityAssessmentItem = {
  id: "fa-1",
  facility_id: "fac-1",
  facility_name: "Rampur Primary School",
  category_code: "education",
  facility_type_name: "Primary School",
  geographic_entity_id: "v-1",
  geographic_entity_name: "Rampur",
  template_id: "tpl-edu",
  template_code: "education_assessment_v1",
  methodology_version_code: "v1.0-phase5",
  version_number: 1,
  assessor_user_id: "other-user",
  assessment_date: "2026-12-03",
  workflow_status: "submitted",
  verification_status: "pending_verification",
  structural_condition: "good",
  functional_condition: "fully_functional",
  operational_readiness: "ready",
  maintenance_requirement: "routine",
  deficiencies: ["minor paint wear"],
  critical_defects: [],
  observations: { edu_drinking_water_available: true },
  evidence_refs: [],
  field_remarks: "Roof intact",
  review_notes: null,
  reviewed_by: null,
  reviewed_at: null,
  condition_score: 88.0,
  readiness_score: 100.0,
  score_breakdown: { methodology_version_code: "v1.0-phase5" },
  score_status: "calculated",
  confidence_score: 0.72,
  confidence_tier: "medium",
  confidence_breakdown: { source_authority: 0.85 },
  is_synthetic: true,
  created_at: "2026-12-03T00:00:00Z",
  updated_at: "2026-12-03T00:00:00Z",
};

function jsonResp(data: unknown, status = 200): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(data), {
      status,
      headers: { "content-type": "application/json" },
    })
  );
}

describe("Phase 5 AssessmentWorkspacePage & VillageProfileWorkspacePage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders dashboard summary, dynamic category checklist, methodology authority badges, and approval controls", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/assessments/dashboard")) {
        return jsonResp(MOCK_DASHBOARD);
      }
      if (url.includes("/assessments/methodology/versions")) {
        return jsonResp(MOCK_VERSIONS);
      }
      if (url.includes("/assessments/templates")) {
        return jsonResp(MOCK_TEMPLATES);
      }
      if (url.includes("/infrastructure/facilities")) {
        return jsonResp({
          items: [MOCK_FACILITY],
          total: 1,
          page: 1,
          page_size: 100,
          has_next: false,
        });
      }
      if (url.includes("/assessments/facilities")) {
        return jsonResp({
          items: [MOCK_ASSESSMENT],
          total: 1,
          page: 1,
          page_size: 50,
          has_next: false,
        });
      }
      return jsonResp({}, 404);
    });

    const checkerUser = makeUser("state_admin", [
      "assessment:read",
      "assessment:create",
      "assessment:approve",
      "assessment:methodology:manage",
    ]);

    renderWithAuth(checkerUser, <AssessmentWorkspacePage />);

    await waitFor(() => {
      expect(screen.getByText("62.5%")).toBeInTheDocument();
    });
    expect(screen.getByText("Not scored")).toBeInTheDocument();

    // Open Create form -> Facility Assessments tab
    fireEvent.click(screen.getByRole("button", { name: /New Assessment/i }));
    await waitFor(() => {
      expect(screen.getByText("Safe Drinking Water Functional")).toBeInTheDocument();
    });
    expect(screen.getByText("Official Standard")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Approve$/i })).toBeInTheDocument();

    // Methodology tab
    fireEvent.click(screen.getByRole("tab", { name: /Methodology & Templates/i }));
    await waitFor(() => {
      expect(screen.getByText("Education Facility Assessment")).toBeInTheDocument();
    });
  });

  it("renders 7-section Village Profile with outdated warning, Regional rollup, and Khordha readiness", async () => {
    const mockVillage: GeoEntitySummary = {
      id: "v-1",
      organization_id: "org-1",
      admin_level: "village",
      local_level_label: "Revenue Village",
      official_name: "Rampur",
      normalized_name: "rampur",
      lgd_code: "9001",
      lgd_status: "available",
      census_code: null,
      external_source_code: null,
      parent_id: "b-1",
      parent_name: "Sample Block",
      state_id: null,
      district_id: null,
      hierarchy_depth: 4,
      hierarchy_path: "Sample Block / Rampur",
      aliases: [],
      centroid: [85.6, 20.1],
      bbox: null,
      area_sq_km: 3.4,
      area_source: "synthetic",
      geometry_status: "missing",
      epistemic_tier: "synthetic_fixture",
      verification_status: "verified",
      confidence_score: 0.9,
      effective_date: null,
      is_synthetic: true,
      data_source_code: "synthetic_test_fixture",
      data_source_name: "QA Fixture",
    };

    const mockBlock: GeoEntitySummary = {
      ...mockVillage,
      id: "b-1",
      admin_level: "block",
      local_level_label: "CD Block",
      official_name: "Sample Block",
      normalized_name: "sample block",
      lgd_code: "3001",
      parent_id: null,
      parent_name: null,
      hierarchy_depth: 2,
      hierarchy_path: "Sample Block",
    };

    const mockProfile: VillageProfileResponse = {
      id: "vp-1",
      geographic_entity_id: "v-1",
      village_name: "Rampur",
      lgd_code: "9001",
      methodology_version_code: "v1.0-phase5",
      version_number: 1,
      profile_status: "assessed",
      geographic_identity: {
        official_name: "Rampur",
        lgd_code: "9001",
        hierarchy_path: "Sample Block / Rampur",
        area_sq_km: 3.4,
        boundary_source: "synthetic_test_fixture",
        verification_status: "verified",
      },
      infrastructure_inventory: { by_category: { education: 1 } },
      service_capacity: {},
      infrastructure_assessment: { unassessed_facility_count: 0 },
      population_profile: {
        present: true,
        reference_year: 2011,
        is_outdated: true,
        age_warning: "Population baseline references 2011 (15 years old).",
        total_population: 950,
        household_count: 190,
        school_age_population: 170,
        drinking_water_households: 190,
        source_name: "Census 2011",
      },
      data_reliability: {
        unverified_or_pending_facilities: 0,
        conflicting_sources_count: 0,
        missing_inputs: ["Healthcare beds missing"],
        accessibility_excluded_note: "Road-network accessibility & E2SFCA deferred to Phase 6.",
      },
      calculated_metrics: [
        {
          metric_code: "edu_classroom_capacity_vs_demand_pct",
          metric_name: "School Classroom Capacity vs. School-Age Population",
          category_code: "education",
          facility_id: null,
          state: "outdated_input",
          numeric_value: 88.24,
          unit: "%",
          formula: "(sum(classrooms) * 30 / school_age_population) * 100",
          inputs: {},
          input_sources: ["Census 2011"],
          reference_dates: {},
          methodology_version_code: "v1.0-phase5",
          confidence_tier: "low",
          limitations: ["2011 baseline flagged outdated"],
          calculated_at: "2026-12-03T00:00:00Z",
        },
      ],
      facility_assessments: [MOCK_ASSESSMENT],
      confidence_score: 0.72,
      confidence_tier: "medium",
      data_completeness_pct: 75.0,
      assessed_categories_count: 1,
      total_facilities_count: 1,
      verified_facilities_count: 1,
      is_synthetic: true,
      generated_at: "2026-12-03T00:00:00Z",
    };

    const mockRegional: RegionalProfileResponse = {
      id: "rp-1",
      geographic_entity_id: "b-1",
      region_name: "Sample Block",
      admin_level: "block",
      lgd_code: "3001",
      methodology_version_code: "v1.0-phase5",
      version_number: 1,
      total_villages: 2,
      assessed_villages: 1,
      partially_assessed_villages: 0,
      unassessed_villages: 1,
      aggregation_method_note: "Unassessed villages counted separately.",
      inventory_summary: {},
      condition_distribution: { good: 1 },
      operational_distribution: { operational: 1 },
      capacity_demand_summary: {},
      population_coverage: {},
      data_completeness_pct: 37.5,
      confidence_distribution: { medium: 1 },
      is_synthetic: true,
      generated_at: "2026-12-03T00:00:00Z",
    };

    const mockKhordha: KhordhaPilotReadinessResponse = {
      pilot_district: "Khordha",
      pilot_state: "Odisha, India",
      district_lgd_code: "386",
      state_lgd_code: "21",
      selection_status: "SELECTED_ONBOARDING_PENDING",
      known_cd_blocks: ["Balianta", "Balipatna", "Khordha", "Jatni"],
      approximate_gp_count: 189,
      approximate_village_count_range: "1,573-1,669 revenue villages",
      database_counts: {
        real_khordha_geographic_entities: 0,
        official_facilities: 0,
      },
      readiness_checklist: [
        { step: "Pilot Selected", status: "completed", detail: "Khordha LGD 386" },
      ],
      data_sources: [
        {
          source_code: "udise_plus_school",
          source_name: "UDISE+ Khordha",
          domain: "Education",
          authority: "MoE",
          availability_status: "restricted_institutional",
          publication_vintage: "Annual",
          coverage: "Schools",
          limitations: "Requires institutional request",
          imported_record_count: 0,
          onboarding_action: "Request CSV",
        },
      ],
      honest_status_note: "No fabricated Khordha boundaries exist in PostgreSQL.",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/geo/entities") && url.includes("admin_level=village")) {
        return jsonResp({ items: [mockVillage], total: 1, page: 1, page_size: 100, has_next: false });
      }
      if (url.includes("/geo/entities")) {
        return jsonResp({ items: [mockBlock, mockVillage], total: 2, page: 1, page_size: 100, has_next: false });
      }
      if (url.includes("/assessments/methodology/versions")) {
        return jsonResp(MOCK_VERSIONS);
      }
      if (url.includes("/assessments/villages/v-1/profile")) {
        return jsonResp(mockProfile);
      }
      if (url.includes("/assessments/villages/v-1/history")) {
        return jsonResp([]);
      }
      if (url.includes("/assessments/population")) {
        return jsonResp([]);
      }
      if (url.includes("/assessments/regions/b-1/profile")) {
        return jsonResp(mockRegional);
      }
      if (url.includes("/assessments/pilot/khordha")) {
        return jsonResp(mockKhordha);
      }
      return jsonResp({}, 404);
    });

    const planner = makeUser("district_planner", [
      "assessment:read",
      "population:manage",
      "profile:generate",
    ]);

    renderWithAuth(planner, <VillageProfileWorkspacePage />);

    await waitFor(() => {
      expect(screen.getByText(/Population baseline references 2011/i)).toBeInTheDocument();
    });
    expect(screen.getByText("outdated_input")).toBeInTheDocument();
    expect(screen.getByText(/Road-network accessibility & E2SFCA deferred to Phase 6/i)).toBeInTheDocument();

    // Regional Profiles tab
    fireEvent.click(screen.getByRole("tab", { name: "Regional Profiles" }));
    await waitFor(() => {
      expect(screen.getByText(/Unassessed villages counted separately/i)).toBeInTheDocument();
    });

    // Khordha Pilot Readiness tab
    fireEvent.click(screen.getByRole("tab", { name: "Khordha Pilot Readiness" }));
    await waitFor(() => {
      expect(screen.getByText("District LGD 386")).toBeInTheDocument();
    });
    expect(screen.getByText(/No fabricated Khordha boundaries exist in PostgreSQL/i)).toBeInTheDocument();
    expect(screen.getByText("restricted_institutional")).toBeInTheDocument();
  });
});
