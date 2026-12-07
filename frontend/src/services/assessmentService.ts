import { apiRequest } from "@/services/apiClient";
import type {
  AssessmentDashboardSummaryResponse,
  AssessmentMethodologyVersionItem,
  AssessmentTemplateItem,
  FacilityAssessmentItem,
  FunctionalCondition,
  KhordhaPilotReadinessResponse,
  MaintenanceRequirement,
  OperationalReadiness,
  PaginatedResponse,
  PopulationObservationItem,
  RegionalProfileResponse,
  StructuralCondition,
  VillageProfileHistoryItem,
  VillageProfileResponse,
} from "@/types/api";

export interface FacilityAssessmentCreatePayload {
  facility_id: string;
  template_id?: string | null;
  methodology_version_code?: string;
  assessment_date?: string | null;
  structural_condition: StructuralCondition;
  functional_condition: FunctionalCondition;
  operational_readiness: OperationalReadiness;
  maintenance_requirement: MaintenanceRequirement;
  deficiencies: string[];
  critical_defects: string[];
  observations: Record<string, unknown>;
  evidence_refs: Array<{
    label: string;
    url_or_ref: string;
    doc_type: "photo" | "survey_form" | "official_extract" | "lab_report" | "other";
  }>;
  field_remarks?: string | null;
  submit_immediately: boolean;
}

export interface PopulationCreatePayload {
  geographic_entity_id: string;
  reference_year: number;
  observation_period?: string;
  measurement_definition: string;
  total_population?: number | null;
  household_count?: number | null;
  school_age_population?: number | null;
  healthcare_target_population?: number | null;
  drinking_water_households?: number | null;
  agricultural_households?: number | null;
  source_name: string;
  source_type?:
    | "official_census"
    | "government_registry"
    | "district_survey"
    | "authorized_submission"
    | "estimated"
    | "synthetic_test_fixture";
  epistemic_classification?:
    | "official_verified"
    | "official_outdated"
    | "field_surveyed"
    | "user_submitted"
    | "estimated"
    | "unavailable";
  notes?: string | null;
  is_synthetic?: boolean;
}

export const assessmentService = {
  getDashboardSummary: (includeSynthetic = true) =>
    apiRequest<AssessmentDashboardSummaryResponse>(
      `/assessments/dashboard?include_synthetic=${String(includeSynthetic)}`
    ),

  getKhordhaReadiness: (includeSynthetic = true) =>
    apiRequest<KhordhaPilotReadinessResponse>(
      `/assessments/pilot/khordha?include_synthetic=${String(includeSynthetic)}`
    ),

  listMethodologyVersions: () =>
    apiRequest<AssessmentMethodologyVersionItem[]>("/assessments/methodology/versions"),

  createMethodologyVersion: (payload: {
    version_code: string;
    name: string;
    description: string;
    clone_from_version_code?: string | null;
    make_default?: boolean;
  }) =>
    apiRequest<AssessmentMethodologyVersionItem>("/assessments/methodology/versions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listTemplates: (methodologyVersionCode?: string, categoryCode?: string) => {
    const sp = new URLSearchParams();
    if (methodologyVersionCode) sp.set("methodology_version_code", methodologyVersionCode);
    if (categoryCode) sp.set("category_code", categoryCode);
    const qs = sp.toString();
    return apiRequest<AssessmentTemplateItem[]>(
      `/assessments/templates${qs ? `?${qs}` : ""}`
    );
  },

  addTemplateCriterion: (
    templateId: string,
    payload: {
      criterion_code: string;
      name: string;
      description: string;
      data_type: string;
      unit?: string | null;
      threshold_authority_type: "official_standard" | "gramlens_assessment_rule";
      threshold_source?: string | null;
      weight?: number | null;
    }
  ) =>
    apiRequest<AssessmentTemplateItem>(`/assessments/templates/${templateId}/criteria`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listPopulation: (geographicEntityId?: string, includeSynthetic = true) => {
    const sp = new URLSearchParams();
    if (geographicEntityId) sp.set("geographic_entity_id", geographicEntityId);
    sp.set("include_synthetic", String(includeSynthetic));
    return apiRequest<PopulationObservationItem[]>(`/assessments/population?${sp.toString()}`);
  },

  createPopulation: (payload: PopulationCreatePayload) =>
    apiRequest<PopulationObservationItem>("/assessments/population", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listAssessments: (opts: {
    facilityId?: string;
    geographicEntityId?: string;
    workflowStatus?: string;
    includeSynthetic?: boolean;
    page?: number;
    pageSize?: number;
  } = {}) => {
    const sp = new URLSearchParams();
    if (opts.facilityId) sp.set("facility_id", opts.facilityId);
    if (opts.geographicEntityId) sp.set("geographic_entity_id", opts.geographicEntityId);
    if (opts.workflowStatus) sp.set("workflow_status", opts.workflowStatus);
    if (opts.includeSynthetic !== undefined) {
      sp.set("include_synthetic", String(opts.includeSynthetic));
    }
    if (opts.page) sp.set("page", String(opts.page));
    if (opts.pageSize) sp.set("page_size", String(opts.pageSize));
    return apiRequest<PaginatedResponse<FacilityAssessmentItem>>(
      `/assessments/facilities?${sp.toString()}`
    );
  },

  createAssessment: (payload: FacilityAssessmentCreatePayload) =>
    apiRequest<FacilityAssessmentItem>("/assessments/facilities", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  submitAssessment: (assessmentId: string) =>
    apiRequest<FacilityAssessmentItem>(`/assessments/facilities/${assessmentId}?submit=true`, {
      method: "PATCH",
      body: JSON.stringify({}),
    }),

  reviewAssessment: (
    assessmentId: string,
    payload: { decision: "approved" | "rejected"; review_notes?: string | null }
  ) =>
    apiRequest<FacilityAssessmentItem>(`/assessments/facilities/${assessmentId}/review`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getLatestVillageProfile: (villageId: string) =>
    apiRequest<VillageProfileResponse>(`/assessments/villages/${villageId}/profile`),

  generateVillageProfile: (villageId: string, methodologyVersionCode?: string) => {
    const qs = methodologyVersionCode
      ? `?methodology_version_code=${encodeURIComponent(methodologyVersionCode)}`
      : "";
    return apiRequest<VillageProfileResponse>(`/assessments/villages/${villageId}/profile${qs}`, {
      method: "POST",
    });
  },

  getVillageHistory: (villageId: string) =>
    apiRequest<VillageProfileHistoryItem[]>(`/assessments/villages/${villageId}/history`),

  generateRegionalProfile: (
    regionId: string,
    opts: { methodologyVersionCode?: string; includeSynthetic?: boolean } = {}
  ) => {
    const sp = new URLSearchParams();
    if (opts.methodologyVersionCode) {
      sp.set("methodology_version_code", opts.methodologyVersionCode);
    }
    if (opts.includeSynthetic !== undefined) {
      sp.set("include_synthetic", String(opts.includeSynthetic));
    }
    const qs = sp.toString();
    return apiRequest<RegionalProfileResponse>(
      `/assessments/regions/${regionId}/profile${qs ? `?${qs}` : ""}`,
      { method: "POST" }
    );
  },
};
