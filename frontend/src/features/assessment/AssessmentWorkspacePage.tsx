import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  FileCheck2,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { IntelligenceBadge } from "@/components/shared/IntelligenceBadge";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { toast } from "@/hooks/useToast";
import { formatUtcTimestamp } from "@/lib/utils";
import { ApiClientError } from "@/services/apiClient";
import { assessmentService } from "@/services/assessmentService";
import { infraService } from "@/services/infraService";
import type {
  AssessmentCriterionItem,
  AssessmentWorkflowStatus,
  ConfidenceTier,
  FacilityAssessmentItem,
  FunctionalCondition,
  MaintenanceRequirement,
  OperationalReadiness,
  StructuralCondition,
} from "@/types/api";

type AssessmentTab = "dashboard" | "assessments" | "methodology";

function workflowBadgeClass(status: AssessmentWorkflowStatus): string {
  switch (status) {
    case "approved":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "submitted":
      return "border-sky-200 bg-sky-50 text-sky-800";
    case "rejected":
      return "border-rose-200 bg-rose-50 text-rose-800";
    case "superseded":
      return "border-slate-200 bg-slate-100 text-slate-600";
    default:
      return "border-amber-200 bg-amber-50 text-amber-800";
  }
}

function confidenceBadgeClass(tier: ConfidenceTier): string {
  switch (tier) {
    case "high":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "medium":
      return "border-sky-200 bg-sky-50 text-sky-800";
    case "low":
      return "border-amber-200 bg-amber-50 text-amber-800";
    default:
      return "border-slate-200 bg-slate-100 text-slate-700";
  }
}

export function AssessmentWorkspacePage() {
  const { user, hasPermission } = useAuth();
  const queryClient = useQueryClient();

  const canCreate = hasPermission("assessment:create");
  const canApprove = hasPermission("assessment:approve");
  const canManageMethodology = hasPermission("assessment:methodology:manage");

  const [activeTab, setActiveTab] = React.useState<AssessmentTab>("dashboard");
  const [includeSynthetic, setIncludeSynthetic] = React.useState<boolean>(true);
  const [workflowFilter, setWorkflowFilter] = React.useState<string>("");
  const [facilityFilter, setFacilityFilter] = React.useState<string>("");
  const [expandedId, setExpandedId] = React.useState<string | null>(null);
  const [reviewNotes, setReviewNotes] = React.useState<Record<string, string>>({});

  // Create assessment form state
  const [showCreateForm, setShowCreateForm] = React.useState<boolean>(false);
  const [selectedFacilityId, setSelectedFacilityId] = React.useState<string>("");
  const [structuralCondition, setStructuralCondition] =
    React.useState<StructuralCondition>("good");
  const [functionalCondition, setFunctionalCondition] =
    React.useState<FunctionalCondition>("fully_functional");
  const [operationalReadiness, setOperationalReadiness] =
    React.useState<OperationalReadiness>("ready");
  const [maintenanceRequirement, setMaintenanceRequirement] =
    React.useState<MaintenanceRequirement>("routine");
  const [deficienciesInput, setDeficienciesInput] = React.useState<string>("");
  const [criticalDefectsInput, setCriticalDefectsInput] = React.useState<string>("");
  const [observations, setObservations] = React.useState<Record<string, string>>({});
  const [evidenceLabel, setEvidenceLabel] = React.useState<string>("");
  const [evidenceRef, setEvidenceRef] = React.useState<string>("");
  const [evidenceDocType, setEvidenceDocType] = React.useState<
    "photo" | "survey_form" | "official_extract" | "lab_report" | "other"
  >("survey_form");
  const [fieldRemarks, setFieldRemarks] = React.useState<string>("");
  const [submitImmediately, setSubmitImmediately] = React.useState<boolean>(false);
  const [submittingForm, setSubmittingForm] = React.useState<boolean>(false);

  // Methodology tab state
  const [selectedVersionCode, setSelectedVersionCode] = React.useState<string>("v1.0-phase5");
  const [newVersionCode, setNewVersionCode] = React.useState<string>("");
  const [newVersionName, setNewVersionName] = React.useState<string>("");
  const [newVersionDesc, setNewVersionDesc] = React.useState<string>("");
  const [critTemplateId, setCritTemplateId] = React.useState<string>("");
  const [critCode, setCritCode] = React.useState<string>("");
  const [critName, setCritName] = React.useState<string>("");
  const [critDesc, setCritDesc] = React.useState<string>("");
  const [critDataType, setCritDataType] = React.useState<string>("rating_1_5");
  const [critUnit, setCritUnit] = React.useState<string>("");
  const [critAuthority, setCritAuthority] = React.useState<
    "official_standard" | "gramlens_assessment_rule"
  >("gramlens_assessment_rule");
  const [critSource, setCritSource] = React.useState<string>("");
  const [critWeight, setCritWeight] = React.useState<string>("0.2");

  const dashboardQuery = useQuery({
    queryKey: ["assessment", "dashboard", includeSynthetic],
    queryFn: () => assessmentService.getDashboardSummary(includeSynthetic),
  });

  const versionsQuery = useQuery({
    queryKey: ["assessment", "versions"],
    queryFn: () => assessmentService.listMethodologyVersions(),
  });

  const templatesQuery = useQuery({
    queryKey: ["assessment", "templates", selectedVersionCode],
    queryFn: () => assessmentService.listTemplates(selectedVersionCode),
  });

  const facilitiesQuery = useQuery({
    queryKey: ["assessment", "facilities-lookup", includeSynthetic],
    queryFn: () => infraService.listFacilities({ includeSynthetic, pageSize: 100 }),
  });

  const assessmentsQuery = useQuery({
    queryKey: [
      "assessment",
      "list",
      includeSynthetic,
      workflowFilter,
      facilityFilter,
    ],
    queryFn: () =>
      assessmentService.listAssessments({
        includeSynthetic,
        workflowStatus: workflowFilter || undefined,
        facilityId: facilityFilter || undefined,
        pageSize: 50,
      }),
  });

  const facilities = React.useMemo(() => facilitiesQuery.data?.items ?? [], [facilitiesQuery.data]);
  const templates = React.useMemo(() => templatesQuery.data ?? [], [templatesQuery.data]);
  const versions = versionsQuery.data ?? [];

  React.useEffect(() => {
    if (!selectedFacilityId && facilities.length > 0) {
      setSelectedFacilityId(facilities[0].id);
    }
  }, [facilities, selectedFacilityId]);

  React.useEffect(() => {
    if (!critTemplateId && templates.length > 0) {
      setCritTemplateId(templates[0].id);
    }
  }, [templates, critTemplateId]);

  const selectedFacility = React.useMemo(
    () => facilities.find((f) => f.id === selectedFacilityId) ?? null,
    [facilities, selectedFacilityId]
  );

  const selectedTemplate = React.useMemo(
    () =>
      selectedFacility
        ? (templates.find((t) => t.category_code === selectedFacility.category_code) ?? null)
        : null,
    [selectedFacility, templates]
  );

  React.useEffect(() => {
    setObservations({});
  }, [selectedFacilityId]);

  const invalidateAll = async () => {
    await queryClient.invalidateQueries({ queryKey: ["assessment"] });
  };

  const parseObservationValue = (
    criterion: AssessmentCriterionItem,
    raw: string
  ): unknown => {
    const trimmed = raw.trim();
    if (trimmed === "") return undefined;
    if (criterion.data_type === "boolean") {
      return trimmed === "true";
    }
    if (criterion.data_type === "rating_1_5" || criterion.data_type === "integer") {
      const parsed = Number.parseInt(trimmed, 10);
      return Number.isNaN(parsed) ? undefined : parsed;
    }
    if (criterion.data_type === "number") {
      const parsed = Number.parseFloat(trimmed);
      return Number.isNaN(parsed) ? undefined : parsed;
    }
    return trimmed;
  };

  const handleCreateAssessment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFacilityId) {
      toast({
        title: "Select a facility",
        description: "Choose a target facility from the registry first.",
        variant: "destructive",
      });
      return;
    }
    setSubmittingForm(true);
    try {
      const parsedObs: Record<string, unknown> = {};
      for (const criterion of selectedTemplate?.criteria ?? []) {
        const raw = observations[criterion.criterion_code];
        if (raw !== undefined && raw.trim() !== "") {
          const val = parseObservationValue(criterion, raw);
          if (val !== undefined) {
            parsedObs[criterion.criterion_code] = val;
          }
        }
      }

      const deficiencies = deficienciesInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const criticalDefects = criticalDefectsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const evidenceRefs =
        evidenceLabel.trim() && evidenceRef.trim()
          ? [
              {
                label: evidenceLabel.trim(),
                url_or_ref: evidenceRef.trim(),
                doc_type: evidenceDocType,
              },
            ]
          : [];

      const created = await assessmentService.createAssessment({
        facility_id: selectedFacilityId,
        template_id: selectedTemplate?.id ?? null,
        methodology_version_code: selectedVersionCode,
        structural_condition: structuralCondition,
        functional_condition: functionalCondition,
        operational_readiness: operationalReadiness,
        maintenance_requirement: maintenanceRequirement,
        deficiencies,
        critical_defects: criticalDefects,
        observations: parsedObs,
        evidence_refs: evidenceRefs,
        field_remarks: fieldRemarks.trim() || null,
        submit_immediately: submitImmediately,
      });

      toast({
        title: submitImmediately ? "Assessment created and submitted" : "Draft assessment saved",
        description: `${created.facility_name} (v${created.version_number}) — confidence ${created.confidence_tier}`,
        variant: "success",
      });
      setDeficienciesInput("");
      setCriticalDefectsInput("");
      setFieldRemarks("");
      setEvidenceLabel("");
      setEvidenceRef("");
      setObservations({});
      setShowCreateForm(false);
      await invalidateAll();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to save assessment.";
      toast({ title: "Assessment save failed", description: msg, variant: "destructive" });
    } finally {
      setSubmittingForm(false);
    }
  };

  const handleSubmitDraft = async (fa: FacilityAssessmentItem) => {
    try {
      await assessmentService.submitAssessment(fa.id);
      toast({
        title: "Submitted for maker-checker review",
        description: `${fa.facility_name} v${fa.version_number} is awaiting independent approval.`,
        variant: "success",
      });
      await invalidateAll();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Submit failed.";
      toast({ title: "Submit failed", description: msg, variant: "destructive" });
    }
  };

  const handleReview = async (
    fa: FacilityAssessmentItem,
    decision: "approved" | "rejected"
  ) => {
    try {
      const notes = reviewNotes[fa.id]?.trim() || null;
      await assessmentService.reviewAssessment(fa.id, { decision, review_notes: notes });
      toast({
        title: `Assessment ${decision}`,
        description: `${fa.facility_name} v${fa.version_number} marked ${decision}.`,
        variant: decision === "approved" ? "success" : "warning",
      });
      await invalidateAll();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Review request failed.";
      toast({ title: "Review blocked", description: msg, variant: "destructive" });
    }
  };

  const handleCreateVersion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newVersionCode.trim() || !newVersionName.trim()) return;
    try {
      await assessmentService.createMethodologyVersion({
        version_code: newVersionCode.trim(),
        name: newVersionName.trim(),
        description: newVersionDesc.trim(),
        clone_from_version_code: selectedVersionCode,
        make_default: false,
      });
      toast({
        title: "Methodology version created",
        description: `Cloned templates from ${selectedVersionCode} to ${newVersionCode.trim()}.`,
        variant: "success",
      });
      setSelectedVersionCode(newVersionCode.trim());
      setNewVersionCode("");
      setNewVersionName("");
      setNewVersionDesc("");
      await invalidateAll();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Could not create version.";
      toast({ title: "Methodology error", description: msg, variant: "destructive" });
    }
  };

  const handleAddCriterion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!critTemplateId || !critCode.trim() || !critName.trim()) return;
    try {
      const parsedWeight = Number.parseFloat(critWeight);
      await assessmentService.addTemplateCriterion(critTemplateId, {
        criterion_code: critCode.trim(),
        name: critName.trim(),
        description: critDesc.trim(),
        data_type: critDataType,
        unit: critUnit.trim() || null,
        threshold_authority_type: critAuthority,
        threshold_source: critSource.trim() || null,
        weight: Number.isNaN(parsedWeight) ? 0.2 : parsedWeight,
      });
      toast({
        title: "Criterion added",
        description: `${critCode.trim()} added to selected template.`,
        variant: "success",
      });
      setCritCode("");
      setCritName("");
      setCritDesc("");
      setCritUnit("");
      setCritSource("");
      await invalidateAll();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to add criterion.";
      toast({ title: "Add criterion failed", description: msg, variant: "destructive" });
    }
  };

  const renderCriterionInput = (c: AssessmentCriterionItem) => {
    const val = observations[c.criterion_code] ?? "";
    const updateVal = (next: string) =>
      setObservations((prev) => ({ ...prev, [c.criterion_code]: next }));

    if (c.data_type === "boolean") {
      return (
        <select
          aria-label={c.name}
          value={val}
          onChange={(e) => updateVal(e.target.value)}
          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
        >
          <option value="">Not Observed</option>
          <option value="true">Yes / Meets Requirement</option>
          <option value="false">No / Deficient</option>
        </select>
      );
    }

    if (c.data_type === "rating_1_5") {
      return (
        <select
          aria-label={c.name}
          value={val}
          onChange={(e) => updateVal(e.target.value)}
          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
        >
          <option value="">Not Observed</option>
          <option value="5">5 — Excellent</option>
          <option value="4">4 — Good</option>
          <option value="3">3 — Fair / Acceptable</option>
          <option value="2">2 — Poor</option>
          <option value="1">1 — Critical / Unsafe</option>
        </select>
      );
    }

    if (c.data_type === "categorical" && Array.isArray(c.acceptable_values_json.allowed)) {
      const choices = c.acceptable_values_json.allowed as string[];
      return (
        <select
          aria-label={c.name}
          value={val}
          onChange={(e) => updateVal(e.target.value)}
          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
        >
          <option value="">Not Observed</option>
          {choices.map((ch) => (
            <option key={ch} value={ch}>
              {ch}
            </option>
          ))}
        </select>
      );
    }

    if (c.data_type === "integer" || c.data_type === "number") {
      return (
        <Input
          aria-label={c.name}
          type="number"
          step={c.data_type === "integer" ? "1" : "any"}
          placeholder={c.unit ? `Value (${c.unit})` : "Numeric observation"}
          value={val}
          onChange={(e) => updateVal(e.target.value)}
        />
      );
    }

    return (
      <Input
        aria-label={c.name}
        type="text"
        placeholder="Observation note"
        value={val}
        onChange={(e) => updateVal(e.target.value)}
      />
    );
  };

  return (
    <div className="gl-page space-y-6">
      <Card>
        <CardHeader className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <IntelligenceBadge level="village" />
              <Badge>Phase 5 Active</Badge>
              <Badge variant="success">Pilot: Khordha, Odisha — Real Data Active</Badge>
            </div>
            <CardTitle className="mt-2.5 flex items-center gap-2 text-xl">
              <ClipboardCheck className="h-5 w-5 text-primary" />
              Infrastructure Assessment Workspace
            </CardTitle>
            <CardDescription className="mt-1 max-w-3xl">
              Inspect facility physical condition, operational readiness, category checklists, and
              maker-checker verification under versioned assessment methodologies.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-2 rounded-md border border-border bg-muted/40 px-2.5 py-1.5 text-xs">
              <input
                type="checkbox"
                checked={includeSynthetic}
                onChange={(e) => setIncludeSynthetic(e.target.checked)}
              />
              Include Synthetic Fixtures
            </label>
            <Button variant="outline" size="sm" asChild>
              <Link to="/app/villages">Village Profiles</Link>
            </Button>
            {canCreate ? (
              <Button
                size="sm"
                onClick={() => {
                  setActiveTab("assessments");
                  setShowCreateForm((prev) => !prev);
                }}
              >
                <Plus className="h-4 w-4" />
                {showCreateForm ? "Close Form" : "New Assessment"}
              </Button>
            ) : null}
          </div>
        </CardHeader>
      </Card>

      {/* Tabs */}
      <div role="tablist" aria-label="Assessment workspace sections" className="flex flex-wrap gap-2">
        {(
          [
            { key: "dashboard", label: "Assessment Dashboard" },
            { key: "assessments", label: "Facility Assessments & Checklists" },
            { key: "methodology", label: "Methodology & Templates" },
          ] as const
        ).map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`rounded-md border px-3.5 py-2 text-sm font-medium transition-colors ${
              activeTab === tab.key
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-card text-muted-foreground hover:bg-accent hover:text-foreground"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab 1: Dashboard */}
      {activeTab === "dashboard" ? (
        dashboardQuery.isLoading ? (
          <LoadingState rows={4} />
        ) : dashboardQuery.isError ? (
          <ErrorState
            title="Could not load assessment dashboard"
            message={
              dashboardQuery.error instanceof ApiClientError
                ? dashboardQuery.error.message
                : "Backend assessment summary unavailable."
            }
            onRetry={() => void dashboardQuery.refetch()}
          />
        ) : dashboardQuery.data ? (
          <div className="space-y-6">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Tracked Villages</CardDescription>
                  <CardTitle className="tabular-nums-mono text-2xl">
                    {dashboardQuery.data.total_villages}
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  Assessed: {dashboardQuery.data.assessed_villages} • Partial:{" "}
                  {dashboardQuery.data.partially_assessed_villages} • Unassessed:{" "}
                  {dashboardQuery.data.unassessed_villages}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Facility Assessments</CardDescription>
                  <CardTitle className="tabular-nums-mono text-2xl">
                    {dashboardQuery.data.total_assessments}
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  Approved: {dashboardQuery.data.approved_assessments} • Pending Review:{" "}
                  {dashboardQuery.data.pending_review_assessments}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Avg. Village Data Completeness</CardDescription>
                  <CardTitle className="tabular-nums-mono text-2xl">
                    {dashboardQuery.data.avg_data_completeness_pct.toFixed(1)}%
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  Methodology: {dashboardQuery.data.methodology_version_code}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Confidence Distribution</CardDescription>
                  <CardTitle className="text-base">Assessed Profile Reliability</CardTitle>
                </CardHeader>
                <CardContent className="flex flex-wrap gap-1.5 text-xs">
                  {Object.entries(dashboardQuery.data.confidence_distribution).map(([k, v]) => (
                    <Badge key={k} variant="outline" className="tabular-nums-mono">
                      {k}: {v}
                    </Badge>
                  ))}
                </CardContent>
              </Card>
            </div>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Category Condition Summary</CardTitle>
                <CardDescription>
                  Facility counts assessed per infrastructure category and observed average condition
                  score (null where unassessed rather than assuming zero).
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                  {dashboardQuery.data.category_summaries.map((cat) => (
                    <div
                      key={cat.category_code}
                      className="rounded-lg border border-border bg-muted/20 p-3"
                    >
                      <div className="text-xs font-medium text-muted-foreground">
                        {cat.category_name}
                      </div>
                      <div className="mt-1 flex items-baseline justify-between">
                        <span className="tabular-nums-mono text-lg font-semibold">
                          {cat.assessed_facilities}
                        </span>
                        <span className="tabular-nums-mono text-xs text-muted-foreground">
                          {cat.avg_condition_score !== null
                            ? `${cat.avg_condition_score.toFixed(1)} / 100`
                            : "Not scored"}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </div>
        ) : null
      ) : null}

      {/* Tab 2: Facility Assessments */}
      {activeTab === "assessments" ? (
        <div className="space-y-6">
          {showCreateForm && canCreate ? (
            <Card className="border-primary/40">
              <CardHeader>
                <CardTitle className="text-base">Record Facility Condition &amp; Readiness Assessment</CardTitle>
                <CardDescription>
                  Missing checklist criteria remain omitted from scores and reduce epistemic
                  confidence transparently instead of defaulting to zero.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {facilities.length === 0 ? (
                  <EmptyState
                    icon={ClipboardCheck}
                    title="No facilities available to assess"
                    description="Register or import facilities in the Infrastructure Registry before creating condition assessments."
                    action={
                      <Button size="sm" asChild>
                        <Link to="/app/infrastructure">Open Infrastructure Registry</Link>
                      </Button>
                    }
                  />
                ) : (
                  <form onSubmit={handleCreateAssessment} className="space-y-5">
                    <div className="grid gap-4 md:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs font-medium">Target Facility</label>
                        <select
                          aria-label="Target Facility"
                          value={selectedFacilityId}
                          onChange={(e) => setSelectedFacilityId(e.target.value)}
                          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                        >
                          {facilities.map((f) => (
                            <option key={f.id} value={f.id}>
                              {f.facility_name} ({f.category_name} — {f.geographic_entity.official_name})
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="rounded-md border border-border bg-muted/30 p-3 text-xs">
                        <div className="font-medium text-foreground">
                          Matched Template: {selectedTemplate?.name ?? "Loading..."}
                        </div>
                        <div className="mt-0.5 text-muted-foreground">
                          Code: <code>{selectedTemplate?.code ?? "—"}</code> • Criteria:{" "}
                          {selectedTemplate?.criteria.length ?? 0}
                        </div>
                      </div>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                      <div>
                        <label className="mb-1 block text-xs font-medium">Structural Condition</label>
                        <select
                          aria-label="Structural Condition"
                          value={structuralCondition}
                          onChange={(e) =>
                            setStructuralCondition(e.target.value as StructuralCondition)
                          }
                          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                        >
                          <option value="excellent">Excellent</option>
                          <option value="good">Good</option>
                          <option value="fair">Fair</option>
                          <option value="poor">Poor</option>
                          <option value="critical">Critical</option>
                          <option value="not_assessed">Not Assessed</option>
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium">Functional Condition</label>
                        <select
                          aria-label="Functional Condition"
                          value={functionalCondition}
                          onChange={(e) =>
                            setFunctionalCondition(e.target.value as FunctionalCondition)
                          }
                          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                        >
                          <option value="fully_functional">Fully Functional</option>
                          <option value="partially_functional">Partially Functional</option>
                          <option value="non_functional">Non-Functional</option>
                          <option value="not_assessed">Not Assessed</option>
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium">Operational Readiness</label>
                        <select
                          aria-label="Operational Readiness"
                          value={operationalReadiness}
                          onChange={(e) =>
                            setOperationalReadiness(e.target.value as OperationalReadiness)
                          }
                          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                        >
                          <option value="ready">Ready</option>
                          <option value="partially_ready">Partially Ready</option>
                          <option value="not_ready">Not Ready</option>
                          <option value="not_assessed">Not Assessed</option>
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium">
                          Maintenance Requirement
                        </label>
                        <select
                          aria-label="Maintenance Requirement"
                          value={maintenanceRequirement}
                          onChange={(e) =>
                            setMaintenanceRequirement(e.target.value as MaintenanceRequirement)
                          }
                          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                        >
                          <option value="none">None</option>
                          <option value="routine">Routine</option>
                          <option value="major_repair">Major Repair</option>
                          <option value="rehabilitation">Rehabilitation</option>
                          <option value="replacement">Replacement</option>
                          <option value="not_assessed">Not Assessed</option>
                        </select>
                      </div>
                    </div>

                    {/* Dynamic Category Checklist */}
                    {selectedTemplate && selectedTemplate.criteria.length > 0 ? (
                      <div className="space-y-3 rounded-lg border border-border p-4">
                        <div className="flex items-center justify-between">
                          <h3 className="text-sm font-semibold">
                            Category Checklist Observations ({selectedTemplate.criteria.length}{" "}
                            criteria)
                          </h3>
                          <span className="text-xs text-muted-foreground">
                            Leave blank if not observed in the field
                          </span>
                        </div>
                        <div className="grid gap-4 md:grid-cols-2">
                          {selectedTemplate.criteria.map((criterion) => (
                            <div
                              key={criterion.id}
                              className="space-y-1.5 rounded-md border border-border/70 bg-muted/20 p-3"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <label className="text-xs font-medium">{criterion.name}</label>
                                <Badge
                                  variant="outline"
                                  className={
                                    criterion.threshold_authority_type === "official_standard"
                                      ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                      : "border-slate-200 bg-slate-100 text-slate-700"
                                  }
                                >
                                  {criterion.threshold_authority_type === "official_standard"
                                    ? "Official Standard"
                                    : "GramLens Rule"}
                                </Badge>
                              </div>
                              <p className="text-[11px] text-muted-foreground">
                                {criterion.description}
                                {criterion.threshold_source
                                  ? ` — Source: ${criterion.threshold_source}`
                                  : ""}
                              </p>
                              {renderCriterionInput(criterion)}
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : null}

                    <div className="grid gap-4 md:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs font-medium">
                          Deficiencies (comma-separated)
                        </label>
                        <Input
                          placeholder="e.g., leaking roof, broken boundary gate"
                          value={deficienciesInput}
                          onChange={(e) => setDeficienciesInput(e.target.value)}
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium">
                          Critical Defects (comma-separated)
                        </label>
                        <Input
                          placeholder="e.g., unsafe wiring, contaminated supply"
                          value={criticalDefectsInput}
                          onChange={(e) => setCriticalDefectsInput(e.target.value)}
                        />
                      </div>
                    </div>

                    <div className="grid gap-4 md:grid-cols-3">
                      <div>
                        <label className="mb-1 block text-xs font-medium">Evidence Label</label>
                        <Input
                          placeholder="Field photo / Survey sheet"
                          value={evidenceLabel}
                          onChange={(e) => setEvidenceLabel(e.target.value)}
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium">
                          Evidence URL or Reference
                        </label>
                        <Input
                          placeholder="ref://inspection-2026-01"
                          value={evidenceRef}
                          onChange={(e) => setEvidenceRef(e.target.value)}
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium">Evidence Type</label>
                        <select
                          aria-label="Evidence Type"
                          value={evidenceDocType}
                          onChange={(e) =>
                            setEvidenceDocType(
                              e.target.value as
                                | "photo"
                                | "survey_form"
                                | "official_extract"
                                | "lab_report"
                                | "other"
                            )
                          }
                          className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                        >
                          <option value="survey_form">Survey Form</option>
                          <option value="photo">Photo</option>
                          <option value="official_extract">Official Extract</option>
                          <option value="lab_report">Lab Report</option>
                          <option value="other">Other</option>
                        </select>
                      </div>
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-medium">Field Remarks</label>
                      <Input
                        placeholder="Inspector remarks, operational constraints, or verification notes"
                        value={fieldRemarks}
                        onChange={(e) => setFieldRemarks(e.target.value)}
                      />
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <label className="flex items-center gap-2 text-xs">
                        <input
                          type="checkbox"
                          checked={submitImmediately}
                          onChange={(e) => setSubmitImmediately(e.target.checked)}
                        />
                        Submit immediately for independent review
                      </label>
                      <Button type="submit" disabled={submittingForm}>
                        <FileCheck2 className="h-4 w-4" />
                        {submittingForm
                          ? "Saving..."
                          : submitImmediately
                            ? "Create & Submit Assessment"
                            : "Save Draft Assessment"}
                      </Button>
                    </div>
                  </form>
                )}
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle className="text-base">Facility Assessments Registry</CardTitle>
                <CardDescription>
                  Condition grades, readiness scores, epistemic confidence, and maker-checker audit
                  state.
                </CardDescription>
              </div>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Filter by facility"
                  value={facilityFilter}
                  onChange={(e) => setFacilityFilter(e.target.value)}
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                >
                  <option value="">All Facilities</option>
                  {facilities.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.facility_name}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter by workflow status"
                  value={workflowFilter}
                  onChange={(e) => setWorkflowFilter(e.target.value)}
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                >
                  <option value="">All Statuses</option>
                  <option value="draft">Draft</option>
                  <option value="submitted">Submitted</option>
                  <option value="approved">Approved</option>
                  <option value="rejected">Rejected</option>
                </select>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void assessmentsQuery.refetch()}
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Refresh
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {assessmentsQuery.isLoading ? (
                <LoadingState rows={4} />
              ) : assessmentsQuery.isError ? (
                <ErrorState
                  title="Could not load facility assessments"
                  message="Please retry loading assessments."
                  onRetry={() => void assessmentsQuery.refetch()}
                />
              ) : !assessmentsQuery.data || assessmentsQuery.data.items.length === 0 ? (
                <EmptyState
                  icon={ClipboardCheck}
                  title="No facility assessments recorded yet"
                  description="Create a structured condition and readiness inspection for any registered facility."
                />
              ) : (
                <div className="space-y-3">
                  {assessmentsQuery.data.items.map((fa) => {
                    const isExpanded = expandedId === fa.id;
                    const isSelfMaker = Boolean(user?.id && fa.assessor_user_id === user.id);
                    return (
                      <div
                        key={fa.id}
                        className="rounded-lg border border-border bg-card p-4 transition-colors"
                      >
                        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                          <div className="space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-semibold text-sm">{fa.facility_name}</span>
                              <Badge variant="outline">v{fa.version_number}</Badge>
                              <Badge
                                variant="outline"
                                className={workflowBadgeClass(fa.workflow_status)}
                              >
                                {fa.workflow_status}
                              </Badge>
                              <Badge
                                variant="outline"
                                className={confidenceBadgeClass(fa.confidence_tier)}
                              >
                                confidence: {fa.confidence_tier} ({(fa.confidence_score * 100).toFixed(0)}%)
                              </Badge>
                              {fa.is_synthetic ? (
                                <Badge variant="secondary">Synthetic</Badge>
                              ) : null}
                            </div>
                            <div className="text-xs text-muted-foreground">
                              {fa.facility_type_name} • {fa.geographic_entity_name} •{" "}
                              Structural: <strong className="text-foreground">{fa.structural_condition}</strong>{" "}
                              • Functional: <strong className="text-foreground">{fa.functional_condition}</strong>{" "}
                              • Readiness: <strong className="text-foreground">{fa.operational_readiness}</strong>
                            </div>
                          </div>

                          <div className="flex flex-wrap items-center gap-2">
                            <div className="rounded-md bg-muted/40 px-2.5 py-1 text-right text-xs">
                              <div className="text-muted-foreground">Condition / Readiness</div>
                              <div className="tabular-nums-mono font-semibold">
                                {fa.condition_score !== null ? `${fa.condition_score.toFixed(1)}` : "N/A"}{" "}
                                /{" "}
                                {fa.readiness_score !== null ? `${fa.readiness_score.toFixed(1)}` : "N/A"}
                              </div>
                            </div>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => setExpandedId(isExpanded ? null : fa.id)}
                            >
                              {isExpanded ? "Hide Traceability" : "Inspect Traceability"}
                            </Button>
                            {(fa.workflow_status === "draft" || fa.workflow_status === "rejected") &&
                            canCreate ? (
                              <Button
                                type="button"
                                size="sm"
                                onClick={() => void handleSubmitDraft(fa)}
                              >
                                Submit for Review
                              </Button>
                            ) : null}
                          </div>
                        </div>

                        {fa.workflow_status === "submitted" && canApprove ? (
                          <div className="mt-3 flex flex-col gap-2 rounded-md border border-sky-200 bg-sky-50/50 p-3 sm:flex-row sm:items-center sm:justify-between">
                            <div className="flex flex-1 items-center gap-2">
                              <Input
                                placeholder="Reviewer notes (optional for approve, recommended for reject)"
                                value={reviewNotes[fa.id] ?? ""}
                                onChange={(e) =>
                                  setReviewNotes((prev) => ({
                                    ...prev,
                                    [fa.id]: e.target.value,
                                  }))
                                }
                                className="h-8 bg-white text-xs"
                              />
                            </div>
                            <div className="flex items-center gap-2">
                              {isSelfMaker ? (
                                <span className="flex items-center gap-1 text-[11px] text-amber-700">
                                  <ShieldAlert className="h-3.5 w-3.5" />
                                  Maker-checker: self-approval blocked
                                </span>
                              ) : null}
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                onClick={() => void handleReview(fa, "approved")}
                              >
                                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                                Approve
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                onClick={() => void handleReview(fa, "rejected")}
                              >
                                <XCircle className="h-3.5 w-3.5 text-rose-600" />
                                Reject
                              </Button>
                            </div>
                          </div>
                        ) : null}

                        {isExpanded ? (
                          <div className="mt-3 grid gap-3 border-t border-border pt-3 text-xs md:grid-cols-2">
                            <div className="space-y-1.5">
                              <div className="font-semibold">Observations &amp; Deficiencies</div>
                              <div>
                                Deficiencies:{" "}
                                {fa.deficiencies.length > 0
                                  ? fa.deficiencies.join(", ")
                                  : "None recorded"}
                              </div>
                              <div>
                                Critical Defects:{" "}
                                {fa.critical_defects.length > 0 ? (
                                  <span className="font-medium text-rose-700">
                                    {fa.critical_defects.join(", ")}
                                  </span>
                                ) : (
                                  "None"
                                )}
                              </div>
                              <div>
                                Evidence Refs: {fa.evidence_refs.length} • Assessment Date:{" "}
                                {fa.assessment_date}
                              </div>
                              {fa.field_remarks ? <div>Remarks: {fa.field_remarks}</div> : null}
                              {fa.review_notes ? (
                                <div className="text-sky-800">Review Notes: {fa.review_notes}</div>
                              ) : null}
                              <div className="text-muted-foreground">
                                Updated: {formatUtcTimestamp(fa.updated_at)}
                              </div>
                            </div>
                            <div className="space-y-1.5">
                              <div className="font-semibold">Score &amp; Confidence Traceability</div>
                              <pre className="max-h-40 overflow-auto rounded bg-muted/50 p-2 text-[11px]">
                                {JSON.stringify(
                                  {
                                    score_status: fa.score_status,
                                    score_breakdown: fa.score_breakdown,
                                    confidence_breakdown: fa.confidence_breakdown,
                                  },
                                  null,
                                  2
                                )}
                              </pre>
                            </div>
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {/* Tab 3: Methodology & Templates */}
      {activeTab === "methodology" ? (
        <div className="space-y-6">
          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  <BookOpen className="h-4 w-4 text-primary" />
                  Versioned Assessment Methodology
                </CardTitle>
                <CardDescription>
                  Historical methodology versions remain immutable for snapshot comparison. Official
                  government norms are kept distinct from GramLens scoring heuristics.
                </CardDescription>
              </div>
              <select
                aria-label="Methodology version"
                value={selectedVersionCode}
                onChange={(e) => setSelectedVersionCode(e.target.value)}
                className="h-9 rounded-md border border-input bg-background px-2.5 text-sm"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.version_code}>
                    {v.version_code} — {v.name} {v.is_default ? "(Default)" : ""}
                  </option>
                ))}
              </select>
            </CardHeader>
            <CardContent className="space-y-4">
              {canManageMethodology ? (
                <form
                  onSubmit={handleCreateVersion}
                  className="grid gap-3 rounded-lg border border-border bg-muted/20 p-4 md:grid-cols-4"
                >
                  <Input
                    placeholder="New version code (e.g. v1.1-pilot)"
                    value={newVersionCode}
                    onChange={(e) => setNewVersionCode(e.target.value)}
                  />
                  <Input
                    placeholder="Version title"
                    value={newVersionName}
                    onChange={(e) => setNewVersionName(e.target.value)}
                  />
                  <Input
                    placeholder="Description / revision rationale"
                    value={newVersionDesc}
                    onChange={(e) => setNewVersionDesc(e.target.value)}
                  />
                  <Button type="submit" size="sm">
                    <Sparkles className="h-4 w-4" />
                    Clone &amp; Create Version
                  </Button>
                </form>
              ) : (
                <div className="flex items-center gap-2 rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  Methodology creation and criterion editing require{" "}
                  <code>assessment:methodology:manage</code> permission.
                </div>
              )}

              {templatesQuery.isLoading ? (
                <LoadingState rows={5} />
              ) : (
                <div className="space-y-4">
                  {templates.map((tpl) => (
                    <Card key={tpl.id}>
                      <CardHeader className="pb-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <CardTitle className="text-sm">{tpl.name}</CardTitle>
                          <div className="flex items-center gap-2">
                            <Badge variant="outline">{tpl.category_code}</Badge>
                            <Badge variant="secondary">{tpl.code}</Badge>
                          </div>
                        </div>
                        <CardDescription className="text-xs">{tpl.description}</CardDescription>
                      </CardHeader>
                      <CardContent className="space-y-2">
                        {tpl.criteria.map((c) => (
                          <div
                            key={c.id}
                            className="flex flex-col justify-between gap-2 rounded border border-border/70 px-3 py-2 text-xs sm:flex-row sm:items-center"
                          >
                            <div>
                              <span className="font-medium">{c.name}</span>{" "}
                              <span className="text-muted-foreground">
                                (<code>{c.criterion_code}</code> • {c.data_type}
                                {c.unit ? `, ${c.unit}` : ""})
                              </span>
                              <div className="text-[11px] text-muted-foreground">
                                {c.threshold_source
                                  ? `${c.threshold_source} (${c.threshold_publication_date ?? "undated"})`
                                  : "Internal operational rubric — no statutory norm claimed"}
                              </div>
                            </div>
                            <div className="flex items-center gap-2 shrink-0">
                              <Badge
                                variant="outline"
                                className={
                                  c.threshold_authority_type === "official_standard"
                                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                    : "border-slate-200 bg-slate-100 text-slate-700"
                                }
                              >
                                {c.threshold_authority_type}
                              </Badge>
                              <Badge variant="secondary">w={c.weight ?? 0}</Badge>
                            </div>
                          </div>
                        ))}
                      </CardContent>
                    </Card>
                  ))}

                  {canManageMethodology && templates.length > 0 ? (
                    <form
                      onSubmit={handleAddCriterion}
                      className="space-y-3 rounded-lg border border-border p-4"
                    >
                      <div className="text-sm font-semibold">Add Criterion to Template</div>
                      <div className="grid gap-3 md:grid-cols-4">
                        <select
                          aria-label="Target template"
                          value={critTemplateId}
                          onChange={(e) => setCritTemplateId(e.target.value)}
                          className="h-9 rounded-md border border-input bg-background px-2 text-xs"
                        >
                          {templates.map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.category_code} — {t.name}
                            </option>
                          ))}
                        </select>
                        <Input
                          placeholder="Criterion code"
                          value={critCode}
                          onChange={(e) => setCritCode(e.target.value)}
                        />
                        <Input
                          placeholder="Criterion name"
                          value={critName}
                          onChange={(e) => setCritName(e.target.value)}
                        />
                        <select
                          aria-label="Criterion data type"
                          value={critDataType}
                          onChange={(e) => setCritDataType(e.target.value)}
                          className="h-9 rounded-md border border-input bg-background px-2 text-xs"
                        >
                          <option value="rating_1_5">rating_1_5</option>
                          <option value="boolean">boolean</option>
                          <option value="number">number</option>
                          <option value="integer">integer</option>
                          <option value="categorical">categorical</option>
                        </select>
                        <Input
                          placeholder="Description"
                          value={critDesc}
                          onChange={(e) => setCritDesc(e.target.value)}
                        />
                        <Input
                          placeholder="Unit (optional)"
                          value={critUnit}
                          onChange={(e) => setCritUnit(e.target.value)}
                        />
                        <select
                          aria-label="Authority type"
                          value={critAuthority}
                          onChange={(e) =>
                            setCritAuthority(
                              e.target.value as "official_standard" | "gramlens_assessment_rule"
                            )
                          }
                          className="h-9 rounded-md border border-input bg-background px-2 text-xs"
                        >
                          <option value="gramlens_assessment_rule">gramlens_assessment_rule</option>
                          <option value="official_standard">official_standard</option>
                        </select>
                        <Input
                          placeholder="Threshold source citation"
                          value={critSource}
                          onChange={(e) => setCritSource(e.target.value)}
                        />
                        <Input
                          placeholder="Weight (e.g. 0.2)"
                          value={critWeight}
                          onChange={(e) => setCritWeight(e.target.value)}
                        />
                        <Button type="submit" size="sm">
                          <Plus className="h-4 w-4" />
                          Add Criterion
                        </Button>
                      </div>
                    </form>
                  ) : null}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
