import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Database,
  History,
  Home,
  Layers,
  MapPin,
  RefreshCw,
  ShieldCheck,
  Users,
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
import { geoService } from "@/services/geoService";
import type { ConfidenceTier, MetricState } from "@/types/api";

type ProfileTab = "village" | "regional" | "khordha";

function metricStateClass(state: MetricState): string {
  switch (state) {
    case "calculated":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "outdated_input":
      return "border-amber-200 bg-amber-50 text-amber-800";
    case "pending_verification":
      return "border-sky-200 bg-sky-50 text-sky-800";
    default:
      return "border-slate-200 bg-slate-100 text-slate-700";
  }
}

function confidenceClass(tier: ConfidenceTier): string {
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

function sourceAvailabilityClass(status: string): string {
  switch (status) {
    case "open_dashboard_or_extract":
      return "border-emerald-200 bg-emerald-50 text-emerald-800";
    case "outdated_baseline":
      return "border-amber-200 bg-amber-50 text-amber-800";
    default:
      return "border-rose-200 bg-rose-50 text-rose-800";
  }
}

export function VillageProfileWorkspacePage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();

  const canManagePopulation = hasPermission("population:manage");
  const canGenerateProfile = hasPermission("profile:generate");

  const [activeTab, setActiveTab] = React.useState<ProfileTab>("village");
  const [includeSynthetic, setIncludeSynthetic] = React.useState<boolean>(true);
  const [selectedVillageId, setSelectedVillageId] = React.useState<string>("");
  const [selectedRegionId, setSelectedRegionId] = React.useState<string>("");
  const [methodologyCode, setMethodologyCode] = React.useState<string>("v1.0-phase5");
  const [generatingVillage, setGeneratingVillage] = React.useState<boolean>(false);
  const [generatingRegional, setGeneratingRegional] = React.useState<boolean>(false);

  // Population form state
  const [showPopForm, setShowPopForm] = React.useState<boolean>(false);
  const [refYear, setRefYear] = React.useState<string>("2024");
  const [measDef, setMeasDef] = React.useState<string>(
    "Revenue village resident population & service-sector demand baseline"
  );
  const [totalPop, setTotalPop] = React.useState<string>("");
  const [hhCount, setHhCount] = React.useState<string>("");
  const [schoolPop, setSchoolPop] = React.useState<string>("");
  const [healthPop, setHealthPop] = React.useState<string>("");
  const [waterHh, setWaterHh] = React.useState<string>("");
  const [agriHh, setAgriHh] = React.useState<string>("");
  const [popSourceName, setPopSourceName] = React.useState<string>("");
  const [popSourceType, setPopSourceType] = React.useState<
    | "official_census"
    | "government_registry"
    | "district_survey"
    | "authorized_submission"
    | "estimated"
    | "synthetic_test_fixture"
  >("district_survey");
  const [popEpistemic, setPopEpistemic] = React.useState<
    | "official_verified"
    | "official_outdated"
    | "field_surveyed"
    | "user_submitted"
    | "estimated"
    | "unavailable"
  >("field_surveyed");
  const [savingPop, setSavingPop] = React.useState<boolean>(false);

  const villagesQuery = useQuery({
    queryKey: ["profiles", "villages", includeSynthetic],
    queryFn: () =>
      geoService.searchEntities({
        adminLevel: "village",
        includeSynthetic,
        pageSize: 100,
      }),
  });

  const regionsQuery = useQuery({
    queryKey: ["profiles", "regions", includeSynthetic],
    queryFn: () =>
      geoService.searchEntities({
        includeSynthetic,
        pageSize: 100,
      }),
  });

  const versionsQuery = useQuery({
    queryKey: ["assessment", "versions"],
    queryFn: () => assessmentService.listMethodologyVersions(),
  });

  const villages = React.useMemo(() => villagesQuery.data?.items ?? [], [villagesQuery.data]);
  const regionalEntities = React.useMemo(
    () =>
      (regionsQuery.data?.items ?? []).filter((g) =>
        ["gram_panchayat", "block", "sub_district", "district", "state"].includes(
          g.admin_level
        )
      ),
    [regionsQuery.data]
  );

  React.useEffect(() => {
    if (!selectedVillageId && villages.length > 0) {
      setSelectedVillageId(villages[0].id);
    }
  }, [villages, selectedVillageId]);

  React.useEffect(() => {
    if (!selectedRegionId && regionalEntities.length > 0) {
      setSelectedRegionId(regionalEntities[0].id);
    }
  }, [regionalEntities, selectedRegionId]);

  const latestProfileQuery = useQuery({
    queryKey: ["profiles", "latest", selectedVillageId],
    queryFn: () => assessmentService.getLatestVillageProfile(selectedVillageId),
    enabled: Boolean(selectedVillageId),
    retry: false,
  });

  const historyQuery = useQuery({
    queryKey: ["profiles", "history", selectedVillageId],
    queryFn: () => assessmentService.getVillageHistory(selectedVillageId),
    enabled: Boolean(selectedVillageId),
  });

  const populationListQuery = useQuery({
    queryKey: ["profiles", "population", selectedVillageId, includeSynthetic],
    queryFn: () => assessmentService.listPopulation(selectedVillageId, includeSynthetic),
    enabled: Boolean(selectedVillageId),
  });

  const regionalProfileQuery = useQuery({
    queryKey: ["profiles", "regional-latest", selectedRegionId, methodologyCode, includeSynthetic],
    queryFn: () =>
      assessmentService.generateRegionalProfile(selectedRegionId, {
        methodologyVersionCode: methodologyCode,
        includeSynthetic,
      }),
    enabled: activeTab === "regional" && Boolean(selectedRegionId) && canGenerateProfile,
    retry: false,
  });

  const khordhaQuery = useQuery({
    queryKey: ["profiles", "khordha-readiness", includeSynthetic],
    queryFn: () => assessmentService.getKhordhaReadiness(includeSynthetic),
    enabled: activeTab === "khordha",
  });

  const handleGenerateVillageProfile = async () => {
    if (!selectedVillageId) return;
    setGeneratingVillage(true);
    try {
      const snap = await assessmentService.generateVillageProfile(
        selectedVillageId,
        methodologyCode
      );
      toast({
        title: `Village profile v${snap.version_number} generated`,
        description: `${snap.village_name} — ${snap.profile_status} (${snap.data_completeness_pct.toFixed(1)}% completeness)`,
        variant: "success",
      });
      await queryClient.invalidateQueries({ queryKey: ["profiles"] });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to generate profile.";
      toast({ title: "Generation failed", description: msg, variant: "destructive" });
    } finally {
      setGeneratingVillage(false);
    }
  };

  const handleGenerateRegionalProfile = async () => {
    if (!selectedRegionId) return;
    setGeneratingRegional(true);
    try {
      const snap = await assessmentService.generateRegionalProfile(selectedRegionId, {
        methodologyVersionCode: methodologyCode,
        includeSynthetic,
      });
      toast({
        title: `Regional profile v${snap.version_number} generated`,
        description: `${snap.region_name} — ${snap.assessed_villages}/${snap.total_villages} villages assessed`,
        variant: "success",
      });
      await queryClient.invalidateQueries({ queryKey: ["profiles", "regional-latest"] });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Regional aggregation failed.";
      toast({ title: "Regional rollup failed", description: msg, variant: "destructive" });
    } finally {
      setGeneratingRegional(false);
    }
  };

  const toOptionalInt = (raw: string): number | null => {
    const trimmed = raw.trim();
    if (!trimmed) return null;
    const n = Number.parseInt(trimmed, 10);
    return Number.isNaN(n) ? null : n;
  };

  const handleCreatePopulation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedVillageId || !popSourceName.trim()) {
      toast({
        title: "Required fields missing",
        description: "Select a village and specify the authoritative source name.",
        variant: "destructive",
      });
      return;
    }
    setSavingPop(true);
    try {
      const yearNum = Number.parseInt(refYear, 10);
      const created = await assessmentService.createPopulation({
        geographic_entity_id: selectedVillageId,
        reference_year: Number.isNaN(yearNum) ? 2024 : yearNum,
        measurement_definition: measDef.trim() || "Village resident baseline",
        total_population: toOptionalInt(totalPop),
        household_count: toOptionalInt(hhCount),
        school_age_population: toOptionalInt(schoolPop),
        healthcare_target_population: toOptionalInt(healthPop),
        drinking_water_households: toOptionalInt(waterHh),
        agricultural_households: toOptionalInt(agriHh),
        source_name: popSourceName.trim(),
        source_type: popSourceType,
        epistemic_classification: popEpistemic,
        is_synthetic: popSourceType === "synthetic_test_fixture",
      });
      toast({
        title: "Population observation recorded",
        description: created.is_outdated
          ? `${created.age_warning ?? "Flagged outdated"}`
          : `Baseline year ${created.reference_year} saved.`,
        variant: created.is_outdated ? "warning" : "success",
      });
      setTotalPop("");
      setHhCount("");
      setSchoolPop("");
      setHealthPop("");
      setWaterHh("");
      setAgriHh("");
      setPopSourceName("");
      setShowPopForm(false);
      await queryClient.invalidateQueries({ queryKey: ["profiles"] });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Could not save population record.";
      toast({ title: "Save failed", description: msg, variant: "destructive" });
    } finally {
      setSavingPop(false);
    }
  };

  const profile = latestProfileQuery.data;

  return (
    <div className="gl-page space-y-6">
      <Card>
        <CardHeader className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <IntelligenceBadge level="village" />
              <Badge>Phase 5 Active</Badge>
              <Badge variant="secondary">Pilot District: Khordha, Odisha</Badge>
            </div>
            <CardTitle className="mt-2.5 flex items-center gap-2 text-xl">
              <Home className="h-5 w-5 text-primary" />
              Village Profiles &amp; Regional Diagnostics
            </CardTitle>
            <CardDescription className="mt-1 max-w-3xl">
              Seven-section village infrastructure profiles, demographic demand tracking, regional
              GP/Block/District aggregations, and live Khordha pilot readiness audit.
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
              <Link to="/app/assessments">Assessments Workspace</Link>
            </Button>
          </div>
        </CardHeader>
      </Card>

      {/* Tabs */}
      <div role="tablist" aria-label="Village profile workspace sections" className="flex flex-wrap gap-2">
        {(
          [
            { key: "village", label: "Village Development Profile" },
            { key: "regional", label: "Regional Profiles" },
            { key: "khordha", label: "Khordha Pilot Readiness" },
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

      {/* Tab 1: Village Profile */}
      {activeTab === "village" ? (
        <div className="space-y-6">
          <Card>
            <CardContent className="flex flex-col gap-3 pt-6 lg:flex-row lg:items-end lg:justify-between">
              <div className="grid flex-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Select Village</label>
                  <select
                    aria-label="Select Village"
                    value={selectedVillageId}
                    onChange={(e) => setSelectedVillageId(e.target.value)}
                    className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                  >
                    {villages.length === 0 ? (
                      <option value="">No villages loaded in database</option>
                    ) : (
                      villages.map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.official_name} {v.lgd_code ? `(LGD ${v.lgd_code})` : ""}{" "}
                          {v.is_synthetic ? "[Synthetic]" : ""}
                        </option>
                      ))
                    )}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Methodology Version</label>
                  <select
                    aria-label="Profile methodology version"
                    value={methodologyCode}
                    onChange={(e) => setMethodologyCode(e.target.value)}
                    className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                  >
                    {(versionsQuery.data ?? []).map((v) => (
                      <option key={v.id} value={v.version_code}>
                        {v.version_code} — {v.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {canManagePopulation && selectedVillageId ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setShowPopForm((prev) => !prev)}
                  >
                    <Users className="h-4 w-4" />
                    {showPopForm ? "Hide Population Form" : "Record Population"}
                  </Button>
                ) : null}
                {canGenerateProfile && selectedVillageId ? (
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => void handleGenerateVillageProfile()}
                    disabled={generatingVillage}
                  >
                    <RefreshCw className={`h-4 w-4 ${generatingVillage ? "animate-spin" : ""}`} />
                    {generatingVillage ? "Generating..." : "Generate / Refresh Snapshot"}
                  </Button>
                ) : null}
              </div>
            </CardContent>
          </Card>

          {showPopForm && canManagePopulation ? (
            <Card className="border-primary/40">
              <CardHeader>
                <CardTitle className="text-base">Record Population &amp; Demand Observation</CardTitle>
                <CardDescription>
                  Preserve reference year and source provenance. Baselines older than 5 years (e.g.,
                  2011 Census) are automatically flagged outdated rather than silently treated as
                  current.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleCreatePopulation} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <label className="mb-1 block text-xs font-medium">Reference Year</label>
                    <Input
                      type="number"
                      value={refYear}
                      onChange={(e) => setRefYear(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Total Population</label>
                    <Input
                      type="number"
                      placeholder="Leave empty if unavailable"
                      value={totalPop}
                      onChange={(e) => setTotalPop(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Household Count</label>
                    <Input
                      type="number"
                      placeholder="Leave empty if unavailable"
                      value={hhCount}
                      onChange={(e) => setHhCount(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">School-Age Population</label>
                    <Input
                      type="number"
                      placeholder="Ages 6-17"
                      value={schoolPop}
                      onChange={(e) => setSchoolPop(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Healthcare Target Pop.</label>
                    <Input
                      type="number"
                      value={healthPop}
                      onChange={(e) => setHealthPop(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Drinking Water HHs</label>
                    <Input
                      type="number"
                      value={waterHh}
                      onChange={(e) => setWaterHh(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Agricultural HHs</label>
                    <Input
                      type="number"
                      value={agriHh}
                      onChange={(e) => setAgriHh(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Source Name</label>
                    <Input
                      placeholder="e.g., District Statistical Handbook 2024"
                      value={popSourceName}
                      onChange={(e) => setPopSourceName(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Source Type</label>
                    <select
                      aria-label="Population source type"
                      value={popSourceType}
                      onChange={(e) =>
                        setPopSourceType(e.target.value as typeof popSourceType)
                      }
                      className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
                    >
                      <option value="official_census">official_census</option>
                      <option value="government_registry">government_registry</option>
                      <option value="district_survey">district_survey</option>
                      <option value="authorized_submission">authorized_submission</option>
                      <option value="estimated">estimated</option>
                      <option value="synthetic_test_fixture">synthetic_test_fixture</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Epistemic Class</label>
                    <select
                      aria-label="Population epistemic class"
                      value={popEpistemic}
                      onChange={(e) =>
                        setPopEpistemic(e.target.value as typeof popEpistemic)
                      }
                      className="h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
                    >
                      <option value="field_surveyed">field_surveyed</option>
                      <option value="official_verified">official_verified</option>
                      <option value="official_outdated">official_outdated</option>
                      <option value="user_submitted">user_submitted</option>
                      <option value="estimated">estimated</option>
                    </select>
                  </div>
                  <div className="sm:col-span-2">
                    <label className="mb-1 block text-xs font-medium">Measurement Definition</label>
                    <Input value={measDef} onChange={(e) => setMeasDef(e.target.value)} />
                  </div>
                  <div className="flex items-end">
                    <Button type="submit" disabled={savingPop}>
                      {savingPop ? "Saving..." : "Save Population Record"}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          ) : null}

          {!selectedVillageId ? (
            <EmptyState
              icon={MapPin}
              title="No villages available in current scope"
              description="Import or enable synthetic geographic fixtures in Geographic Intelligence to profile villages."
            />
          ) : latestProfileQuery.isLoading ? (
            <LoadingState rows={5} />
          ) : !profile ? (
            <EmptyState
              icon={Home}
              title="No village profile snapshot generated yet"
              description="Generate a snapshot to compute inventory, capacity-vs-demand metrics, reliability diagnostics, and historical versioning for this village."
              action={
                canGenerateProfile ? (
                  <Button onClick={() => void handleGenerateVillageProfile()} disabled={generatingVillage}>
                    Generate Village Profile Snapshot
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <div className="space-y-5">
              {/* Profile Header KPIs */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Profile Status &amp; Version</CardDescription>
                    <CardTitle className="flex items-center gap-2 text-lg">
                      <span className="capitalize">{profile.profile_status.replaceAll("_", " ")}</span>
                      <Badge variant="outline">v{profile.version_number}</Badge>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    Methodology: {profile.methodology_version_code} • Generated:{" "}
                    {formatUtcTimestamp(profile.generated_at)}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Data Completeness</CardDescription>
                    <CardTitle className="tabular-nums-mono text-2xl">
                      {profile.data_completeness_pct.toFixed(1)}%
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    Assessed categories: {profile.assessed_categories_count}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Facilities Verified</CardDescription>
                    <CardTitle className="tabular-nums-mono text-2xl">
                      {profile.verified_facilities_count} / {profile.total_facilities_count}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    Verified out of registered village facilities
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Epistemic Confidence</CardDescription>
                    <CardTitle className="flex items-center gap-2 text-lg">
                      <Badge variant="outline" className={confidenceClass(profile.confidence_tier)}>
                        {profile.confidence_tier}
                      </Badge>
                      <span className="tabular-nums-mono text-sm">
                        {(profile.confidence_score * 100).toFixed(1)}%
                      </span>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    Reflects freshness, verification, and missing inputs
                  </CardContent>
                </Card>
              </div>

              {/* 1. Geographic Identity & 5. Population Profile */}
              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <MapPin className="h-4 w-4 text-primary" />
                      1. Geographic Identity
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-1.5 text-xs">
                    <div>
                      Name:{" "}
                      <strong>
                        {String(
                          profile.geographic_identity.village_name ??
                            profile.geographic_identity.official_name ??
                            profile.village_name
                        )}
                      </strong>{" "}
                      • LGD: <code>{String(profile.geographic_identity.lgd_code ?? "N/A")}</code>
                    </div>
                    <div>
                      Hierarchy Path:{" "}
                      {String(
                        profile.geographic_identity.hierarchy_path ??
                          ([
                            profile.geographic_identity.state,
                            profile.geographic_identity.district,
                            profile.geographic_identity.block,
                            profile.geographic_identity.gram_panchayat,
                            profile.geographic_identity.village_name ?? profile.village_name,
                          ]
                            .map((item) =>
                              item && typeof item === "object"
                                ? String(
                                    (item as { official_name?: string; name?: string }).official_name ??
                                      (item as { name?: string }).name ??
                                      ""
                                  )
                                : String(item ?? "")
                            )
                            .filter(Boolean)
                            .join(" › ") ||
                            "—")
                      )}
                    </div>
                    <div>
                      Boundary Geometry:{" "}
                      <span className="capitalize">
                        {String(
                          profile.geographic_identity.geometry_status ??
                            (profile.geographic_identity.boundary_available ? "valid" : "unavailable")
                        )}
                      </span>
                      {profile.geographic_identity.area_sq_km !== null &&
                      profile.geographic_identity.area_sq_km !== undefined
                        ? ` • ${String(profile.geographic_identity.area_sq_km)} sq km`
                        : ""}
                    </div>
                    <div>
                      LGD Status: {String(profile.geographic_identity.lgd_status ?? "unavailable")}
                      {profile.geographic_identity.boundary_source
                        ? ` • Source: ${String(profile.geographic_identity.boundary_source)}`
                        : ""}
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <Users className="h-4 w-4 text-primary" />
                      5. Population &amp; Demand Profile
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-2 text-xs">
                    {(() => {
                      const rawPop = profile.population_profile as Record<string, unknown>;
                      const popObs =
                        rawPop &&
                        (rawPop.total_population !== undefined ||
                          rawPop.reference_year !== undefined ||
                          rawPop.present === true)
                          ? rawPop
                          : (populationListQuery.data?.[0] as Record<string, unknown> | undefined);
                      if (!popObs) {
                        return (
                          <div className="rounded border border-amber-200 bg-amber-50 p-2.5 text-amber-800">
                            No population observation recorded for this village. Demand metrics are marked{" "}
                            <code>insufficient_data</code> rather than defaulted to zero.
                          </div>
                        );
                      }
                      return (
                        <>
                          {popObs.is_outdated ? (
                            <div className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50 p-2.5 text-amber-800">
                              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                              <span>
                                {String(popObs.age_warning ?? "Outdated population baseline")} (
                                <code>{String(popObs.epistemic_classification ?? "official_outdated")}</code>)
                              </span>
                            </div>
                          ) : null}
                          <div className="grid grid-cols-2 gap-2">
                            <div>
                              Reference Year: <strong>{String(popObs.reference_year ?? "Unavailable")}</strong>
                            </div>
                            <div>
                              Total Population:{" "}
                              <strong>
                                {typeof popObs.total_population === "number"
                                  ? popObs.total_population.toLocaleString()
                                  : String(popObs.total_population ?? "Unavailable")}
                              </strong>
                            </div>
                            <div>
                              Households:{" "}
                              <strong>
                                {typeof popObs.household_count === "number"
                                  ? popObs.household_count.toLocaleString()
                                  : String(popObs.household_count ?? "Unavailable")}
                              </strong>
                            </div>
                            <div>
                              School-Age Pop.:{" "}
                              <strong>{String(popObs.school_age_population ?? "Unavailable")}</strong>
                            </div>
                            <div>
                              Water Households:{" "}
                              <strong>{String(popObs.drinking_water_households ?? "Unavailable")}</strong>
                            </div>
                            <div>
                              Source: <strong>{String(popObs.source_name ?? "—")}</strong>
                            </div>
                          </div>
                        </>
                      );
                    })()}
                    {(populationListQuery.data?.length ?? 0) > 0 ? (
                      <div className="pt-1 text-[11px] text-muted-foreground">
                        Recorded population baselines: {populationListQuery.data?.length}
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              </div>

              {/* 2. Infrastructure Inventory & 4. Infrastructure Assessment */}
              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <Building2 className="h-4 w-4 text-primary" />
                      2. Infrastructure Inventory
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-2 text-xs">
                    <div>
                      Registered Facilities: <strong>{profile.total_facilities_count}</strong> • Verified:{" "}
                      <strong>{profile.verified_facilities_count}</strong>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(
                        (profile.infrastructure_inventory.by_category as Record<string, number>) ?? {}
                      ).map(([cat, cnt]) => (
                        <Badge key={cat} variant="outline">
                          {cat}: {cnt}
                        </Badge>
                      ))}
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <ShieldCheck className="h-4 w-4 text-primary" />
                      4. Infrastructure Assessment Summary
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-2 text-xs">
                    <div>
                      Assessed Facilities: <strong>{profile.facility_assessments.length}</strong> • Unassessed:{" "}
                      <strong>
                        {String(profile.infrastructure_assessment.unassessed_facility_count ?? 0)}
                      </strong>
                    </div>
                    {profile.facility_assessments.map((fa) => (
                      <div
                        key={fa.id}
                        className="flex items-center justify-between rounded border border-border/70 px-2.5 py-1.5"
                      >
                        <div>
                          <strong>{fa.facility_name}</strong> ({fa.structural_condition} / {fa.functional_condition})
                        </div>
                        <Badge variant="outline" className={confidenceClass(fa.confidence_tier)}>
                          {fa.condition_score !== null ? `${fa.condition_score.toFixed(1)}` : "N/A"} ({fa.workflow_status})
                        </Badge>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              </div>

              {/* 3. Service Capacity vs Demand */}
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">3. Service Capacity &amp; Demand Coverage</CardTitle>
                  <CardDescription>
                    Every ratio includes its exact formula, input values, sources, limitations, and
                    explicit calculation state.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {profile.calculated_metrics.length === 0 ? (
                    <div className="text-xs text-muted-foreground">No capacity/demand metrics computed.</div>
                  ) : (
                    <div className="grid gap-3 md:grid-cols-2">
                      {profile.calculated_metrics.map((m) => (
                        <div key={m.metric_code} className="rounded-lg border border-border p-3 text-xs space-y-1.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold">{m.metric_name}</span>
                            <Badge variant="outline" className={metricStateClass(m.state)}>
                              {m.state}
                            </Badge>
                          </div>
                          <div className="tabular-nums-mono text-base font-semibold">
                            {m.numeric_value !== null ? `${m.numeric_value} ${m.unit}` : "Insufficient Input Data"}
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            Formula: <code>{m.formula}</code>
                          </div>
                          {m.limitations.length > 0 ? (
                            <ul className="list-disc pl-4 text-[11px] text-amber-700">
                              {m.limitations.map((lim, i) => (
                                <li key={i}>{lim}</li>
                              ))}
                            </ul>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* 6. Data Reliability & 7. History */}
              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">6. Data Reliability &amp; Limitations</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-2 text-xs">
                    <div>
                      Unverified / Pending Facilities:{" "}
                      <strong>{String(profile.data_reliability.unverified_or_pending_facilities ?? 0)}</strong>{" "}
                      • Conflicting Sources:{" "}
                      <strong>{String(profile.data_reliability.conflicting_sources_count ?? 0)}</strong>
                    </div>
                    <div className="rounded border border-border bg-muted/30 p-2.5 text-muted-foreground">
                      {String(
                        profile.data_reliability.accessibility_excluded_note ??
                          "Road-network accessibility & E2SFCA deferred to Phase 6."
                      )}
                    </div>
                    {Array.isArray(profile.data_reliability.missing_inputs) &&
                    profile.data_reliability.missing_inputs.length > 0 ? (
                      <ul className="list-disc pl-4 text-amber-700">
                        {(profile.data_reliability.missing_inputs as string[]).map((item, idx) => (
                          <li key={idx}>{item}</li>
                        ))}
                      </ul>
                    ) : null}
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <History className="h-4 w-4 text-primary" />
                      7. Assessment &amp; Profile History
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-2 text-xs">
                    {(historyQuery.data ?? []).length === 0 ? (
                      <div className="text-muted-foreground">No historical snapshots yet.</div>
                    ) : (
                      (historyQuery.data ?? []).map((h) => (
                        <div
                          key={h.id}
                          className="flex items-center justify-between rounded border border-border/70 px-2.5 py-1.5"
                        >
                          <div>
                            <strong>v{h.version_number}</strong> • {h.methodology_version_code} •{" "}
                            {h.profile_status}
                          </div>
                          <div className="tabular-nums-mono text-muted-foreground">
                            {h.data_completeness_pct.toFixed(1)}% • {h.confidence_tier}
                          </div>
                        </div>
                      ))
                    )}
                  </CardContent>
                </Card>
              </div>
            </div>
          )}
        </div>
      ) : null}

      {/* Tab 2: Regional Profiles */}
      {activeTab === "regional" ? (
        <div className="space-y-6">
          <Card>
            <CardContent className="flex flex-col gap-3 pt-6 sm:flex-row sm:items-end sm:justify-between">
              <div className="flex-1">
                <label className="mb-1 block text-xs font-medium">
                  Select Region (Gram Panchayat / Block / Sub-District / District / State)
                </label>
                <select
                  aria-label="Select Region"
                  value={selectedRegionId}
                  onChange={(e) => setSelectedRegionId(e.target.value)}
                  className="h-9 w-full rounded-md border border-input bg-background px-2.5 text-sm"
                >
                  {regionalEntities.length === 0 ? (
                    <option value="">No regional entities loaded</option>
                  ) : (
                    regionalEntities.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.official_name} ({r.admin_level}) {r.is_synthetic ? "[Synthetic]" : ""}
                      </option>
                    ))
                  )}
                </select>
              </div>
              {canGenerateProfile && selectedRegionId ? (
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void handleGenerateRegionalProfile()}
                  disabled={generatingRegional}
                >
                  <Layers className="h-4 w-4" />
                  {generatingRegional ? "Aggregating..." : "Generate Regional Rollup"}
                </Button>
              ) : null}
            </CardContent>
          </Card>

          {!selectedRegionId ? (
            <EmptyState
              icon={Layers}
              title="No regional hierarchy loaded"
              description="Import or enable geographic entities above village level to inspect regional aggregations."
            />
          ) : regionalProfileQuery.isLoading ? (
            <LoadingState rows={4} />
          ) : regionalProfileQuery.isError ? (
            <ErrorState
              title="Regional aggregation unavailable"
              message={
                regionalProfileQuery.error instanceof ApiClientError
                  ? regionalProfileQuery.error.message
                  : "Permission or regional data missing."
              }
              onRetry={() => void regionalProfileQuery.refetch()}
            />
          ) : regionalProfileQuery.data ? (
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Total Child Villages</CardDescription>
                    <CardTitle className="tabular-nums-mono text-2xl">
                      {regionalProfileQuery.data.total_villages}
                    </CardTitle>
                  </CardHeader>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Assessed / Partial</CardDescription>
                    <CardTitle className="tabular-nums-mono text-2xl">
                      {regionalProfileQuery.data.assessed_villages} /{" "}
                      {regionalProfileQuery.data.partially_assessed_villages}
                    </CardTitle>
                  </CardHeader>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Unassessed Villages</CardDescription>
                    <CardTitle className="tabular-nums-mono text-2xl">
                      {regionalProfileQuery.data.unassessed_villages}
                    </CardTitle>
                  </CardHeader>
                </Card>
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Regional Data Completeness</CardDescription>
                    <CardTitle className="tabular-nums-mono text-2xl">
                      {regionalProfileQuery.data.data_completeness_pct.toFixed(1)}%
                    </CardTitle>
                  </CardHeader>
                </Card>
              </div>
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">
                    {regionalProfileQuery.data.region_name} ({regionalProfileQuery.data.admin_level}) — v
                    {regionalProfileQuery.data.version_number}
                  </CardTitle>
                  <CardDescription>{regionalProfileQuery.data.aggregation_method_note}</CardDescription>
                </CardHeader>
                <CardContent className="grid gap-4 md:grid-cols-3 text-xs">
                  <div>
                    <div className="font-semibold mb-1">Condition Distribution</div>
                    <pre className="rounded bg-muted/40 p-2">
                      {JSON.stringify(regionalProfileQuery.data.condition_distribution, null, 2)}
                    </pre>
                  </div>
                  <div>
                    <div className="font-semibold mb-1">Operational Distribution</div>
                    <pre className="rounded bg-muted/40 p-2">
                      {JSON.stringify(regionalProfileQuery.data.operational_distribution, null, 2)}
                    </pre>
                  </div>
                  <div>
                    <div className="font-semibold mb-1">Confidence Distribution</div>
                    <pre className="rounded bg-muted/40 p-2">
                      {JSON.stringify(regionalProfileQuery.data.confidence_distribution, null, 2)}
                    </pre>
                  </div>
                </CardContent>
              </Card>
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Tab 3: Khordha Pilot Readiness */}
      {activeTab === "khordha" ? (
        khordhaQuery.isLoading ? (
          <LoadingState rows={5} />
        ) : khordhaQuery.isError ? (
          <ErrorState
            title="Could not load Khordha pilot readiness"
            message="Please retry querying pilot readiness."
            onRetry={() => void khordhaQuery.refetch()}
          />
        ) : khordhaQuery.data ? (
          <div className="space-y-6">
            <Card className="border-amber-200 bg-amber-50/40">
              <CardHeader>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge>District LGD {khordhaQuery.data.district_lgd_code}</Badge>
                  <Badge variant="outline">Odisha State LGD {khordhaQuery.data.state_lgd_code}</Badge>
                  <Badge variant="secondary">{khordhaQuery.data.selection_status}</Badge>
                </div>
                <CardTitle className="text-lg">
                  {khordhaQuery.data.pilot_district} District, {khordhaQuery.data.pilot_state}
                </CardTitle>
                <CardDescription className="text-amber-950">
                  {khordhaQuery.data.honest_status_note}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div>
                  Scope Reference: <strong>10 CD Blocks</strong> • ~{khordhaQuery.data.approximate_gp_count}{" "}
                  GPs • {khordhaQuery.data.approximate_village_count_range}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {khordhaQuery.data.known_cd_blocks.map((blk) => (
                    <Badge key={blk} variant="outline" className="bg-white">
                      {blk}
                    </Badge>
                  ))}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Database className="h-4 w-4 text-primary" />
                  Live Database Readiness Counts (Non-Fabricated Verification)
                </CardTitle>
              </CardHeader>
              <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {Object.entries(khordhaQuery.data.database_counts).map(([k, v]) => (
                  <div key={k} className="rounded border border-border bg-muted/20 p-3">
                    <div className="text-[11px] text-muted-foreground">{k.replaceAll("_", " ")}</div>
                    <div className="tabular-nums-mono mt-1 text-xl font-semibold">{v}</div>
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Onboarding Checklist &amp; Public vs Restricted Sources</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid gap-2 md:grid-cols-2">
                  {khordhaQuery.data.readiness_checklist.map((item) => (
                    <div key={item.step} className="flex items-start gap-2 rounded border border-border p-3 text-xs">
                      <CheckCircle2
                        className={`mt-0.5 h-4 w-4 shrink-0 ${
                          item.status === "completed" ? "text-emerald-600" : "text-amber-600"
                        }`}
                      />
                      <div>
                        <div className="font-semibold">{item.step}</div>
                        <div className="text-muted-foreground">{item.detail}</div>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="space-y-2">
                  {khordhaQuery.data.data_sources.map((src) => (
                    <div key={src.source_code} className="rounded border border-border p-3 text-xs space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold">{src.source_name}</span>
                        <div className="flex items-center gap-2">
                          <Badge variant="outline" className={sourceAvailabilityClass(src.availability_status)}>
                            {src.availability_status}
                          </Badge>
                          <Badge variant="secondary" className="tabular-nums-mono">
                            Imported: {src.imported_record_count}
                          </Badge>
                        </div>
                      </div>
                      <div className="text-muted-foreground">
                        {src.authority} • Vintage: {src.publication_vintage} • Coverage: {src.coverage}
                      </div>
                      <div className="text-amber-800">Limitations: {src.limitations}</div>
                      <div className="text-primary">Next Step: {src.onboarding_action}</div>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </div>
        ) : null
      ) : null}
    </div>
  );
}
