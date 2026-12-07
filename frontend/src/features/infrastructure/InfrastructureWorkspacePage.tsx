import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Database,
  FileUp,
  Layers,
  MapPin,
  Plus,
  Search,
  ShieldCheck,
} from "lucide-react";
import * as React from "react";
import { Link, useSearchParams } from "react-router-dom";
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
import { FacilityDetailDrawer } from "@/features/infrastructure/FacilityDetailDrawer";
import { FacilityFormModal } from "@/features/infrastructure/FacilityFormModal";
import { InfraIngestionTab } from "@/features/infrastructure/InfraIngestionTab";
import { VerificationWorkspaceTab } from "@/features/infrastructure/VerificationWorkspaceTab";
import { toast } from "@/hooks/useToast";
import { formatUtcTimestamp } from "@/lib/utils";
import { ApiClientError } from "@/services/apiClient";
import { geoService } from "@/services/geoService";
import { infraService } from "@/services/infraService";
import type {
  InfraVerificationStatus,
  InfrastructureCategoryItem,
  OperationalStatus,
  PhysicalCondition,
} from "@/types/api";

type WorkspaceTab = "overview" | "directory" | "verification" | "import" | "taxonomy";

const OP_STATUS_OPTIONS: Array<{ value: OperationalStatus | ""; label: string }> = [
  { value: "", label: "All Operational Statuses" },
  { value: "operational", label: "Operational" },
  { value: "partially_operational", label: "Partially Operational" },
  { value: "temporarily_non_operational", label: "Temporarily Non-Operational" },
  { value: "permanently_closed", label: "Permanently Closed" },
  { value: "under_construction", label: "Under Construction" },
  { value: "unknown", label: "Unknown" },
];

const CONDITION_OPTIONS: Array<{ value: PhysicalCondition | ""; label: string }> = [
  { value: "", label: "All Conditions" },
  { value: "good", label: "Good" },
  { value: "fair", label: "Fair" },
  { value: "poor", label: "Poor" },
  { value: "critical", label: "Critical" },
  { value: "not_assessed", label: "Not Assessed" },
];

const VERIFICATION_OPTIONS: Array<{ value: InfraVerificationStatus | ""; label: string }> = [
  { value: "", label: "All Verification States" },
  { value: "verified", label: "Verified" },
  { value: "pending_verification", label: "Pending Verification" },
  { value: "unverified", label: "Unverified" },
  { value: "rejected", label: "Rejected" },
  { value: "outdated", label: "Outdated" },
];

function statusToneClass(status: OperationalStatus): string {
  switch (status) {
    case "operational":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "partially_operational":
      return "border-amber-200 bg-amber-50 text-amber-800";
    case "temporarily_non_operational":
    case "permanently_closed":
      return "border-rose-200 bg-rose-50 text-rose-800";
    case "under_construction":
      return "border-sky-200 bg-sky-50 text-sky-800";
    default:
      return "border-slate-200 bg-slate-100 text-slate-700";
  }
}

function conditionToneClass(condition: PhysicalCondition): string {
  switch (condition) {
    case "good":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "fair":
      return "border-amber-200 bg-amber-50 text-amber-800";
    case "poor":
    case "critical":
      return "border-rose-200 bg-rose-50 text-rose-800";
    default:
      return "border-slate-200 bg-slate-100 text-slate-700";
  }
}

export function InfrastructureWorkspacePage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const canCreate = hasPermission("infra:create");
  const canIngestUpload = hasPermission("infra:ingest:upload");
  const canManageTaxonomy = hasPermission("infra:taxonomy:manage");

  const initialTab = (searchParams.get("tab") as WorkspaceTab | null) ?? "directory";
  const [activeTab, setActiveTab] = React.useState<WorkspaceTab>(
    ["overview", "directory", "verification", "import", "taxonomy"].includes(initialTab)
      ? initialTab
      : "directory"
  );
  const [selectedFacilityId, setSelectedFacilityId] = React.useState<string | null>(
    searchParams.get("facilityId")
  );
  const [createOpen, setCreateOpen] = React.useState(false);

  // Filters & sorting
  const [includeSynthetic, setIncludeSynthetic] = React.useState(true);
  const [searchInput, setSearchInput] = React.useState("");
  const [debouncedQ, setDebouncedQ] = React.useState("");
  const [categoryCode, setCategoryCode] = React.useState("");
  const [facilityTypeCode, setFacilityTypeCode] = React.useState("");
  const [geographicEntityId, setGeographicEntityId] = React.useState("");
  const [operationalStatus, setOperationalStatus] = React.useState("");
  const [physicalCondition, setPhysicalCondition] = React.useState("");
  const [verificationStatus, setVerificationStatus] = React.useState("");
  const [sortBy, setSortBy] = React.useState("updated_at");
  const [sortDir, setSortDir] = React.useState<"asc" | "desc">("desc");
  const [page, setPage] = React.useState(1);

  // Custom taxonomy management form state
  const [newCatCode, setNewCatCode] = React.useState("");
  const [newCatName, setNewCatName] = React.useState("");
  const [newCatDesc, setNewCatDesc] = React.useState("");
  const [newTypeCatId, setNewTypeCatId] = React.useState("");
  const [newTypeCode, setNewTypeCode] = React.useState("");
  const [newTypeName, setNewTypeName] = React.useState("");
  const [newTypeDesc, setNewTypeDesc] = React.useState("");
  const [taxonomySaving, setTaxonomySaving] = React.useState(false);

  React.useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQ(searchInput.trim());
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const facilityIdParam = searchParams.get("facilityId");
  React.useEffect(() => {
    if (facilityIdParam) {
      setSelectedFacilityId(facilityIdParam);
    }
  }, [facilityIdParam]);

  const categoriesQuery = useQuery({
    queryKey: ["infra", "categories"],
    queryFn: () => infraService.listCategories(),
  });

  const geoEntitiesQuery = useQuery({
    queryKey: ["geo", "entities", "for-infra", includeSynthetic],
    queryFn: () =>
      geoService.searchEntities({
        includeSynthetic,
        pageSize: 100,
      }),
  });

  const summaryQuery = useQuery({
    queryKey: ["infra", "summary", includeSynthetic],
    queryFn: () => infraService.getSummary(includeSynthetic),
  });

  const facilitiesQuery = useQuery({
    queryKey: [
      "infra",
      "facilities",
      debouncedQ,
      categoryCode,
      facilityTypeCode,
      geographicEntityId,
      operationalStatus,
      physicalCondition,
      verificationStatus,
      includeSynthetic,
      sortBy,
      sortDir,
      page,
    ],
    queryFn: () =>
      infraService.listFacilities({
        q: debouncedQ || undefined,
        categoryCode: categoryCode || undefined,
        facilityTypeCode: facilityTypeCode || undefined,
        geographicEntityId: geographicEntityId || undefined,
        operationalStatus: operationalStatus || undefined,
        physicalCondition: physicalCondition || undefined,
        verificationStatus: verificationStatus || undefined,
        includeSynthetic,
        sortBy,
        sortDir,
        page,
        pageSize: 20,
      }),
  });

  const categories: InfrastructureCategoryItem[] = React.useMemo(
    () => categoriesQuery.data ?? [],
    [categoriesQuery.data]
  );

  React.useEffect(() => {
    if (!newTypeCatId && categories.length > 0) {
      setNewTypeCatId(categories[0].id);
    }
  }, [categories, newTypeCatId]);

  const availableFilterTypes = React.useMemo(() => {
    if (!categoryCode) {
      return categories.flatMap((c) =>
        c.facility_types.map((t) => ({ ...t, categoryName: c.name }))
      );
    }
    const cat = categories.find((c) => c.code === categoryCode);
    return (cat?.facility_types ?? []).map((t) => ({ ...t, categoryName: cat?.name ?? "" }));
  }, [categories, categoryCode]);

  const refreshInfraQueries = React.useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["infra"] });
  }, [queryClient]);

  function handleSelectFacility(id: string | null) {
    setSelectedFacilityId(id);
    const next = new URLSearchParams(searchParams);
    if (id) {
      next.set("facilityId", id);
    } else {
      next.delete("facilityId");
    }
    setSearchParams(next, { replace: true });
  }

  async function handleCreateCategory(e: React.FormEvent) {
    e.preventDefault();
    setTaxonomySaving(true);
    try {
      await infraService.createCategory({
        code: newCatCode.trim(),
        name: newCatName.trim(),
        description: newCatDesc.trim() || `${newCatName.trim()} infrastructure domain`,
      });
      toast({ title: "Category added", description: `Created domain '${newCatName.trim()}'.` });
      setNewCatCode("");
      setNewCatName("");
      setNewCatDesc("");
      refreshInfraQueries();
    } catch (err) {
      const msg =
        err instanceof ApiClientError ? err.message : "Could not create infrastructure category.";
      toast({ variant: "destructive", title: "Taxonomy error", description: msg });
    } finally {
      setTaxonomySaving(false);
    }
  }

  async function handleCreateFacilityType(e: React.FormEvent) {
    e.preventDefault();
    if (!newTypeCatId) return;
    setTaxonomySaving(true);
    try {
      await infraService.createFacilityType({
        category_id: newTypeCatId,
        code: newTypeCode.trim(),
        name: newTypeName.trim(),
        description: newTypeDesc.trim() || `${newTypeName.trim()} facility type`,
      });
      toast({
        title: "Facility type added",
        description: `Created type '${newTypeName.trim()}'.`,
      });
      setNewTypeCode("");
      setNewTypeName("");
      setNewTypeDesc("");
      refreshInfraQueries();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Could not create facility type.";
      toast({ variant: "destructive", title: "Taxonomy error", description: msg });
    } finally {
      setTaxonomySaving(false);
    }
  }

  const tabs: Array<{
    key: WorkspaceTab;
    label: string;
    visible: boolean;
  }> = [
    { key: "overview", label: "Inventory Overview", visible: true },
    { key: "directory", label: "Facility Directory", visible: true },
    { key: "verification", label: "Verification & Conflicts", visible: true },
    { key: "import", label: "Data Import", visible: canIngestUpload },
    { key: "taxonomy", label: "Taxonomy & Schemas", visible: true },
  ];

  const geoEntities = geoEntitiesQuery.data?.items ?? [];

  return (
    <div className="gl-page space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <IntelligenceBadge level="foundation" />
            <Badge variant="outline" className="text-[11px]">
              Phase 4 · Infrastructure Data Management
            </Badge>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Infrastructure & Public-Service Registry
          </h1>
          <p className="text-sm text-slate-600">
            Maintain facility existence, operational status, physical condition, structured
            capacity, source provenance, and maker-checker verification without conflating data
            states.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-2 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={includeSynthetic}
              onChange={(e) => {
                setIncludeSynthetic(e.target.checked);
                setPage(1);
              }}
            />
            Include synthetic test records
          </label>
          <Button variant="outline" size="sm" asChild>
            <Link to="/app/explore">
              <MapPin className="mr-1.5 h-4 w-4" />
              View on Map
            </Link>
          </Button>
          {canCreate && (
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="mr-1.5 h-4 w-4" />
              Add Facility
            </Button>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Infrastructure workspace sections"
        className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2"
      >
        {tabs
          .filter((t) => t.visible)
          .map((tab) => {
            const active = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => setActiveTab(tab.key)}
                className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                  active
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
      </div>

      {/* Overview Tab (Factual inventory only — zero scoring or gaps) */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          {summaryQuery.isLoading ? (
            <LoadingState rows={4} />
          ) : summaryQuery.isError ? (
            <ErrorState
              title="Unable to load infrastructure summary"
              message={
                summaryQuery.error instanceof ApiClientError
                  ? summaryQuery.error.message
                  : "Unexpected error querying summary endpoint."
              }
              onRetry={() => void summaryQuery.refetch()}
            />
          ) : summaryQuery.data ? (
            <>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Total Registered Facilities</CardDescription>
                    <CardTitle className="flex items-center gap-2 text-2xl">
                      <Building2 className="h-5 w-5 text-slate-600" />
                      {summaryQuery.data.total_facilities}
                    </CardTitle>
                  </CardHeader>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Verified Records</CardDescription>
                    <CardTitle className="flex items-center gap-2 text-2xl text-emerald-700">
                      <CheckCircle2 className="h-5 w-5" />
                      {summaryQuery.data.by_verification_status?.verified ?? 0}
                    </CardTitle>
                  </CardHeader>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Pending Verification</CardDescription>
                    <CardTitle className="flex items-center gap-2 text-2xl text-amber-700">
                      <ShieldCheck className="h-5 w-5" />
                      {summaryQuery.data.pending_verification_count}
                    </CardTitle>
                  </CardHeader>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Conflicting Sources Flagged</CardDescription>
                    <CardTitle className="flex items-center gap-2 text-2xl text-rose-700">
                      <AlertTriangle className="h-5 w-5" />
                      {summaryQuery.data.conflicting_source_count}
                    </CardTitle>
                  </CardHeader>
                </Card>
              </div>

              <div className="grid gap-4 md:grid-cols-3">
                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm font-semibold">By Sector Domain</CardTitle>
                    <CardDescription className="text-xs">
                      Factual record counts per taxonomy domain
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-1.5 text-xs">
                    {summaryQuery.data.by_category.length === 0 ? (
                      <p className="text-slate-500">No facilities recorded yet.</p>
                    ) : (
                      summaryQuery.data.by_category.map((catStat) => (
                        <div
                          key={catStat.category_code}
                          className="flex items-center justify-between py-0.5"
                        >
                          <span className="font-medium text-slate-700">
                            {catStat.category_name}
                          </span>
                          <Badge variant="secondary">{catStat.count}</Badge>
                        </div>
                      ))
                    )}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm font-semibold">By Operational Status</CardTitle>
                    <CardDescription className="text-xs">
                      Current functional availability across inventory
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-1.5 text-xs">
                    {Object.keys(summaryQuery.data.by_operational_status).length === 0 ? (
                      <p className="text-slate-500">No records.</p>
                    ) : (
                      Object.entries(summaryQuery.data.by_operational_status).map(
                        ([statusKey, count]) => (
                          <div
                            key={statusKey}
                            className="flex items-center justify-between py-0.5"
                          >
                            <span className="text-slate-700">
                              {statusKey.replace(/_/g, " ")}
                            </span>
                            <Badge variant="outline">{count}</Badge>
                          </div>
                        )
                      )
                    )}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm font-semibold">By Physical Condition</CardTitle>
                    <CardDescription className="text-xs">
                      Structural and maintenance grades recorded independently
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-1.5 text-xs">
                    {Object.keys(summaryQuery.data.by_physical_condition).length === 0 ? (
                      <p className="text-slate-500">No records.</p>
                    ) : (
                      Object.entries(summaryQuery.data.by_physical_condition).map(
                        ([condKey, count]) => (
                          <div key={condKey} className="flex items-center justify-between py-0.5">
                            <span className="text-slate-700">{condKey.replace(/_/g, " ")}</span>
                            <Badge variant="outline">{count}</Badge>
                          </div>
                        )
                      )
                    )}
                  </CardContent>
                </Card>
              </div>
            </>
          ) : null}
        </div>
      )}

      {/* Facility Directory Tab */}
      {activeTab === "directory" && (
        <div className="space-y-4">
          <Card>
            <CardContent className="grid gap-3 pt-5 sm:grid-cols-2 lg:grid-cols-4">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
                <Input
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Search facility name or ID..."
                  aria-label="Search facilities"
                  className="pl-8"
                />
              </div>

              <select
                aria-label="Filter by category"
                value={categoryCode}
                onChange={(e) => {
                  setCategoryCode(e.target.value);
                  setFacilityTypeCode("");
                  setPage(1);
                }}
                className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
              >
                <option value="">All Categories</option>
                {categories.map((cat) => (
                  <option key={cat.id} value={cat.code}>
                    {cat.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by facility type"
                value={facilityTypeCode}
                onChange={(e) => {
                  setFacilityTypeCode(e.target.value);
                  setPage(1);
                }}
                className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
              >
                <option value="">All Facility Types</option>
                {availableFilterTypes.map((ft) => (
                  <option key={ft.id} value={ft.code}>
                    {ft.name} {!categoryCode ? `(${ft.categoryName})` : ""}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by geographic entity"
                value={geographicEntityId}
                onChange={(e) => {
                  setGeographicEntityId(e.target.value);
                  setPage(1);
                }}
                className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
              >
                <option value="">All Geographic Entities</option>
                {geoEntities.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.official_name} ({g.admin_level.replace(/_/g, " ")})
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by operational status"
                value={operationalStatus}
                onChange={(e) => {
                  setOperationalStatus(e.target.value);
                  setPage(1);
                }}
                className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
              >
                {OP_STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value || "all"} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by physical condition"
                value={physicalCondition}
                onChange={(e) => {
                  setPhysicalCondition(e.target.value);
                  setPage(1);
                }}
                className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
              >
                {CONDITION_OPTIONS.map((opt) => (
                  <option key={opt.value || "all"} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by verification status"
                value={verificationStatus}
                onChange={(e) => {
                  setVerificationStatus(e.target.value);
                  setPage(1);
                }}
                className="h-9 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
              >
                {VERIFICATION_OPTIONS.map((opt) => (
                  <option key={opt.value || "all"} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>

              <div className="flex gap-2">
                <select
                  aria-label="Sort facilities by"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value)}
                  className="h-9 flex-1 rounded-md border border-slate-300 bg-white px-2.5 text-sm"
                >
                  <option value="updated_at">Last Updated</option>
                  <option value="facility_name">Facility Name</option>
                  <option value="operational_status">Operational Status</option>
                  <option value="verification_status">Verification Status</option>
                </select>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
                >
                  {sortDir === "asc" ? "Asc" : "Desc"}
                </Button>
              </div>
            </CardContent>
          </Card>

          {facilitiesQuery.isLoading ? (
            <LoadingState rows={5} />
          ) : facilitiesQuery.isError ? (
            <ErrorState
              title="Could not load facilities"
              message={
                facilitiesQuery.error instanceof ApiClientError
                  ? facilitiesQuery.error.message
                  : "Unexpected error querying infrastructure directory."
              }
              onRetry={() => void facilitiesQuery.refetch()}
            />
          ) : facilitiesQuery.data && facilitiesQuery.data.items.length === 0 ? (
            <EmptyState
              icon={Database}
              title="No facilities match these filters"
              description="Adjust search filters, add a facility manually, or upload a structured CSV, XLSX, or GeoJSON dataset."
            />
          ) : facilitiesQuery.data ? (
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <div>
                  <CardTitle className="text-base">
                    Facilities ({facilitiesQuery.data.total})
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Select any facility row to inspect provenance, capacity metrics, verification
                    history, or update states.
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent className="p-0">
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-y border-slate-200 bg-slate-50 text-slate-600">
                      <tr>
                        <th className="px-4 py-2.5 font-medium">Facility</th>
                        <th className="px-4 py-2.5 font-medium">Domain & Type</th>
                        <th className="px-4 py-2.5 font-medium">Geography</th>
                        <th className="px-4 py-2.5 font-medium">Operational Status</th>
                        <th className="px-4 py-2.5 font-medium">Physical Condition</th>
                        <th className="px-4 py-2.5 font-medium">Verification & Quality</th>
                        <th className="px-4 py-2.5 font-medium">Updated</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {facilitiesQuery.data.items.map((item) => (
                        <tr
                          key={item.id}
                          onClick={() => handleSelectFacility(item.id)}
                          className="cursor-pointer transition-colors hover:bg-slate-50"
                        >
                          <td className="px-4 py-2.5">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleSelectFacility(item.id);
                              }}
                              className="text-left font-semibold text-slate-900 hover:text-primary hover:underline"
                            >
                              {item.facility_name}
                            </button>
                            <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                              {item.external_identifier && (
                                <span className="font-mono">{item.external_identifier}</span>
                              )}
                              {item.is_synthetic && (
                                <Badge variant="outline" className="text-[10px]">
                                  Synthetic
                                </Badge>
                              )}
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="font-medium text-slate-800">{item.category_name}</div>
                            <div className="text-[11px] text-slate-500">
                              {item.facility_type_name}
                            </div>
                          </td>
                          <td className="px-4 py-2.5 text-slate-700">
                            <div>{item.geographic_entity.official_name}</div>
                            <div className="text-[11px] text-slate-500">
                              {item.geographic_entity.admin_level.replace(/_/g, " ")}
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <span
                              className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusToneClass(
                                item.operational_status
                              )}`}
                            >
                              {item.operational_status.replace(/_/g, " ")}
                            </span>
                          </td>
                          <td className="px-4 py-2.5">
                            <span
                              className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium ${conditionToneClass(
                                item.physical_condition
                              )}`}
                            >
                              {item.physical_condition.replace(/_/g, " ")}
                            </span>
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="flex flex-wrap items-center gap-1">
                              <Badge
                                variant={
                                  item.verification_status === "verified" ? "default" : "secondary"
                                }
                                className="text-[10px]"
                              >
                                {item.verification_status.replace(/_/g, " ")}
                              </Badge>
                              {item.has_conflicting_sources && (
                                <Badge variant="destructive" className="text-[10px]">
                                  Conflict
                                </Badge>
                              )}
                            </div>
                            <div className="mt-0.5 text-[11px] text-slate-500">
                              {item.epistemic_classification.replace(/_/g, " ")} ·{" "}
                              {item.data_quality_status}
                            </div>
                          </td>
                          <td className="px-4 py-2.5 text-slate-500">
                            {formatUtcTimestamp(item.updated_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Pagination */}
                <div className="flex items-center justify-between border-t border-slate-200 px-4 py-2.5 text-xs text-slate-600">
                  <span>
                    Page {facilitiesQuery.data.page} of{" "}
                    {Math.max(
                      1,
                      Math.ceil(facilitiesQuery.data.total / facilitiesQuery.data.page_size)
                    )}{" "}
                    · {facilitiesQuery.data.total} records
                  </span>
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      Previous
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={
                        page >=
                        Math.max(
                          1,
                          Math.ceil(facilitiesQuery.data.total / facilitiesQuery.data.page_size)
                        )
                      }
                      onClick={() => setPage((p) => p + 1)}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          ) : null}
        </div>
      )}

      {/* Verification Workspace Tab */}
      {activeTab === "verification" && (
        <VerificationWorkspaceTab
          includeSynthetic={includeSynthetic}
          onSelectFacility={(id) => handleSelectFacility(id)}
        />
      )}

      {/* Data Import Tab */}
      {activeTab === "import" && (
        canIngestUpload ? (
          <InfraIngestionTab
            categories={categories}
            onCommitted={() => {
              refreshInfraQueries();
              setActiveTab("directory");
            }}
          />
        ) : (
          <EmptyState
            icon={FileUp}
            title="Import permission required"
            description="Your role does not grant bulk dataset upload (infra:ingest:upload)."
          />
        )
      )}

      {/* Taxonomy & Schemas Tab */}
      {activeTab === "taxonomy" && (
        <div className="space-y-4">
          {canManageTaxonomy && (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm font-semibold">
                    Create Custom Infrastructure Domain
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Extend the seeded 10-domain taxonomy cleanly without modifying source code.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={(e) => void handleCreateCategory(e)} className="space-y-2.5">
                    <div className="grid grid-cols-2 gap-2">
                      <Input
                        placeholder="Category code (e.g. cold_chain)"
                        value={newCatCode}
                        onChange={(e) => setNewCatCode(e.target.value)}
                        required
                      />
                      <Input
                        placeholder="Display name"
                        value={newCatName}
                        onChange={(e) => setNewCatName(e.target.value)}
                        required
                      />
                    </div>
                    <Input
                      placeholder="Short domain description"
                      value={newCatDesc}
                      onChange={(e) => setNewCatDesc(e.target.value)}
                    />
                    <Button type="submit" size="sm" disabled={taxonomySaving}>
                      Add Category
                    </Button>
                  </form>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm font-semibold">Add Facility Type</CardTitle>
                  <CardDescription className="text-xs">
                    Register a new facility subtype under any active category domain.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={(e) => void handleCreateFacilityType(e)} className="space-y-2.5">
                    <select
                      aria-label="Target Category for new type"
                      value={newTypeCatId}
                      onChange={(e) => setNewTypeCatId(e.target.value)}
                      className="h-9 w-full rounded-md border border-slate-300 bg-white px-2.5 text-sm"
                    >
                      {categories.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name} ({c.code})
                        </option>
                      ))}
                    </select>
                    <div className="grid grid-cols-2 gap-2">
                      <Input
                        placeholder="Type code (e.g. solar_microgrid)"
                        value={newTypeCode}
                        onChange={(e) => setNewTypeCode(e.target.value)}
                        required
                      />
                      <Input
                        placeholder="Display name"
                        value={newTypeName}
                        onChange={(e) => setNewTypeName(e.target.value)}
                        required
                      />
                    </div>
                    <Input
                      placeholder="Short description"
                      value={newTypeDesc}
                      onChange={(e) => setNewTypeDesc(e.target.value)}
                    />
                    <Button type="submit" size="sm" disabled={taxonomySaving}>
                      Add Facility Type
                    </Button>
                  </form>
                </CardContent>
              </Card>
            </div>
          )}

          {categoriesQuery.isLoading ? (
            <LoadingState rows={4} />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {categories.map((cat) => (
                <Card key={cat.id}>
                  <CardHeader className="pb-2">
                    <div className="flex items-center justify-between gap-2">
                      <CardTitle className="flex items-center gap-2 text-base">
                        <Layers className="h-4 w-4 text-slate-600" />
                        {cat.name}
                      </CardTitle>
                      <Badge variant="outline" className="font-mono text-[11px]">
                        {cat.code}
                      </Badge>
                    </div>
                    <CardDescription className="text-xs">{cat.description}</CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-2 text-xs">
                    <div>
                      <p className="font-medium text-slate-700">
                        Facility Types ({cat.facility_types.length}):
                      </p>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {cat.facility_types.map((ft) => (
                          <Badge key={ft.id} variant="secondary" className="text-[11px]">
                            {ft.name}
                          </Badge>
                        ))}
                      </div>
                    </div>
                    {cat.capacity_metrics_schema.length > 0 && (
                      <div>
                        <p className="font-medium text-slate-700">Capacity Metrics:</p>
                        <p className="text-[11px] text-slate-600">
                          {cat.capacity_metrics_schema
                            .map((m) => `${m.label}${m.unit ? ` (${m.unit})` : ""}`)
                            .join(" · ")}
                        </p>
                      </div>
                    )}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Create Facility Modal */}
      <FacilityFormModal
        open={createOpen}
        categories={categories}
        geoEntities={geoEntities}
        onClose={() => setCreateOpen(false)}
        onCreated={() => {
          refreshInfraQueries();
          setActiveTab("directory");
        }}
      />

      {/* Facility Detail Drawer */}
      <FacilityDetailDrawer
        facilityId={selectedFacilityId}
        categories={categories}
        onClose={() => handleSelectFacility(null)}
        onUpdated={refreshInfraQueries}
      />
    </div>
  );
}
