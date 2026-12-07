import { AlertCircle, CheckCircle2, FileUp, X } from "lucide-react";
import * as React from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { toast } from "@/hooks/useToast";
import { ApiClientError } from "@/services/apiClient";
import { geoService } from "@/services/geoService";
import type { DataSourceListItem, GeoIngestionBatchDetailResponse } from "@/types/api";

export interface GeoIngestionModalProps {
  open: boolean;
  sources: DataSourceListItem[];
  onClose: () => void;
  onCommitted: () => void;
}

export function GeoIngestionModal({ open, sources, onClose, onCommitted }: GeoIngestionModalProps) {
  const [file, setFile] = React.useState<File | null>(null);
  const [dataSourceCode, setDataSourceCode] = React.useState("synthetic_test_fixture");
  const [mode, setMode] = React.useState<"validate_only" | "commit">("validate_only");
  const [defaultAdminLevel, setDefaultAdminLevel] = React.useState("");
  const [sourceCrsOverride, setSourceCrsOverride] = React.useState("");
  const [isSynthetic, setIsSynthetic] = React.useState(true);
  const [allowRepair, setAllowRepair] = React.useState(true);
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [result, setResult] = React.useState<GeoIngestionBatchDetailResponse | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setErrorMsg("Select a .geojson, .json, Shapefile .zip, or .gpkg file to upload.");
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const resp = await geoService.uploadDataset({
        file,
        dataSourceCode,
        mode,
        defaultAdminLevel: defaultAdminLevel || undefined,
        isSynthetic,
        allowGeometryRepair: allowRepair,
        sourceCrsOverride: sourceCrsOverride || undefined,
      });
      setResult(resp);
      toast({
        title: mode === "commit" ? "Geographic dataset imported" : "Validation report ready",
        description: `${resp.batch.valid_records}/${resp.batch.total_records} valid (${resp.batch.rejected_records} rejected).`,
        variant: resp.batch.rejected_records === 0 ? "success" : "warning",
      });
      if (mode === "commit") {
        onCommitted();
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Geographic ingestion failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Import Geographic Dataset"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
    >
      <Card className="max-h-[90vh] w-full max-w-2xl overflow-y-auto">
        <CardHeader className="flex flex-row items-start justify-between gap-4 border-b border-border pb-4">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileUp className="h-4 w-4 text-primary" />
              Geographic Dataset Ingestion &amp; Validation
            </CardTitle>
            <CardDescription className="mt-1 text-xs">
              Upload GeoJSON, zipped ESRI Shapefile (.zip), or GeoPackage (.gpkg). Every import
              preserves provenance, CRS checks, LGD formatting, and per-row rejections.
            </CardDescription>
          </div>
          <Button type="button" variant="ghost" size="icon" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </Button>
        </CardHeader>

        <CardContent className="space-y-4 pt-4">
          <form onSubmit={handleSubmit} className="space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="geo-upload-file" className="block font-medium text-foreground">
                  Dataset File (.geojson, .zip, .gpkg)
                </label>
                <input
                  id="geo-upload-file"
                  type="file"
                  accept=".geojson,.json,.zip,.gpkg"
                  onChange={(ev) => setFile(ev.target.files?.[0] ?? null)}
                  className="mt-1 block w-full rounded-md border border-input bg-card px-2.5 py-1.5 text-xs"
                />
              </div>

              <div>
                <label htmlFor="geo-data-source" className="block font-medium text-foreground">
                  Source Provenance
                </label>
                <select
                  id="geo-data-source"
                  value={dataSourceCode}
                  onChange={(ev) => {
                    const code = ev.target.value;
                    setDataSourceCode(code);
                    if (code === "synthetic_test_fixture") {
                      setIsSynthetic(true);
                    }
                  }}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                >
                  {sources.map((src) => (
                    <option key={src.code} value={src.code}>
                      {src.name} ({src.default_epistemic_tier})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="geo-mode" className="block font-medium text-foreground">
                  Execution Mode
                </label>
                <select
                  id="geo-mode"
                  value={mode}
                  onChange={(ev) => setMode(ev.target.value as "validate_only" | "commit")}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                >
                  <option value="validate_only">Validate Only (Dry Run)</option>
                  <option value="commit">Validate &amp; Commit to PostGIS</option>
                </select>
              </div>

              <div>
                <label htmlFor="geo-default-level" className="block font-medium text-foreground">
                  Default Level (optional)
                </label>
                <select
                  id="geo-default-level"
                  value={defaultAdminLevel}
                  onChange={(ev) => setDefaultAdminLevel(ev.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                >
                  <option value="">Detect from feature attributes</option>
                  <option value="state">State / UT</option>
                  <option value="district">District</option>
                  <option value="sub_district">Sub-District / Tehsil</option>
                  <option value="block">Block</option>
                  <option value="gram_panchayat">Gram Panchayat</option>
                  <option value="village">Village</option>
                </select>
              </div>

              <div>
                <label htmlFor="geo-crs-override" className="block font-medium text-foreground">
                  CRS Override (optional)
                </label>
                <input
                  id="geo-crs-override"
                  type="text"
                  placeholder="e.g. EPSG:4326"
                  value={sourceCrsOverride}
                  onChange={(ev) => setSourceCrsOverride(ev.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2.5 text-xs"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-4 pt-1">
              <label className="inline-flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={isSynthetic}
                  onChange={(ev) => setIsSynthetic(ev.target.checked)}
                />
                <span>Mark dataset as Synthetic Test Fixture (non-official)</span>
              </label>
              <label className="inline-flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={allowRepair}
                  onChange={(ev) => setAllowRepair(ev.target.checked)}
                />
                <span>Repair invalid polygons via Shapely (preserving raw geometry)</span>
              </label>
            </div>

            {errorMsg ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-2.5 text-xs text-red-900"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{errorMsg}</span>
              </div>
            ) : null}

            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Close
              </Button>
              <Button type="submit" size="sm" disabled={submitting}>
                {submitting
                  ? "Processing..."
                  : mode === "commit"
                    ? "Validate & Import"
                    : "Run Validation"}
              </Button>
            </div>
          </form>

          {result ? (
            <div className="space-y-3 border-t border-border pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold">
                  <CheckCircle2 className="h-4 w-4 text-primary" />
                  Batch Status: <Badge variant="secondary">{result.batch.status}</Badge>
                </div>
                <span className="tabular-nums-mono text-[11px] text-muted-foreground">
                  CRS: {result.batch.source_crs || "Unknown"}
                </span>
              </div>

              <div className="grid grid-cols-3 gap-2 text-center text-xs sm:grid-cols-6">
                <div className="rounded border border-border p-1.5">
                  <div className="text-[10px] text-muted-foreground">Total</div>
                  <div className="tabular-nums-mono font-semibold">{result.batch.total_records}</div>
                </div>
                <div className="rounded border border-border p-1.5">
                  <div className="text-[10px] text-muted-foreground">Valid</div>
                  <div className="tabular-nums-mono font-semibold text-emerald-700">
                    {result.batch.valid_records}
                  </div>
                </div>
                <div className="rounded border border-border p-1.5">
                  <div className="text-[10px] text-muted-foreground">Imported</div>
                  <div className="tabular-nums-mono font-semibold text-primary">
                    {result.batch.imported_records}
                  </div>
                </div>
                <div className="rounded border border-border p-1.5">
                  <div className="text-[10px] text-muted-foreground">Missing LGD</div>
                  <div className="tabular-nums-mono font-semibold">
                    {result.batch.missing_identifiers}
                  </div>
                </div>
                <div className="rounded border border-border p-1.5">
                  <div className="text-[10px] text-muted-foreground">Repaired</div>
                  <div className="tabular-nums-mono font-semibold">
                    {result.batch.repaired_geometries}
                  </div>
                </div>
                <div className="rounded border border-border p-1.5">
                  <div className="text-[10px] text-muted-foreground">Rejected</div>
                  <div className="tabular-nums-mono font-semibold text-red-600">
                    {result.batch.rejected_records}
                  </div>
                </div>
              </div>

              {result.rejections.length > 0 ? (
                <div className="max-h-40 overflow-y-auto rounded-md border border-border">
                  <table className="w-full text-left text-[11px]">
                    <thead className="border-b border-border bg-muted/50">
                      <tr>
                        <th className="px-2 py-1">Row</th>
                        <th className="px-2 py-1">Name</th>
                        <th className="px-2 py-1">Code</th>
                        <th className="px-2 py-1">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {result.rejections.map((rej) => (
                        <tr key={rej.id}>
                          <td className="tabular-nums-mono px-2 py-1">{rej.row_index}</td>
                          <td className="px-2 py-1">{rej.official_name || "—"}</td>
                          <td className="tabular-nums-mono px-2 py-1 text-red-700">
                            {rej.rejection_code}
                          </td>
                          <td className="px-2 py-1">{rej.rejection_reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
