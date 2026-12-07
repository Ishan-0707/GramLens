import { AlertCircle, Building2, ChevronRight, Database, Layers, MapPin, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type {
  FacilitySummaryItem,
  GeoEntityDetailResponse,
  GeoEntitySummary,
} from "@/types/api";

export interface RegionDetailPanelProps {
  entity: GeoEntityDetailResponse | null;
  childrenEntities: GeoEntitySummary[];
  facilities?: FacilitySummaryItem[];
  pointMatches: GeoEntitySummary[];
  isLoading: boolean;
  onSelectEntity: (entityId: string) => void;
  onSelectFacility?: (facilityId: string) => void;
}

const EPISTEMIC_BADGE_MAP: Record<
  string,
  { label: string; variant: "default" | "secondary" | "warning" | "outline" }
> = {
  verified: { label: "Verified Official", variant: "default" },
  official_outdated: { label: "Official — Historical Vintage", variant: "secondary" },
  estimated: { label: "Estimated / Supplementary", variant: "warning" },
  user_submitted: { label: "User Uploaded", variant: "outline" },
  synthetic_fixture: { label: "SYNTHETIC TEST FIXTURE", variant: "warning" },
  unavailable: { label: "Unavailable", variant: "outline" },
};

export function RegionDetailPanel({
  entity,
  childrenEntities,
  facilities = [],
  pointMatches,
  isLoading,
  onSelectEntity,
  onSelectFacility,
}: RegionDetailPanelProps) {
  if (isLoading) {
    return (
      <Card>
        <CardContent className="p-4 text-xs text-muted-foreground">
          Loading administrative metadata and PostGIS provenance...
        </CardContent>
      </Card>
    );
  }

  if (!entity) {
    return (
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm font-semibold">Region Inspector</CardTitle>
          <CardDescription className="text-xs">
            Select an entity from the hierarchy browser, search results, or click on the map to
            inspect its LGD identifier, boundaries, and provenance.
          </CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const epistemic = EPISTEMIC_BADGE_MAP[entity.epistemic_tier] ?? {
    label: entity.epistemic_tier,
    variant: "outline" as const,
  };

  return (
    <Card data-testid="region-detail-panel">
      <CardHeader className="space-y-2 pb-3">
        {/* Ancestors breadcrumb */}
        {entity.ancestors.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1 text-[11px] text-muted-foreground">
            {entity.ancestors.map((anc) => (
              <span key={anc.id} className="inline-flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => onSelectEntity(anc.id)}
                  className="hover:text-primary hover:underline"
                >
                  {anc.official_name}
                </button>
                <ChevronRight className="h-3 w-3" />
              </span>
            ))}
            <span className="font-medium text-foreground">{entity.official_name}</span>
          </div>
        ) : null}

        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="outline" className="uppercase tracking-wide">
                {entity.local_level_label || entity.admin_level.replace("_", " ")}
              </Badge>
              <Badge variant={epistemic.variant}>{epistemic.label}</Badge>
              {entity.geometry_status === "repaired" ? (
                <Badge variant="warning">Geometry Repaired</Badge>
              ) : null}
            </div>
            <CardTitle className="mt-2 text-lg font-semibold">{entity.official_name}</CardTitle>
            {entity.aliases.length > 0 ? (
              <p className="mt-0.5 text-xs text-muted-foreground">
                Aliases: {entity.aliases.join(" · ")}
              </p>
            ) : null}
          </div>

          <div className="text-right">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              LGD Code
            </div>
            {entity.lgd_code ? (
              <div className="tabular-nums-mono text-sm font-semibold text-foreground">
                {entity.lgd_code}
              </div>
            ) : (
              <Badge variant="outline" className="mt-0.5 text-[10px]">
                LGD Unavailable
              </Badge>
            )}
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {entity.geometry_status === "missing" ? (
          <div
            role="status"
            className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/50 dark:text-amber-100"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <span className="font-semibold">Boundary Polygon Unavailable: </span>
              {entity.centroid
                ? `Displaying centroid (${entity.centroid[1].toFixed(4)}, ${entity.centroid[0].toFixed(4)}) until polygon boundary data is imported.`
                : "No spatial coordinates recorded for this entity."}
            </div>
          </div>
        ) : null}

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-md border border-border bg-muted/30 p-2.5">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              Area (EPSG:7755)
            </div>
            <div className="tabular-nums-mono mt-1 text-sm font-semibold">
              {entity.area_sq_km !== null ? `${entity.area_sq_km.toFixed(2)} km²` : "Unavailable"}
            </div>
          </div>

          <div className="rounded-md border border-border bg-muted/30 p-2.5">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              Census / Ext Code
            </div>
            <div className="tabular-nums-mono mt-1 text-sm font-semibold">
              {entity.census_code || entity.external_source_code || "—"}
            </div>
          </div>

          <div className="rounded-md border border-border bg-muted/30 p-2.5">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              Verification
            </div>
            <div className="mt-1 flex items-center gap-1 text-xs font-medium capitalize">
              <ShieldCheck className="h-3.5 w-3.5 text-primary" />
              {entity.verification_status} ({Math.round(entity.confidence_score * 100)}%)
            </div>
          </div>

          <div className="rounded-md border border-border bg-muted/30 p-2.5">
            <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              Sub-Units
            </div>
            <div className="tabular-nums-mono mt-1 text-sm font-semibold">
              {entity.children_count}
            </div>
          </div>
        </div>

        {/* Source Provenance */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs">
          <div className="flex items-center gap-2 text-muted-foreground">
            <Database className="h-3.5 w-3.5 text-primary" />
            <span>
              Source:{" "}
              <strong className="font-medium text-foreground">
                {entity.data_source_name || entity.data_source_code || "Unknown"}
              </strong>
            </span>
          </div>
          <span className="tabular-nums-mono text-[11px] text-muted-foreground">
            CRS: {entity.source_crs || "EPSG:4326"} · Geometry: {entity.geometry_status}
          </span>
        </div>

        {/* Children quick drill-down */}
        {childrenEntities.length > 0 ? (
          <div className="space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
              <Layers className="h-3.5 w-3.5 text-primary" />
              Direct Child Units ({childrenEntities.length})
            </div>
            <div className="flex flex-wrap gap-1.5">
              {childrenEntities.slice(0, 12).map((child) => (
                <Button
                  key={child.id}
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 px-2 text-xs"
                  onClick={() => onSelectEntity(child.id)}
                >
                  {child.official_name}
                  {child.lgd_code ? (
                    <span className="tabular-nums-mono ml-1 text-[10px] text-muted-foreground">
                      ({child.lgd_code})
                    </span>
                  ) : null}
                </Button>
              ))}
            </div>
          </div>
        ) : null}

        {/* Facilities inside region */}
        {facilities.length > 0 ? (
          <div className="space-y-1.5 border-t border-border pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                <Building2 className="h-3.5 w-3.5 text-primary" />
                Facilities in Region ({facilities.length})
              </div>
              <Link
                to="/app/infrastructure"
                className="text-[11px] font-medium text-primary hover:underline"
              >
                Open Registry
              </Link>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {facilities.slice(0, 10).map((fac) => (
                <Button
                  key={fac.id}
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-6 px-2 text-[11px]"
                  onClick={() => onSelectFacility?.(fac.id)}
                >
                  {fac.facility_name} ({fac.operational_status.replace(/_/g, " ")})
                </Button>
              ))}
            </div>
          </div>
        ) : null}

        {/* Point-in-polygon click context */}
        {pointMatches.length > 0 ? (
          <div className="space-y-1.5 border-t border-border pt-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
              <MapPin className="h-3.5 w-3.5 text-primary" />
              Point-in-Polygon Stack ({pointMatches.length})
            </div>
            <div className="flex flex-wrap gap-1.5">
              {pointMatches.map((m) => (
                <Button
                  key={m.id}
                  type="button"
                  size="sm"
                  variant={m.id === entity.id ? "default" : "secondary"}
                  className="h-6 px-2 text-[11px]"
                  onClick={() => onSelectEntity(m.id)}
                >
                  {m.admin_level}: {m.official_name}
                </Button>
              ))}
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
