import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, FileBarChart, ShieldAlert } from "lucide-react";

import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError } from "@/services/apiClient";
import { geoService } from "@/services/geoService";
import { reportingService, type DevelopmentReport } from "@/services/reportingService";
import type { AdminLevel } from "@/types/api";

const REPORT_SCOPES: Array<{
  label: string;
  type: "district" | "block" | "gram_panchayat" | "village";
  description: string;
}> = [
  {
    label: "District Development Report",
    type: "district",
    description: "District overview, gaps, and data-quality limitations.",
  },
  {
    label: "Block Development Report",
    type: "block",
    description: "Block-level comparisons from persisted regional gap rollups.",
  },
  {
    label: "Gram Panchayat Development Report",
    type: "gram_panchayat",
    description: "Gram Panchayat comparisons from persisted regional gap rollups.",
  },
  {
    label: "Village Development Report",
    type: "village",
    description: "Entity-specific village population, facilities, gaps, and recommendations.",
  },
];

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "Unavailable";
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${k.replaceAll("_", " ")}: ${v === null || v === undefined ? "Unavailable" : String(v)}`)
      .join(", ");
  }
  return String(value);
}

export function ReportsPage() {
  const [selectedScopeType, setSelectedScopeType] = React.useState<
    "district" | "block" | "gram_panchayat" | "village"
  >("district");
  const [selectedEntityId, setSelectedEntityId] = React.useState<string>("");
  const [exportError, setExportError] = React.useState<string | null>(null);
  const [exportingFormat, setExportingFormat] = React.useState<string | null>(null);

  const entitiesQuery = useQuery({
    queryKey: ["report-scope-entities", selectedScopeType],
    queryFn: () =>
      geoService.searchEntities({
        adminLevel: selectedScopeType as AdminLevel,
        pageSize: 100,
      }),
  });

  React.useEffect(() => {
    setSelectedEntityId("");
    setExportError(null);
  }, [selectedScopeType]);

  React.useEffect(() => {
    if (
      selectedScopeType === "village" &&
      !selectedEntityId &&
      entitiesQuery.data?.items?.length
    ) {
      setSelectedEntityId(entitiesQuery.data.items[0].id);
    }
  }, [entitiesQuery.data, selectedEntityId, selectedScopeType]);

  const canFetchReport = selectedScopeType !== "village" || Boolean(selectedEntityId);

  const reportQuery = useQuery({
    queryKey: ["development-report", selectedScopeType, selectedEntityId || null],
    enabled: canFetchReport,
    queryFn: () =>
      reportingService.get(selectedScopeType, selectedEntityId || undefined),
  });

  const handleDownload = async (
    scopeType: "district" | "block" | "gram_panchayat" | "village",
    format: "excel" | "pdf",
    scopeId?: string
  ) => {
    setExportError(null);
    setExportingFormat(`${scopeType}:${format}`);
    try {
      if (format === "excel") {
        await reportingService.downloadExcel(scopeType, scopeId);
      } else {
        await reportingService.downloadPdf(scopeType, scopeId);
      }
    } catch (err) {
      setExportError(
        err instanceof ApiClientError
          ? err.message
          : `Could not export ${format.toUpperCase()} report.`
      );
    } finally {
      setExportingFormat(null);
    }
  };

  const report = reportQuery.data as DevelopmentReport | undefined;

  return (
    <div className="gl-page space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wider text-primary">Phase 10</p>
        <h2 className="mt-1 text-xl font-semibold">Development Reports</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          Structured reports generated from existing database records. Missing data is not
          substituted.
        </p>
      </div>

      {exportError ? (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
        >
          {exportError}
        </div>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        {REPORT_SCOPES.map((scope) => {
          const isSelected = selectedScopeType === scope.type;
          const activeScopeId = isSelected && selectedEntityId ? selectedEntityId : undefined;
          const needsVillageSelection = scope.type === "village" && !activeScopeId;
          return (
            <Card
              key={scope.type}
              className={isSelected ? "border-primary/60 ring-1 ring-primary/20" : undefined}
            >
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <FileBarChart className="h-4 w-4 text-primary" />
                    {scope.label}
                  </CardTitle>
                  {isSelected ? <Badge>Active</Badge> : null}
                </div>
                <CardDescription>{scope.description}</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant={isSelected ? "default" : "secondary"}
                  size="sm"
                  onClick={() => setSelectedScopeType(scope.type)}
                >
                  Select scope
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={needsVillageSelection || exportingFormat === `${scope.type}:excel`}
                  onClick={() => void handleDownload(scope.type, "excel", activeScopeId)}
                >
                  <Download className="h-3.5 w-3.5" />
                  Download Excel
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={needsVillageSelection || exportingFormat === `${scope.type}:pdf`}
                  onClick={() => void handleDownload(scope.type, "pdf", activeScopeId)}
                >
                  <Download className="h-3.5 w-3.5" />
                  PDF
                </Button>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle className="text-base">Report scope filter</CardTitle>
              <CardDescription>
                Choose a specific authorized entity or view all authorized records for{" "}
                {selectedScopeType.replaceAll("_", " ")}.
              </CardDescription>
            </div>
            <select
              aria-label="Report entity filter"
              className="h-9 min-w-56 rounded-md border border-input bg-card px-3 text-xs text-foreground"
              value={selectedEntityId}
              onChange={(event) => setSelectedEntityId(event.target.value)}
            >
              {selectedScopeType !== "village" ? (
                <option value="">All authorized {selectedScopeType.replaceAll("_", " ")}s</option>
              ) : (
                <option value="">Select a village</option>
              )}
              {(entitiesQuery.data?.items ?? []).map((entity) => (
                <option key={entity.id} value={entity.id}>
                  {entity.official_name}
                  {entity.lgd_code ? ` (LGD ${entity.lgd_code})` : ""}
                </option>
              ))}
            </select>
          </div>
        </CardHeader>
      </Card>

      {!canFetchReport ? (
        <Card>
          <CardContent className="py-6 text-xs text-muted-foreground">
            Select an authorized village entity above to preview and export its village development
            report.
          </CardContent>
        </Card>
      ) : reportQuery.isLoading ? (
        <LoadingState rows={5} />
      ) : reportQuery.isError ? (
        <ErrorState
          message={
            reportQuery.error instanceof ApiClientError
              ? reportQuery.error.message
              : "Development report data could not be loaded."
          }
          code="REPORT_UNAVAILABLE"
          onRetry={() => void reportQuery.refetch()}
        />
      ) : report ? (
        <Card>
          <CardHeader>
            <CardTitle>{report.report_type}</CardTitle>
            <CardDescription>
              {report.scope.name ?? report.scope.level}
              {report.scope.lgd_code ? `, LGD ${report.scope.lgd_code}` : ""}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {report.summary ? (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {Object.entries(report.summary).map(([key, value]) => (
                  <div
                    key={key}
                    className="rounded-md border border-border bg-background p-3 text-xs"
                  >
                    <div className="capitalize text-muted-foreground">
                      {key.replaceAll("_", " ")}
                    </div>
                    <div className="mt-1 font-semibold tabular-nums">{formatValue(value)}</div>
                  </div>
                ))}
              </div>
            ) : null}

            {report.regional_summaries?.length ? (
              <div className="overflow-x-auto rounded-md border border-border">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2 font-medium">Region</th>
                      <th className="px-3 py-2 font-medium">LGD</th>
                      <th className="px-3 py-2 font-medium">Villages</th>
                      <th className="px-3 py-2 font-medium">Affected</th>
                      <th className="px-3 py-2 font-medium">Confirmed Gaps</th>
                      <th className="px-3 py-2 font-medium">Suspected Gaps</th>
                      <th className="px-3 py-2 font-medium">Completeness %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.regional_summaries.map((row, idx) => (
                      <tr key={`${String(row.lgd_code ?? idx)}-${idx}`} className="border-b border-border/60 last:border-0">
                        <td className="px-3 py-2 font-medium">{String(row.region_name ?? "—")}</td>
                        <td className="px-3 py-2 tabular-nums">{String(row.lgd_code ?? "—")}</td>
                        <td className="px-3 py-2 tabular-nums">{String(row.total_villages ?? "—")}</td>
                        <td className="px-3 py-2 tabular-nums">{String(row.affected_villages ?? "—")}</td>
                        <td className="px-3 py-2 tabular-nums">{String(row.confirmed_gaps ?? "—")}</td>
                        <td className="px-3 py-2 tabular-nums">{String(row.suspected_gaps ?? "—")}</td>
                        <td className="px-3 py-2 tabular-nums">{String(row.data_completeness_pct ?? "—")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}

            {(report.evidence_and_limitations ?? report.limitations)?.length ? (
              <div className="rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground">
                <p className="mb-1 flex items-center gap-1.5 font-medium text-foreground">
                  <ShieldAlert className="h-3.5 w-3.5 text-primary" />
                  Evidence &amp; Limitations
                </p>
                <ul className="list-disc space-y-1 pl-4">
                  {(report.evidence_and_limitations ?? report.limitations ?? []).map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
