import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Database,
  History,
  Layers,
  MapPin,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import * as React from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { toast } from "@/hooks/useToast";
import { formatUtcTimestamp } from "@/lib/utils";
import { ApiClientError } from "@/services/apiClient";
import { infraService } from "@/services/infraService";
import type {
  FacilityDetailResponse,
  InfrastructureCategoryItem,
  InfraVerificationStatus,
  OperationalStatus,
  PhysicalCondition,
} from "@/types/api";

export interface FacilityDetailDrawerProps {
  facilityId: string | null;
  categories: InfrastructureCategoryItem[];
  onClose: () => void;
  onUpdated: () => void;
}

export function FacilityDetailDrawer({
  facilityId,
  categories,
  onClose,
  onUpdated,
}: FacilityDetailDrawerProps) {
  const { hasPermission } = useAuth();
  const canUpdate = hasPermission("infra:update");
  const canVerify = hasPermission("infra:verify");

  const [detail, setDetail] = React.useState<FacilityDetailResponse | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const [opStatus, setOpStatus] = React.useState<OperationalStatus>("unknown");
  const [opNotes, setOpNotes] = React.useState("");
  const [condGrade, setCondGrade] = React.useState<PhysicalCondition>("not_assessed");
  const [condNotes, setCondNotes] = React.useState("");
  const [reviewNotes, setReviewNotes] = React.useState("");
  const [verifChoice, setVerifChoice] = React.useState<InfraVerificationStatus>("verified");
  const [capacityInputs, setCapacityInputs] = React.useState<Record<string, string>>({});
  const [hhServed, setHhServed] = React.useState("");
  const [popServed, setPopServed] = React.useState("");
  const [saving, setSaving] = React.useState(false);

  const loadDetail = React.useCallback(async () => {
    if (!facilityId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await infraService.getFacility(facilityId);
      setDetail(res);
      setOpStatus(res.operational_status);
      setOpNotes(res.operational_notes ?? "");
      setCondGrade(res.physical_condition);
      setCondNotes(res.condition_notes ?? "");
      const capMap: Record<string, string> = {};
      for (const m of res.capacity_metrics) {
        capMap[m.metric_key] =
          m.numeric_value !== null ? String(m.numeric_value) : (m.text_value ?? "");
      }
      setCapacityInputs(capMap);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to load facility detail.");
    } finally {
      setLoading(false);
    }
  }, [facilityId]);

  React.useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  if (!facilityId) return null;

  const category = categories.find((c) => c.id === detail?.category_id);
  const metricDefs = category?.capacity_metrics_schema ?? [];

  const runAction = async (fn: () => Promise<FacilityDetailResponse>, msg: string) => {
    setSaving(true);
    try {
      const updated = await fn();
      setDetail(updated);
      toast({ title: msg, variant: "success" });
      onUpdated();
    } catch (err) {
      toast({
        title: "Update failed",
        description: err instanceof ApiClientError ? err.message : "Action rejected.",
        variant: "destructive",
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Facility Detail Inspector"
      className="fixed inset-0 z-50 flex justify-end bg-slate-950/50 backdrop-blur-sm"
    >
      <div className="h-full w-full max-w-2xl overflow-y-auto border-l border-border bg-background p-5 shadow-xl">
        <div className="mb-4 flex items-start justify-between gap-3 border-b border-border pb-3">
          <div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="outline">{detail?.category_name ?? "Facility"}</Badge>
              {detail?.is_synthetic ? <Badge variant="warning">SYNTHETIC</Badge> : null}
              {detail?.has_conflicting_sources ? (
                <Badge variant="destructive">CONFLICTING SOURCES</Badge>
              ) : null}
            </div>
            <h2 className="mt-1.5 text-lg font-semibold">
              {detail?.facility_name ?? "Loading facility..."}
            </h2>
            {detail ? (
              <p className="text-xs text-muted-foreground">
                {detail.facility_type_name} · {detail.geographic_entity.official_name} (
                {detail.geographic_entity.admin_level})
                {detail.geographic_entity.lgd_code
                  ? ` · LGD ${detail.geographic_entity.lgd_code}`
                  : ""}
              </p>
            ) : null}
          </div>
          <Button type="button" variant="ghost" size="icon" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </Button>
        </div>

        {loading ? <p className="text-xs text-muted-foreground">Loading facility record...</p> : null}
        {errorMsg ? <p className="text-xs text-red-600">{errorMsg}</p> : null}

        {detail ? (
          <div className="space-y-4 text-xs">
            {/* General & Data Quality */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  <MapPin className="h-3.5 w-3.5 text-primary" /> General &amp; Data Quality
                </CardTitle>
              </CardHeader>
              <CardContent className="grid gap-2 sm:grid-cols-3">
                <div>
                  <span className="text-muted-foreground">Ownership:</span>{" "}
                  <strong className="capitalize">{detail.ownership_type}</strong>
                </div>
                <div>
                  <span className="text-muted-foreground">External ID:</span>{" "}
                  <span className="tabular-nums-mono font-medium">
                    {detail.external_identifier || "Unavailable"}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground">Coordinates:</span>{" "}
                  <span className="tabular-nums-mono">
                    {detail.latitude !== null && detail.longitude !== null
                      ? `${detail.latitude.toFixed(4)}, ${detail.longitude.toFixed(4)}`
                      : "Unavailable"}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground">Verification:</span>{" "}
                  <Badge variant={detail.verification_status === "verified" ? "default" : "warning"}>
                    {detail.verification_status}
                  </Badge>
                </div>
                <div>
                  <span className="text-muted-foreground">Classification:</span>{" "}
                  <span className="font-medium">{detail.epistemic_classification}</span>
                </div>
                <div>
                  <span className="text-muted-foreground">Data Quality:</span>{" "}
                  <Badge variant="outline">{detail.data_quality_status}</Badge>
                </div>
                {detail.data_quality_issues.length > 0 ? (
                  <div className="sm:col-span-3 flex flex-wrap items-center gap-1 pt-1">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                    {detail.data_quality_issues.map((issue) => (
                      <Badge key={issue} variant="outline" className="text-[10px]">
                        {issue}
                      </Badge>
                    ))}
                  </div>
                ) : null}
              </CardContent>
            </Card>

            {/* Operational Status vs Physical Condition (Separated) */}
            <div className="grid gap-3 sm:grid-cols-2">
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-1.5 text-xs font-semibold">
                    <Activity className="h-3.5 w-3.5 text-primary" /> Operational Status
                  </CardTitle>
                  <CardDescription className="text-[11px]">
                    Independent of existence and physical condition.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2">
                  <select
                    aria-label="Operational status update"
                    disabled={!canUpdate || saving}
                    value={opStatus}
                    onChange={(e) => setOpStatus(e.target.value as OperationalStatus)}
                    className="h-8 w-full rounded-md border border-input bg-card px-2 text-xs"
                  >
                    <option value="unknown">Unknown</option>
                    <option value="operational">Operational</option>
                    <option value="partially_operational">Partially Operational</option>
                    <option value="temporarily_non_operational">Temporarily Non-Operational</option>
                    <option value="permanently_closed">Permanently Closed</option>
                    <option value="under_construction">Under Construction</option>
                  </select>
                  <Input
                    value={opNotes}
                    disabled={!canUpdate || saving}
                    onChange={(e) => setOpNotes(e.target.value)}
                    placeholder="Operational notes..."
                    className="h-8 text-xs"
                  />
                  {canUpdate ? (
                    <Button
                      type="button"
                      size="sm"
                      disabled={saving}
                      onClick={() =>
                        void runAction(
                          () =>
                            infraService.updateOperationalStatus(detail.id, {
                              operational_status: opStatus,
                              operational_notes: opNotes || null,
                            }),
                          "Operational status updated"
                        )
                      }
                    >
                      Save Operational Status
                    </Button>
                  ) : null}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-1.5 text-xs font-semibold">
                    <Layers className="h-3.5 w-3.5 text-primary" /> Physical Condition
                  </CardTitle>
                  <CardDescription className="text-[11px]">
                    Recorded independently without inferring from status.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2">
                  <select
                    aria-label="Physical condition update"
                    disabled={!canUpdate || saving}
                    value={condGrade}
                    onChange={(e) => setCondGrade(e.target.value as PhysicalCondition)}
                    className="h-8 w-full rounded-md border border-input bg-card px-2 text-xs"
                  >
                    <option value="not_assessed">Not Assessed</option>
                    <option value="good">Good</option>
                    <option value="fair">Fair</option>
                    <option value="poor">Poor</option>
                    <option value="critical">Critical</option>
                  </select>
                  <Input
                    value={condNotes}
                    disabled={!canUpdate || saving}
                    onChange={(e) => setCondNotes(e.target.value)}
                    placeholder="Condition assessment notes..."
                    className="h-8 text-xs"
                  />
                  {canUpdate ? (
                    <Button
                      type="button"
                      size="sm"
                      disabled={saving}
                      onClick={() =>
                        void runAction(
                          () =>
                            infraService.updatePhysicalCondition(detail.id, {
                              physical_condition: condGrade,
                              condition_notes: condNotes || null,
                            }),
                          "Physical condition updated"
                        )
                      }
                    >
                      Save Physical Condition
                    </Button>
                  ) : null}
                </CardContent>
              </Card>
            </div>

            {/* Category Capacity Metrics */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-semibold">
                  Capacity Metrics ({detail.category_name})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {metricDefs.length === 0 ? (
                  <p className="text-muted-foreground">No structured capacity schema defined.</p>
                ) : (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {metricDefs.map((def) => (
                      <div key={def.key}>
                        <label className="block text-[11px] font-medium">
                          {def.label} {def.unit ? `(${def.unit})` : ""}
                        </label>
                        <Input
                          disabled={!canUpdate || saving}
                          value={capacityInputs[def.key] ?? ""}
                          onChange={(e) =>
                            setCapacityInputs((p) => ({ ...p, [def.key]: e.target.value }))
                          }
                          placeholder="Unknown"
                          className="mt-0.5 h-8 text-xs"
                        />
                      </div>
                    ))}
                  </div>
                )}
                {canUpdate && metricDefs.length > 0 ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={saving}
                    onClick={() => {
                      const metrics = metricDefs
                        .map((def) => {
                          const raw = capacityInputs[def.key]?.trim();
                          if (!raw) return null;
                          return def.value_type === "string"
                            ? { metric_key: def.key, text_value: raw, unit: def.unit ?? undefined }
                            : {
                                metric_key: def.key,
                                numeric_value: Number(raw),
                                unit: def.unit ?? undefined,
                              };
                        })
                        .filter((x): x is NonNullable<typeof x> => x !== null);
                      void runAction(
                        () => infraService.upsertCapacity(detail.id, { metrics }),
                        "Capacity metrics saved"
                      );
                    }}
                  >
                    Save Capacity Metrics
                  </Button>
                ) : null}
              </CardContent>
            </Card>

            {/* Service Coverage */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs font-semibold">
                  <Users className="h-3.5 w-3.5 text-primary" /> Reported Service Coverage
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {detail.service_coverages.length === 0 ? (
                  <p className="text-muted-foreground">No service coverage records recorded yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {detail.service_coverages.map((cov) => (
                      <div
                        key={cov.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-border px-2.5 py-1.5"
                      >
                        <span>
                          HH: <strong>{cov.households_served ?? "—"}</strong> · Pop:{" "}
                          <strong>{cov.population_served ?? "—"}</strong> · Basis:{" "}
                          {cov.coverage_basis}
                        </span>
                        <span className="text-[11px] text-muted-foreground">
                          {cov.source_name || "Reported"}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
                {canUpdate ? (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Input
                      type="number"
                      min={0}
                      placeholder="Households served"
                      value={hhServed}
                      onChange={(e) => setHhServed(e.target.value)}
                      className="h-8 w-36 text-xs"
                    />
                    <Input
                      type="number"
                      min={0}
                      placeholder="Population served"
                      value={popServed}
                      onChange={(e) => setPopServed(e.target.value)}
                      className="h-8 w-36 text-xs"
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={saving || (!hhServed.trim() && !popServed.trim())}
                      onClick={() =>
                        void runAction(
                          () =>
                            infraService.addCoverage(detail.id, {
                              households_served: hhServed.trim() ? Number(hhServed) : null,
                              population_served: popServed.trim() ? Number(popServed) : null,
                              coverage_basis: "reported",
                            }),
                          "Service coverage added"
                        )
                      }
                    >
                      Add Coverage
                    </Button>
                  </div>
                ) : null}
              </CardContent>
            </Card>

            {/* Verification Action (infra:verify only) */}
            {canVerify ? (
              <Card className="border-primary/40">
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-1.5 text-xs font-semibold">
                    <ShieldCheck className="h-3.5 w-3.5 text-primary" /> Authorized Verification Sign-Off
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  <div className="flex flex-wrap gap-2">
                    <select
                      aria-label="Verification status"
                      value={verifChoice}
                      onChange={(e) => setVerifChoice(e.target.value as InfraVerificationStatus)}
                      className="h-8 rounded-md border border-input bg-card px-2 text-xs"
                    >
                      <option value="verified">Mark Verified</option>
                      <option value="rejected">Reject Observation</option>
                      <option value="outdated">Mark Outdated</option>
                    </select>
                    <Input
                      value={reviewNotes}
                      onChange={(e) => setReviewNotes(e.target.value)}
                      placeholder="Verification review notes..."
                      className="h-8 flex-1 text-xs"
                    />
                    <Button
                      type="button"
                      size="sm"
                      disabled={saving}
                      onClick={() =>
                        void runAction(
                          () =>
                            infraService.verifyFacility(detail.id, {
                              verification_status: verifChoice,
                              review_notes: reviewNotes || null,
                            }),
                          `Facility marked ${verifChoice}`
                        )
                      }
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Apply Decision
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ) : null}

            {/* Provenance Records */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs font-semibold">
                  <Database className="h-3.5 w-3.5 text-primary" /> Source Provenance &amp;
                  Observations ({detail.provenance_records.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {detail.provenance_records.map((p) => (
                  <div
                    key={p.id}
                    className={`rounded border p-2.5 ${
                      p.is_conflicting ? "border-red-300 bg-red-50/40" : "border-border"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <strong>{p.source_name}</strong>
                      <div className="flex gap-1">
                        <Badge variant="outline" className="text-[10px]">
                          {p.epistemic_classification}
                        </Badge>
                        <Badge variant={p.is_conflicting ? "destructive" : "secondary"} className="text-[10px]">
                          {p.is_conflicting ? "conflict" : p.verification_status}
                        </Badge>
                      </div>
                    </div>
                    {p.conflict_notes ? (
                      <p className="mt-1 text-[11px] text-red-700">{p.conflict_notes}</p>
                    ) : null}
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      Method: {p.ingestion_method} · Recorded: {formatUtcTimestamp(p.created_at)}
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>

            {/* Change History */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs font-semibold">
                  <History className="h-3.5 w-3.5 text-primary" /> Facility Change History (
                  {detail.history.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-1.5">
                {detail.history.map((h) => (
                  <div key={h.id} className="rounded border border-border px-2.5 py-1.5 text-[11px]">
                    <div className="flex justify-between font-medium">
                      <span className="capitalize">{h.change_type.replace(/_/g, " ")}</span>
                      <span className="tabular-nums-mono text-muted-foreground">
                        {formatUtcTimestamp(h.changed_at)}
                      </span>
                    </div>
                    {h.reason ? <p className="text-muted-foreground">{h.reason}</p> : null}
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>
        ) : null}
      </div>
    </div>
  );
}
