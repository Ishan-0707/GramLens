export interface ApiErrorDetail {
  field: string;
  issue: string;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: ApiErrorDetail[];
    request_id: string;
  };
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export interface DatabaseHealthResponse {
  status: "healthy" | "degraded" | "unavailable";
  database_connected: boolean;
  postgis_enabled: boolean;
  postgis_version: string | null;
  foundation_schema_ready: boolean;
  message: string;
  timestamp: string;
}

export type IntelligenceLevel = "village" | "regional" | "investment" | "foundation";

export interface ModuleStatusItem {
  key: string;
  name: string;
  intelligence_level: IntelligenceLevel;
  target_phase: number;
  status: "active" | "partially_complete" | "planned";
}

export interface AuthBoundaryResponse {
  provider: string;
  phase_status: string;
  auth_enabled: boolean;
  enforcement_layer: string;
}

export interface SystemStatusResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  phase: string;
  pilot_district_status: string;
  database: DatabaseHealthResponse;
  auth_boundary: AuthBoundaryResponse;
  modules: ModuleStatusItem[];
  timestamp: string;
}

export interface VersionMetaResponse {
  name: string;
  version: string;
  phase: string;
  environment: string;
  api_prefix: string;
  pilot_scope: {
    strategy: string;
    district: string;
    state: string;
    multi_district_ready: boolean;
  };
}

export type AccountStatus = "active" | "suspended" | "disabled";

export interface RoleSummary {
  id: string;
  name: string;
  display_name: string;
  description: string;
  hierarchy_level: number;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  org_type: "state_dept" | "district_office" | "block_office" | "partner" | string;
  region_code: string | null;
  is_active: boolean;
}

export interface AuthenticatedUser {
  id: string;
  supabase_user_id: string;
  email: string;
  full_name: string;
  phone: string | null;
  designation: string | null;
  account_status: AccountStatus;
  assigned_region_code: string | null;
  organization: OrganizationSummary | null;
  roles: RoleSummary[];
  permissions: string[];
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProfileUpdatePayload {
  full_name?: string;
  phone?: string | null;
  designation?: string | null;
}

export interface AuthStatusResponse {
  provider: string;
  auth_enabled: boolean;
  jwks_configured: boolean;
  allowed_algorithms: string[];
  enforcement_layer: string;
  message: string;
}

export interface AdminUserItem {
  id: string;
  supabase_user_id: string;
  email: string;
  full_name: string;
  phone: string | null;
  designation: string | null;
  account_status: AccountStatus;
  assigned_region_code: string | null;
  organization: OrganizationSummary | null;
  roles: RoleSummary[];
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  has_next: boolean;
}

export interface AdminUserUpdatePayload {
  full_name?: string;
  phone?: string | null;
  designation?: string | null;
  organization_id?: string | null;
  assigned_region_code?: string | null;
}

export interface OrganizationCreatePayload {
  name: string;
  slug: string;
  org_type: "state_dept" | "district_office" | "block_office" | "partner";
  region_code?: string | null;
}

export interface AuditLogItem {
  id: string;
  actor_user_id: string | null;
  actor_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export type AdminLevel =
  | "country"
  | "state"
  | "district"
  | "sub_district"
  | "block"
  | "gram_panchayat"
  | "village";

export type EpistemicTier =
  | "verified"
  | "official_outdated"
  | "estimated"
  | "user_submitted"
  | "synthetic_fixture"
  | "unavailable";

export type GeometryStatus = "valid" | "repaired" | "missing" | "invalid";
export type VerificationStatus = "verified" | "unverified" | "conflicted";

export interface DataSourceListItem {
  id: string;
  code: string;
  name: string;
  source_type: string;
  authority_name: string | null;
  source_url: string | null;
  license: string | null;
  default_epistemic_tier: EpistemicTier;
  description: string;
  is_official: boolean;
  entity_count: number;
}

export interface GeoAncestorItem {
  id: string;
  admin_level: AdminLevel;
  official_name: string;
  lgd_code: string | null;
}

export interface GeoEntitySummary {
  id: string;
  organization_id: string | null;
  admin_level: AdminLevel;
  local_level_label: string | null;
  official_name: string;
  normalized_name: string;
  lgd_code: string | null;
  lgd_status: "available" | "verified" | "unavailable" | "unverified";
  census_code: string | null;
  external_source_code: string | null;
  parent_id: string | null;
  parent_name: string | null;
  state_id: string | null;
  district_id: string | null;
  hierarchy_depth: number;
  hierarchy_path: string;
  aliases: string[];
  centroid: [number, number] | null;
  bbox: [number, number, number, number] | null;
  area_sq_km: number | null;
  area_source: string;
  geometry_status: GeometryStatus;
  epistemic_tier: EpistemicTier;
  verification_status: VerificationStatus;
  confidence_score: number;
  effective_date: string | null;
  is_synthetic: boolean;
  data_source_code: string | null;
  data_source_name: string | null;
}

export interface GeoEntityDetailResponse extends GeoEntitySummary {
  ancestors: GeoAncestorItem[];
  children_count: number;
  geometry_repair_note: string | null;
  source_crs: string | null;
  source_record_ref: string | null;
  properties: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface GeoStatusResponse {
  pilot_district_status: string;
  pilot_policy_note: string;
  official_dataset_ready: boolean;
  total_entities: number;
  official_entities: number;
  synthetic_entities: number;
  counts_by_level: Record<string, number>;
  last_ingestion_at: string | null;
  supported_formats: string[];
  storage_crs: string;
  area_calculation_crs: string;
}

export interface GeoJsonFeature {
  type: "Feature";
  id: string;
  geometry: {
    type: string;
    coordinates: unknown;
  } | null;
  properties: Record<string, unknown>;
}

export interface GeoJsonFeatureCollection {
  type: "FeatureCollection";
  features: GeoJsonFeature[];
  metadata: Record<string, unknown>;
}

export interface GeoBoundaryResponse {
  entity: GeoEntitySummary;
  feature: GeoJsonFeature | null;
  simplified: boolean;
}

export interface GeoPointLookupResponse {
  lng: number;
  lat: number;
  matches: GeoEntitySummary[];
}

export interface GeoIngestionRejectionItem {
  id: string;
  row_index: number;
  source_identifier: string | null;
  official_name: string | null;
  admin_level: string | null;
  rejection_code: string;
  rejection_reason: string;
  raw_properties: Record<string, unknown>;
  created_at: string;
}

export interface GeoIngestionBatchItem {
  id: string;
  organization_id: string | null;
  uploaded_by_user_id: string | null;
  data_source_code: string;
  data_source_name: string;
  filename: string;
  file_format: string;
  file_checksum_sha256: string;
  source_crs: string | null;
  source_publication_date: string | null;
  mode: "validate_only" | "commit";
  status: string;
  epistemic_tier: EpistemicTier;
  is_synthetic: boolean;
  total_records: number;
  valid_records: number;
  invalid_records: number;
  duplicate_records: number;
  missing_identifiers: number;
  missing_parents: number;
  invalid_geometries: number;
  repaired_geometries: number;
  imported_records: number;
  updated_records: number;
  rejected_records: number;
  skipped_lower_quality: number;
  summary: Record<string, unknown>;
  created_at: string;
  completed_at: string | null;
}

export interface GeoIngestionBatchDetailResponse {
  batch: GeoIngestionBatchItem;
  rejections: GeoIngestionRejectionItem[];
}

// ---------------------------------------------------------------------------
// Phase 4: Infrastructure & Public-Service Data Management Types
// ---------------------------------------------------------------------------
export type OwnershipType = "government" | "private" | "community" | "ppp" | "ngo" | "unknown";
export type OperationalStatus =
  | "operational"
  | "partially_operational"
  | "temporarily_non_operational"
  | "permanently_closed"
  | "under_construction"
  | "unknown";
export type PhysicalCondition = "good" | "fair" | "poor" | "critical" | "not_assessed";
export type InfraVerificationStatus =
  | "verified"
  | "pending_verification"
  | "unverified"
  | "rejected"
  | "outdated";
export type EpistemicClassification =
  | "official_verified"
  | "official_unverified_recent"
  | "field_surveyed"
  | "user_submitted"
  | "estimated"
  | "unavailable";
export type SourceType =
  | "government_dataset"
  | "government_report"
  | "official_registry"
  | "census_dataset"
  | "field_survey"
  | "authorized_submission"
  | "other_documented";

export interface CapacityMetricDefinition {
  key: string;
  label: string;
  unit?: string | null;
  value_type: "integer" | "number" | "string" | "boolean";
  min?: number | null;
}

export interface FacilityTypeSummary {
  id: string;
  category_id: string;
  code: string;
  name: string;
  description: string;
  extra_attribute_schema: Record<string, unknown> | null;
  is_system: boolean;
  is_active: boolean;
}

export interface InfrastructureCategoryItem {
  id: string;
  code: string;
  name: string;
  description: string;
  icon_key: string;
  display_order: number;
  attribute_schema: {
    properties?: Record<
      string,
      { type?: string; enum?: string[]; maxLength?: number }
    >;
    additionalProperties?: boolean;
  };
  capacity_metrics_schema: CapacityMetricDefinition[];
  is_system: boolean;
  is_active: boolean;
  facility_types: FacilityTypeSummary[];
}

export interface CapacityMetricItem {
  id: string;
  metric_key: string;
  metric_label: string;
  numeric_value: number | null;
  text_value: string | null;
  unit: string | null;
  measurement_date: string | null;
  provenance_record_id: string | null;
  updated_at: string;
}

export interface ServiceCoverageItem {
  id: string;
  households_served: number | null;
  population_served: number | null;
  villages_served_count: number | null;
  served_geographic_entity_ids: string[];
  coverage_description: string | null;
  service_area_sq_km: number | null;
  coverage_basis: "reported" | "estimated" | "unavailable";
  source_name: string | null;
  measurement_date: string | null;
  created_at: string;
}

export interface ProvenanceRecordItem {
  id: string;
  facility_id: string;
  source_type: SourceType;
  source_name: string;
  source_organization: string | null;
  source_url: string | null;
  collection_date: string | null;
  publication_date: string | null;
  last_verification_date: string | null;
  ingestion_method: string;
  external_identifier: string | null;
  supporting_document_ref: string | null;
  source_checksum: string | null;
  import_batch_id: string | null;
  epistemic_classification: EpistemicClassification;
  verification_status: InfraVerificationStatus;
  is_conflicting: boolean;
  conflict_notes: string | null;
  observed_payload: Record<string, unknown>;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
  created_at: string;
}

export interface FacilityHistoryItem {
  id: string;
  change_type: string;
  previous_values: Record<string, unknown>;
  new_values: Record<string, unknown>;
  reason: string | null;
  provenance_record_id: string | null;
  changed_by: string | null;
  changed_at: string;
}

export interface FacilityGeoRef {
  id: string;
  official_name: string;
  admin_level: string;
  lgd_code: string | null;
}

export interface FacilitySummaryItem {
  id: string;
  organization_id: string | null;
  facility_name: string;
  category_id: string;
  category_code: string;
  category_name: string;
  facility_type_id: string;
  facility_type_code: string;
  facility_type_name: string;
  geographic_entity: FacilityGeoRef;
  latitude: number | null;
  longitude: number | null;
  ownership_type: OwnershipType;
  managing_authority: string | null;
  external_identifier: string | null;
  operational_status: OperationalStatus;
  physical_condition: PhysicalCondition;
  verification_status: InfraVerificationStatus;
  epistemic_classification: EpistemicClassification;
  data_quality_status: "complete" | "partial" | "needs_review" | string;
  data_quality_issues: string[];
  last_verified_at: string | null;
  is_synthetic: boolean;
  is_active: boolean;
  has_conflicting_sources: boolean;
  updated_at: string;
}

export interface FacilityDetailResponse extends FacilitySummaryItem {
  description: string | null;
  address: string | null;
  establishment_year: number | null;
  facility_reference_code: string | null;
  operational_notes: string | null;
  operational_updated_at: string | null;
  condition_notes: string | null;
  condition_assessed_at: string | null;
  attributes: Record<string, unknown>;
  capacity_metrics: CapacityMetricItem[];
  service_coverages: ServiceCoverageItem[];
  provenance_records: ProvenanceRecordItem[];
  history: FacilityHistoryItem[];
  created_at: string;
}

export interface InfraIngestionRejectionItem {
  id: string;
  row_index: number;
  external_identifier: string | null;
  facility_name: string | null;
  error_code: string;
  error_reason: string;
  raw_row: Record<string, unknown>;
  created_at: string;
}

export interface InfraIngestionBatchItem {
  id: string;
  organization_id: string | null;
  uploaded_by_user_id: string | null;
  committed_by_user_id: string | null;
  filename: string;
  file_format: string;
  file_checksum_sha256: string;
  source_type: SourceType;
  source_name: string;
  source_organization: string | null;
  epistemic_classification: EpistemicClassification;
  is_synthetic: boolean;
  status: string;
  column_mapping: Record<string, string>;
  total_records: number;
  valid_records: number;
  invalid_records: number;
  duplicate_records: number;
  conflict_records: number;
  imported_records: number;
  updated_records: number;
  rejected_records: number;
  skipped_protected_records: number;
  created_at: string;
  committed_at: string | null;
}

export interface InfraIngestionBatchDetailResponse {
  batch: InfraIngestionBatchItem;
  preview_rows: Array<Record<string, unknown>>;
  rejections: InfraIngestionRejectionItem[];
  detected_columns: string[];
}

export interface InfraInventorySummaryResponse {
  pilot_district_status: string;
  total_facilities: number;
  official_facilities: number;
  synthetic_facilities: number;
  pending_verification_count: number;
  conflicting_source_count: number;
  by_category: Array<{ category_code: string; category_name: string; count: number }>;
  by_facility_type: Array<{
    category_code: string;
    facility_type_code: string;
    facility_type_name: string;
    count: number;
  }>;
  by_operational_status: Record<string, number>;
  by_physical_condition: Record<string, number>;
  by_verification_status: Record<string, number>;
  recently_updated: FacilitySummaryItem[];
  recent_batches: InfraIngestionBatchItem[];
}

// ---------------------------------------------------------------------------
// Phase 5 — Infrastructure Assessment & Village Profiling
// ---------------------------------------------------------------------------
export type StructuralCondition =
  | "excellent"
  | "good"
  | "fair"
  | "poor"
  | "critical"
  | "not_assessed";

export type FunctionalCondition =
  | "fully_functional"
  | "partially_functional"
  | "non_functional"
  | "not_assessed";

export type OperationalReadiness = "ready" | "partially_ready" | "not_ready" | "not_assessed";

export type MaintenanceRequirement =
  | "none"
  | "routine"
  | "major_repair"
  | "rehabilitation"
  | "replacement"
  | "not_assessed";

export type AssessmentWorkflowStatus =
  | "draft"
  | "submitted"
  | "approved"
  | "rejected"
  | "superseded";

export type MetricState =
  | "calculated"
  | "insufficient_data"
  | "outdated_input"
  | "pending_verification"
  | "not_applicable";

export type ConfidenceTier = "high" | "medium" | "low" | "insufficient";

export interface AssessmentCriterionItem {
  id: string;
  criterion_code: string;
  name: string;
  description: string;
  applicable_facility_type_codes: string[];
  measurement_definition: string;
  data_type: "boolean" | "integer" | "number" | "categorical" | "rating_1_5" | "text" | string;
  unit: string | null;
  assessment_method: string;
  acceptable_values_json: Record<string, unknown>;
  threshold_json: Record<string, unknown>;
  threshold_authority_type: "official_standard" | "gramlens_assessment_rule" | string;
  threshold_source: string | null;
  threshold_publication_date: string | null;
  threshold_applicability: string | null;
  required_evidence: string;
  freshness_max_days: number;
  confidence_requirement: string;
  weight: number | null;
  display_order: number;
}

export interface AssessmentTemplateItem {
  id: string;
  methodology_version_id: string;
  methodology_version_code: string;
  category_id: string | null;
  category_code: string;
  code: string;
  name: string;
  description: string;
  checklist_schema_json: Record<string, unknown>;
  is_system: boolean;
  is_active: boolean;
  criteria: AssessmentCriterionItem[];
}

export interface AssessmentMethodologyVersionItem {
  id: string;
  version_code: string;
  name: string;
  description: string;
  scoring_policy_json: Record<string, unknown>;
  is_active: boolean;
  is_default: boolean;
  created_at: string;
}

export interface PopulationObservationItem {
  id: string;
  geographic_entity_id: string;
  geographic_entity_name: string;
  reference_year: number;
  observation_period: string;
  measurement_definition: string;
  total_population: number | null;
  household_count: number | null;
  school_age_population: number | null;
  healthcare_target_population: number | null;
  drinking_water_households: number | null;
  agricultural_households: number | null;
  age_distribution_json: Record<string, unknown>;
  demand_indicators_json: Record<string, unknown>;
  source_name: string;
  source_type: string;
  collection_date: string | null;
  publication_date: string | null;
  verification_status: string;
  epistemic_classification: EpistemicClassification;
  confidence_level: string;
  is_outdated: boolean;
  age_warning: string | null;
  notes: string | null;
  is_synthetic: boolean;
  created_at: string;
}

export interface FacilityAssessmentItem {
  id: string;
  facility_id: string;
  facility_name: string;
  category_code: string;
  facility_type_name: string;
  geographic_entity_id: string;
  geographic_entity_name: string;
  template_id: string;
  template_code: string;
  methodology_version_code: string;
  version_number: number;
  assessor_user_id: string | null;
  assessment_date: string;
  workflow_status: AssessmentWorkflowStatus;
  verification_status: string;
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
    doc_type: string;
    captured_at?: string | null;
  }>;
  field_remarks: string | null;
  review_notes: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  condition_score: number | null;
  readiness_score: number | null;
  score_breakdown: Record<string, unknown>;
  score_status: string;
  confidence_score: number;
  confidence_tier: ConfidenceTier;
  confidence_breakdown: Record<string, unknown>;
  is_synthetic: boolean;
  created_at: string;
  updated_at: string;
}

export interface CalculatedMetricItem {
  metric_code: string;
  metric_name: string;
  category_code: string;
  facility_id: string | null;
  state: MetricState;
  numeric_value: number | null;
  unit: string;
  formula: string;
  inputs: Record<string, unknown>;
  input_sources: string[];
  reference_dates: Record<string, unknown>;
  methodology_version_code: string;
  confidence_tier: ConfidenceTier;
  limitations: string[];
  calculated_at: string;
}

export interface VillageProfileResponse {
  id: string;
  geographic_entity_id: string;
  village_name: string;
  lgd_code: string | null;
  methodology_version_code: string;
  version_number: number;
  profile_status: string;
  geographic_identity: Record<string, unknown>;
  infrastructure_inventory: Record<string, unknown>;
  service_capacity: Record<string, unknown>;
  infrastructure_assessment: Record<string, unknown>;
  population_profile: Record<string, unknown>;
  data_reliability: Record<string, unknown>;
  calculated_metrics: CalculatedMetricItem[];
  facility_assessments: FacilityAssessmentItem[];
  confidence_score: number;
  confidence_tier: ConfidenceTier;
  data_completeness_pct: number;
  assessed_categories_count: number;
  total_facilities_count: number;
  verified_facilities_count: number;
  is_synthetic: boolean;
  generated_at: string;
}

export interface VillageProfileHistoryItem {
  id: string;
  version_number: number;
  methodology_version_code: string;
  profile_status: string;
  confidence_score: number;
  confidence_tier: ConfidenceTier;
  data_completeness_pct: number;
  total_facilities_count: number;
  verified_facilities_count: number;
  assessed_categories_count: number;
  generated_at: string;
}

export interface RegionalProfileResponse {
  id: string;
  geographic_entity_id: string;
  region_name: string;
  admin_level: string;
  lgd_code: string | null;
  methodology_version_code: string;
  version_number: number;
  total_villages: number;
  assessed_villages: number;
  partially_assessed_villages: number;
  unassessed_villages: number;
  aggregation_method_note: string;
  inventory_summary: Record<string, unknown>;
  condition_distribution: Record<string, number>;
  operational_distribution: Record<string, number>;
  capacity_demand_summary: Record<string, unknown>;
  population_coverage: Record<string, unknown>;
  data_completeness_pct: number;
  confidence_distribution: Record<string, number>;
  is_synthetic: boolean;
  generated_at: string;
}

export interface AssessmentDashboardSummaryResponse {
  total_villages: number;
  assessed_villages: number;
  partially_assessed_villages: number;
  unassessed_villages: number;
  total_assessments: number;
  draft_assessments: number;
  pending_review_assessments: number;
  approved_assessments: number;
  rejected_assessments: number;
  avg_data_completeness_pct: number;
  confidence_distribution: Record<string, number>;
  category_summaries: Array<{
    category_code: string;
    category_name: string;
    assessed_facilities: number;
    avg_condition_score: number | null;
  }>;
  methodology_version_code: string;
}

export interface KhordhaDataSourceStatus {
  source_code: string;
  source_name: string;
  domain: string;
  authority: string;
  availability_status: string;
  publication_vintage: string;
  coverage: string;
  limitations: string;
  imported_record_count: number;
  onboarding_action: string;
}

export interface KhordhaPilotReadinessResponse {
  pilot_district: string;
  pilot_state: string;
  district_lgd_code: string;
  state_lgd_code: string;
  selection_status: string;
  known_cd_blocks: string[];
  approximate_gp_count: number;
  approximate_village_count_range: string;
  database_counts: Record<string, number>;
  readiness_checklist: Array<{ step: string; status: string; detail: string }>;
  data_sources: KhordhaDataSourceStatus[];
  honest_status_note: string;
}

// ---------------------------------------------------------------------------
// Phase 6 — GIS Accessibility & Connectivity Analysis
// ---------------------------------------------------------------------------
export type TravelMode = "walking" | "cycling" | "motorized";
export type SeasonMode = "dry" | "monsoon";
export type AccessibilityState =
  | "calculated"
  | "insufficient_data"
  | "outdated_input"
  | "unverified_network"
  | "disconnected"
  | "not_applicable";

export interface NetworkTopologyReportItem {
  id: string;
  dataset_id: string;
  total_segments: number;
  valid_segments: number;
  rejected_segments: number;
  duplicate_segments: number;
  snapped_endpoints: number;
  junction_count: number;
  connected_components_count: number;
  largest_component_segments: number;
  isolated_segments_count: number;
  connectivity_ratio_pct: number;
  rejections: Array<Record<string, unknown>>;
  notes: string[];
  generated_at: string;
}

export interface RoadNetworkDatasetItem {
  id: string;
  organization_id: string | null;
  region_entity_id: string | null;
  dataset_code: string;
  name: string;
  version_number: number;
  version_label: string;
  source_name: string;
  source_type: string;
  publication_date: string | null;
  license_info: string;
  source_crs: string;
  snap_tolerance_meters: number;
  epistemic_classification: string;
  topology_status: string;
  is_active: boolean;
  is_synthetic: boolean;
  created_at: string;
  latest_topology_report: NetworkTopologyReportItem | null;
}

export interface RoadIngestionResponse {
  dataset: RoadNetworkDatasetItem;
  topology_report: NetworkTopologyReportItem;
}

export interface RoadSegmentItem {
  id: string;
  dataset_id: string;
  external_segment_id: string | null;
  name: string | null;
  road_class: string;
  surface_type: string;
  physical_condition: string;
  width_m: number | null;
  length_m: number;
  one_way: string;
  has_bridge_or_culvert: boolean;
  seasonal_restricted: boolean;
  monsoon_passable: boolean;
  allowed_modes: string[];
  component_id: number;
  source_name: string;
  epistemic_classification: string;
  is_valid_topology: boolean;
}

export interface AccessibilityMethodologyItem {
  id: string;
  version_code: string;
  name: string;
  description: string;
  travel_modes: Record<string, unknown>;
  category_thresholds: Record<string, unknown>;
  e2sfca_config: Record<string, unknown>;
  is_active: boolean;
  is_default: boolean;
  created_at: string;
}

export interface RouteCalculationRequest {
  origin_village_id: string;
  destination_facility_id?: string | null;
  facility_category_code?: string | null;
  dataset_id?: string | null;
  methodology_version_code?: string | null;
  travel_mode: TravelMode;
  season_mode: SeasonMode;
  max_snap_distance_m?: number;
}

export interface RouteCalculationResponse {
  origin_village_id: string;
  origin_village_name: string;
  destination_facility_id: string | null;
  destination_facility_name: string | null;
  facility_category_code: string;
  state: AccessibilityState;
  travel_mode: TravelMode;
  season_mode: SeasonMode;
  straight_line_distance_m: number | null;
  network_distance_m: number | null;
  estimated_travel_time_min: number | null;
  assumed_speed_kmh: number | null;
  origin_snap_distance_m: number | null;
  dest_snap_distance_m: number | null;
  route_available: boolean;
  route_geojson: Record<string, unknown> | null;
  limitations: string[];
  explainability: Record<string, unknown>;
}

export interface AccessibilityRunRequest {
  region_entity_id?: string | null;
  dataset_id?: string | null;
  methodology_version_code?: string | null;
  facility_category_code?: string | null;
  travel_mode: TravelMode;
  season_mode: SeasonMode;
  threshold_minutes?: number | null;
  include_synthetic?: boolean;
  max_snap_distance_m?: number;
}

export interface VillageAccessibilityItem {
  id: string;
  run_id: string;
  village_id: string;
  village_name: string;
  village_lgd_code: string | null;
  facility_category_code: string;
  nearest_facility_id: string | null;
  nearest_facility_name: string | null;
  state: AccessibilityState;
  straight_line_distance_m: number | null;
  network_distance_m: number | null;
  estimated_travel_time_min: number | null;
  assumed_speed_kmh: number | null;
  origin_snap_distance_m: number | null;
  dest_snap_distance_m: number | null;
  route_available: boolean;
  route_geojson: Record<string, unknown> | null;
  e2sfca_score: number | null;
  e2sfca_state: string;
  population_total: number | null;
  population_reference_year: number | null;
  facility_capacity_summary: Record<string, unknown>;
  confidence_score: number;
  confidence_tier: string;
  limitations: string[];
  explainability: Record<string, unknown>;
  calculated_at: string;
}

export interface FacilityServiceAreaItem {
  id: string;
  run_id: string;
  facility_id: string;
  facility_name: string;
  facility_category_code: string;
  travel_mode: TravelMode;
  season_mode: SeasonMode;
  threshold_minutes: number;
  state: AccessibilityState;
  covered_villages_count: number;
  uncovered_villages_count: number;
  disconnected_villages_count: number;
  covered_population: number | null;
  area_sq_km: number | null;
  covered_village_ids: string[];
  service_area_geojson: Record<string, unknown> | null;
  limitations: string[];
  explainability: Record<string, unknown>;
  generated_at: string;
}

export interface AccessibilityRunResponse {
  id: string;
  organization_id: string | null;
  region_entity_id: string | null;
  dataset_id: string | null;
  methodology_version_code: string;
  travel_mode: TravelMode;
  season_mode: SeasonMode;
  facility_category_code: string | null;
  threshold_minutes: number | null;
  status: string;
  summary: Record<string, number | null>;
  is_synthetic: boolean;
  created_at: string;
  village_results: VillageAccessibilityItem[];
  service_areas: FacilityServiceAreaItem[];
}

export interface AccessibilityDashboardSummaryResponse {
  routing_engine_selected: string;
  routing_engine_rationale: string;
  total_road_datasets: number;
  total_road_segments: number;
  validated_network_datasets: number;
  total_analysis_runs: number;
  villages_evaluated: number;
  villages_reachable_within_threshold: number;
  villages_disconnected: number;
  villages_insufficient_or_outdated: number;
  facilities_analyzed: number;
  service_areas_generated: number;
  documented_population_total: number | null;
  documented_population_covered: number | null;
  latest_run_id: string | null;
  methodology_version_code: string;
  notes: string[];
}

// =========================================================================
// Phase 7 — Infrastructure Gap Detection & Intelligence Engine
// =========================================================================

export type FindingStatus =
  | "confirmed_gap"
  | "suspected_gap"
  | "insufficient_data"
  | "not_assessed"
  | "no_identified_gap";

export type GapType =
  | "missing_facility"
  | "non_operational_facility"
  | "poor_condition"
  | "insufficient_capacity"
  | "insufficient_coverage"
  | "accessibility_deficiency"
  | "multi_factor_deficit"
  | "none";

export type SeverityBand = "critical" | "high" | "moderate" | "low" | "none" | "undetermined";

export interface GapMethodologyItem {
  id: string;
  version_code: string;
  name: string;
  description: string;
  terrain_profile: string;
  category_norms_json: Record<string, Record<string, unknown>>;
  severity_weights_json: Record<string, number>;
  is_active: boolean;
  is_default: boolean;
  created_at: string;
}

export interface GapMethodologyCreateRequest {
  version_code: string;
  name: string;
  description?: string;
  terrain_profile?: "plain" | "hilly_tribal" | "coastal" | "custom";
  base_version_code?: string;
  category_norms_override?: Record<string, Record<string, unknown>>;
  severity_weights_override?: Record<string, number>;
  is_default?: boolean;
}

export interface GapRunRequest {
  region_entity_id?: string | null;
  methodology_version_code?: string | null;
  accessibility_run_id?: string | null;
  facility_category_code?: string | null;
  include_synthetic?: boolean;
}

export interface VillageGapItem {
  id: string;
  run_id: string;
  village_id: string;
  village_name: string;
  village_lgd_code: string | null;
  category_id: string;
  facility_category_code: string;
  facility_category_name: string;
  primary_facility_id: string | null;
  primary_facility_name: string | null;
  finding_status: FindingStatus;
  gap_type: GapType;
  triggered_dimensions: string[];
  severity_score: number | null;
  severity_band: SeverityBand;
  population_total: number | null;
  population_reference_year: number | null;
  demand_value: number | null;
  supply_value: number | null;
  deficit_value: number | null;
  travel_time_minutes: number | null;
  network_distance_m: number | null;
  e2sfca_score: number | null;
  facility_condition_score: number | null;
  confidence_score: number;
  confidence_tier: string;
  classification_reason: string;
  missing_or_outdated_inputs: string[];
  norm_used: Record<string, unknown>;
  explainability: Record<string, unknown>;
  is_synthetic: boolean;
  detected_at: string;
}

export interface RegionalGapSummaryItem {
  id: string;
  run_id: string;
  region_entity_id: string;
  region_name: string;
  region_lgd_code: string | null;
  admin_level: string;
  total_villages_count: number;
  confirmed_gap_evaluations: number;
  suspected_gap_evaluations: number;
  insufficient_data_evaluations: number;
  not_assessed_evaluations: number;
  no_gap_evaluations: number;
  affected_villages_count: number;
  villages_with_incomplete_data_count: number;
  avg_severity_score: number | null;
  max_severity_score: number | null;
  affected_population_confirmed_or_suspected: number | null;
  villages_missing_population_count: number;
  data_completeness_pct: number;
  category_breakdown: Record<string, Record<string, number>>;
  limitations: string[];
  is_synthetic: boolean;
  generated_at: string;
}

export interface GapRunSummaryResponse {
  id: string;
  organization_id: string | null;
  region_entity_id: string | null;
  methodology_version_code: string;
  terrain_profile: string;
  accessibility_run_id: string | null;
  facility_category_code: string | null;
  status: string;
  summary: Record<string, unknown>;
  is_synthetic: boolean;
  created_at: string;
}

export interface GapRunDetailResponse extends GapRunSummaryResponse {
  village_gaps: VillageGapItem[];
  regional_summaries: RegionalGapSummaryItem[];
}

export interface PaginatedVillageGapsResponse {
  items: VillageGapItem[];
  total: number;
  page: number;
  page_size: number;
  has_next: boolean;
}

export interface GapDashboardSummaryResponse {
  total_runs: number;
  active_methodology_version: string | null;
  active_terrain_profile: string | null;
  latest_run: GapRunSummaryResponse | null;
  epistemic_counts: Record<string, number>;
  gap_type_counts: Record<string, number>;
  severity_band_counts: Record<string, number>;
  khordha_status: Record<string, unknown>;
}

// ---------------------------------------------------------------------------
// Phase 8: Development Recommendations & Impact Simulation
// ---------------------------------------------------------------------------
export type RecommendationEligibilityStatus =
  | "confirmed_need"
  | "suspected_need"
  | "insufficient_evidence"
  | "not_eligible"
  | "no_intervention_identified";

export type InterventionCategory =
  | "new_construction"
  | "facility_expansion"
  | "facility_rehabilitation"
  | "operational_restoration"
  | "capacity_enhancement"
  | "coverage_improvement"
  | "accessibility_improvement"
  | "other_intervention";

export type CostStatus = "estimated" | "user_configured" | "insufficient_data";

export interface RecommendationMethodologyItem {
  id: string;
  version_code: string;
  name: string;
  description: string;
  priority_weights_json: Record<string, unknown>;
  intervention_rules_json: Record<string, unknown>;
  cost_norms_json: Record<string, unknown>;
  is_active: boolean;
  is_default: boolean;
  created_at: string;
}

export interface RecommendationRunSummaryResponse {
  id: string;
  organization_id: string | null;
  region_entity_id: string | null;
  region_name: string | null;
  gap_run_id: string;
  methodology_version_code: string;
  facility_category_code: string | null;
  status: string;
  summary_json: Record<string, unknown>;
  is_synthetic: boolean;
  created_at: string;
}

export interface DevelopmentRecommendationItem {
  id: string;
  run_id: string;
  source_gap_id: string;
  village_id: string;
  village_name: string;
  village_lgd_code: string | null;
  category_id: string;
  facility_category_code: string;
  facility_category_name: string;
  target_facility_id: string | null;
  target_facility_name: string | null;
  eligibility_status: RecommendationEligibilityStatus;
  intervention_category: InterventionCategory;
  intervention_title: string;
  mutual_exclusion_group_key: string;
  priority_score: number | null;
  priority_rank: number | null;
  priority_band: string;
  expected_beneficiaries: number | null;
  target_capacity_delta: number | null;
  capacity_unit: string | null;
  estimated_travel_time_gain_min: number | null;
  indicative_cost_inr: number | null;
  cost_status: CostStatus;
  cost_breakdown_json: Record<string, unknown>;
  proposed_lon: number | null;
  proposed_lat: number | null;
  is_proposed_simulated: boolean;
  confidence_score: number;
  confidence_tier: string;
  rationale_summary: string;
  traceability_json: Record<string, unknown>;
  is_synthetic: boolean;
  created_at: string;
}

export interface RecommendationRunDetailResponse {
  run: RecommendationRunSummaryResponse;
  recommendations: DevelopmentRecommendationItem[];
}

export interface PaginatedRecommendationsResponse {
  items: DevelopmentRecommendationItem[];
  total: number;
  page: number;
  page_size: number;
  has_next: boolean;
}

export interface SimulationAssumptionsInput {
  demand_growth_pct: number;
  adoption_factor: number;
  capacity_utilization_factor: number;
  travel_speed_factor: number;
  sensitivity_variance_pct: number;
}

export interface SimulationScenarioSummaryResponse {
  id: string;
  organization_id: string | null;
  recommendation_run_id: string;
  baseline_gap_run_id: string;
  name: string;
  description: string;
  assumptions_json: Record<string, unknown>;
  is_simulated: boolean;
  status: string;
  summary_json: Record<string, unknown>;
  is_synthetic: boolean;
  created_at: string;
}

export interface SimulationVillageOutcomeItem {
  id: string;
  village_id: string;
  village_name: string;
  facility_category_code: string;
  baseline_gap_status: string;
  simulated_gap_status: string;
  baseline_severity_score: number | null;
  simulated_severity_score: number | null;
  severity_delta: number | null;
  baseline_travel_time_min: number | null;
  simulated_travel_time_min: number | null;
  travel_time_delta_min: number | null;
  baseline_capacity: number | null;
  simulated_capacity: number | null;
  capacity_delta: number | null;
  baseline_unmet_demand: number | null;
  simulated_unmet_demand: number | null;
  unmet_demand_delta: number | null;
  population_newly_served: number | null;
  coverage_delta_pct: number | null;
  sensitivity_low_pct: number | null;
  sensitivity_high_pct: number | null;
  explainability_json: Record<string, unknown>;
  is_simulated: boolean;
  is_synthetic: boolean;
}

export interface SimulationScenarioDetailResponse {
  scenario: SimulationScenarioSummaryResponse;
  selected_recommendations: DevelopmentRecommendationItem[];
  village_outcomes: SimulationVillageOutcomeItem[];
}

export interface ScenarioComparisonVillageDiff {
  village_id: string;
  village_name: string;
  facility_category_code: string;
  scenario_a_status: string | null;
  scenario_b_status: string | null;
  scenario_a_pop_served: number | null;
  scenario_b_pop_served: number | null;
  scenario_a_severity_delta: number | null;
  scenario_b_severity_delta: number | null;
  scenario_a_travel_time_delta_min: number | null;
  scenario_b_travel_time_delta_min: number | null;
}

export interface ScenarioComparisonResponse {
  scenario_a: SimulationScenarioSummaryResponse;
  scenario_b: SimulationScenarioSummaryResponse;
  comparison_metrics: Record<string, unknown>;
  village_diffs: ScenarioComparisonVillageDiff[];
  is_simulated: boolean;
  explicit_disclaimer: string;
}

export interface RecommendationDashboardSummaryResponse {
  total_recommendation_runs: number;
  total_simulation_scenarios: number;
  latest_run: RecommendationRunSummaryResponse | null;
  eligibility_counts: Record<string, number>;
  intervention_category_counts: Record<string, number>;
  cost_status_counts: Record<string, number>;
  latest_scenarios: SimulationScenarioSummaryResponse[];
  methodologies: RecommendationMethodologyItem[];
  khordha_pilot_ready: boolean;
  khordha_status_note: string;
}
