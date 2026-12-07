import { CheckCircle2, FileUp, UploadCloud } from "lucide-react";
import * as React from "react";
import { useQuery } from "@tanstack/react-query";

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
  EpistemicClassification,
  InfraIngestionBatchDetailResponse,
  InfrastructureCategoryItem,
  SourceType,
} from "@/types/api";

export interface InfraIngestionTabProps {
  categories: InfrastructureCategoryItem[];
  onCommitted: () => void;
}

export function InfraIngestionTab({ categories, onCommitted }: InfraIngestionTabProps) {
  const { hasPermission } = useAuth();
  const canCommit = hasPermission("infra:ingest:commit");

  const [file, setFile] = React.useState<File | null>(null);
  const [sourceType, setSourceType] = React.useState<SourceType>("government_dataset");
  const [sourceName, setSourceName] = React.useState("Departmental Infrastructure Export");
  const [epistemic, setEpistemic] =
    React.useState<EpistemicClassification>("official_unverified_recent");
  const [defaultCategoryCode, setDefaultCategoryCode] = React.useState("");
  const [defaultTypeCode, setDefaultTypeCode] = React.useState("");
  const [mappingText, setMappingText] = React.useState("");
  const [isSynthetic, setIsSynthetic] = React.useState(false);

  const [uploading, setUploading] = React.useState(false);
  const [committing, setCommitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [activeBatch, setActiveBatch] =
    React.useState<InfraIngestionBatchDetailResponse | null>(null);

  const batchesQuery = useQuery({
    queryKey: ["infra", "batches"],
    queryFn: () => infraService.listBatches(1, 15),
  });

  const selectedCat = categories.find((c) => c.code === defaultCategoryCode);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setErrorMsg("Select a .csv, .xlsx, or .geojson file.");
      return;
    }

    let parsedMap: Record<string, string> | undefined;
    if (mappingText.trim()) {
      try {
        parsedMap = JSON.parse(mappingText) as Record<string, string>;
      } catch {
        setErrorMsg('Column mapping must be valid JSON (e.g. {"School Name": "facility_name"}).');
        return;
      }
    }

    setUploading(true);
    setErrorMsg(null);
    try {
      const resp = await infraService.uploadDataset({
        file,
        sourceType,
        sourceName: sourceName.trim() || "Uploaded Dataset",
        epistemicClassification: epistemic,
        defaultCategoryCode: defaultCategoryCode || undefined,
        defaultFacilityTypeCode: defaultTypeCode || undefined,
        columnMapping: parsedMap,
        isSynthetic,
      });
      setActiveBatch(resp);
      void batchesQuery.refetch();
      toast({
        title: "Validation preview ready",
        description: `${resp.batch.valid_records}/${resp.batch.total_records} rows valid (${resp.batch.rejected_records} rejected).`,
        variant: resp.batch.rejected_records === 0 ? "success" : "warning",
      });
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Upload validation failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleCommit = async () => {
    if (!activeBatch) return;
    setCommitting(true);
    setErrorMsg(null);
    try {
      const committed = await infraService.commitBatch(activeBatch.batch.id);
      setActiveBatch(committed);
      void batchesQuery.refetch();
      onCommitted();
      toast({
        title: "Dataset committed",
        description: `Imported ${committed.batch.imported_records} facilities (${committed.batch.conflict_records} conflicts flagged).`,
        variant: "success",
      });
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Commit failed.");
    } finally {
      setCommitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-sm font-semibold">
            <UploadCloud className="h-4 w-4 text-primary" />
            Bulk Infrastructure Dataset Import (CSV / Excel XLSX / GeoJSON)
          </CardTitle>
          <CardDescription className="text-xs">
            Two-step safe ingestion: upload and inspect validation previews &amp; rejections before
            explicitly committing records. Verified facilities are never silently overwritten.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleUpload} className="space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="infra-import-file" className="block font-medium">
                  Dataset File (.csv, .xlsx, .geojson)
                </label>
                <input
                  id="infra-import-file"
                  type="file"
                  accept=".csv,.xlsx,.geojson,.json"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                  className="mt-1 block w-full rounded-md border border-input bg-card px-2 py-1.5 text-xs"
                />
              </div>

              <div>
                <label htmlFor="infra-src-type" className="block font-medium">
                  Source Type
                </label>
                <select
                  id="infra-src-type"
                  value={sourceType}
                  onChange={(e) => setSourceType(e.target.value as SourceType)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="government_dataset">Government Dataset</option>
                  <option value="official_registry">Official Facility Registry</option>
                  <option value="government_report">Government Report</option>
                  <option value="field_survey">Field Survey</option>
                  <option value="authorized_submission">Authorized Submission</option>
                </select>
              </div>

              <div>
                <label htmlFor="infra-src-name" className="block font-medium">
                  Source Name
                </label>
                <Input
                  id="infra-src-name"
                  value={sourceName}
                  onChange={(e) => setSourceName(e.target.value)}
                  className="mt-1"
                />
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="infra-epistemic" className="block font-medium">
                  Epistemic Classification
                </label>
                <select
                  id="infra-epistemic"
                  value={epistemic}
                  onChange={(e) => setEpistemic(e.target.value as EpistemicClassification)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="official_unverified_recent">Official (Unverified Recent)</option>
                  <option value="official_verified">Officially Verified</option>
                  <option value="field_surveyed">Field Surveyed</option>
                  <option value="user_submitted">User Submitted</option>
                  <option value="estimated">Estimated</option>
                </select>
              </div>

              <div>
                <label htmlFor="infra-def-cat" className="block font-medium">
                  Default Category (optional)
                </label>
                <select
                  id="infra-def-cat"
                  value={defaultCategoryCode}
                  onChange={(e) => {
                    setDefaultCategoryCode(e.target.value);
                    setDefaultTypeCode("");
                  }}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="">Detect from row column</option>
                  {categories.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="infra-def-type" className="block font-medium">
                  Default Type (optional)
                </label>
                <select
                  id="infra-def-type"
                  value={defaultTypeCode}
                  onChange={(e) => setDefaultTypeCode(e.target.value)}
                  className="mt-1 h-9 w-full rounded-md border border-input bg-card px-2 text-xs"
                >
                  <option value="">Detect from row column</option>
                  {(selectedCat?.facility_types ?? []).map((t) => (
                    <option key={t.code} value={t.code}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="infra-col-map" className="block font-medium">
                Optional Column Mapping JSON (map file headers to canonical fields)
              </label>
              <Input
                id="infra-col-map"
                value={mappingText}
                onChange={(e) => setMappingText(e.target.value)}
                placeholder='{"School Name": "facility_name", "Village LGD": "geographic_lgd_code", "UDISE": "external_identifier"}'
                className="tabular-nums-mono mt-1 text-xs"
              />
            </div>

            <label className="inline-flex items-center gap-2">
              <input
                type="checkbox"
                checked={isSynthetic}
                onChange={(e) => setIsSynthetic(e.target.checked)}
              />
              <span>Mark imported records as Synthetic QA / Test Fixtures</span>
            </label>

            {errorMsg ? (
              <div role="alert" className="rounded border border-red-200 bg-red-50 p-2 text-red-800">
                {errorMsg}
              </div>
            ) : null}

            <div className="flex justify-end">
              <Button type="submit" size="sm" disabled={uploading}>
                <FileUp className="h-3.5 w-3.5" />
                {uploading ? "Validating..." : "Upload & Preview Validation"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {activeBatch ? (
        <Card data-testid="infra-ingestion-preview">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-3">
            <div>
              <CardTitle className="text-sm font-semibold">
                Validation Preview: {activeBatch.batch.filename}
              </CardTitle>
              <CardDescription className="text-xs">
                Status: <Badge variant="secondary">{activeBatch.batch.status}</Badge> · Valid:{" "}
                {activeBatch.batch.valid_records} / {activeBatch.batch.total_records} · Rejected:{" "}
                {activeBatch.batch.rejected_records} · Conflicts:{" "}
                {activeBatch.batch.conflict_records}
              </CardDescription>
            </div>
            {canCommit && activeBatch.batch.status !== "committed" && activeBatch.batch.valid_records > 0 ? (
              <Button type="button" size="sm" onClick={() => void handleCommit()} disabled={committing}>
                <CheckCircle2 className="h-3.5 w-3.5" />
                {committing ? "Committing..." : "Commit Validated Import"}
              </Button>
            ) : null}
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="max-h-56 overflow-y-auto rounded border border-border">
              <table className="w-full text-left text-[11px]">
                <thead className="border-b border-border bg-muted/50">
                  <tr>
                    <th className="px-2 py-1.5">Row</th>
                    <th className="px-2 py-1.5">Status</th>
                    <th className="px-2 py-1.5">Facility</th>
                    <th className="px-2 py-1.5">Category / Geographic Unit</th>
                    <th className="px-2 py-1.5">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {activeBatch.preview_rows.map((row, idx) => (
                    <tr key={idx}>
                      <td className="tabular-nums-mono px-2 py-1">{String(row.row_index)}</td>
                      <td className="px-2 py-1">
                        <Badge variant={row.status === "valid" ? "default" : "destructive"}>
                          {String(row.status)}
                        </Badge>
                      </td>
                      <td className="px-2 py-1 font-medium">{String(row.facility_name ?? "—")}</td>
                      <td className="px-2 py-1">
                        {row.category_code
                          ? `${String(row.category_code)} · ${String(row.geographic_entity ?? "")}`
                          : "—"}
                      </td>
                      <td className="px-2 py-1 text-muted-foreground">
                        {row.reason ? String(row.reason) : "Ready for commit"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Historical Batches */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Recent Infrastructure Import Jobs
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1.5 text-xs">
          {(batchesQuery.data?.items ?? []).length === 0 ? (
            <p className="text-muted-foreground">No infrastructure import batches uploaded yet.</p>
          ) : (
            (batchesQuery.data?.items ?? []).map((b) => (
              <div
                key={b.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-border px-3 py-2"
              >
                <div>
                  <span className="font-medium">{b.filename}</span>{" "}
                  <Badge variant="outline" className="ml-1 text-[10px]">
                    {b.status}
                  </Badge>
                </div>
                <div className="tabular-nums-mono text-[11px] text-muted-foreground">
                  Imported {b.imported_records}/{b.total_records} · Rejected {b.rejected_records} ·{" "}
                  {formatUtcTimestamp(b.created_at)}
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
