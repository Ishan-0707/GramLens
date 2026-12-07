import {
  ChevronRight,
  Database,
  Eye,
  FileUp,
  FolderTree,
  Globe2,
  MapPinOff,
  Search,
} from "lucide-react";
import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { GeoIngestionModal } from "@/features/geo/GeoIngestionModal";
import { type LayerVisibilityState, MapCanvas } from "@/features/geo/MapCanvas";
import { RegionDetailPanel } from "@/features/geo/RegionDetailPanel";
import { FacilityDetailDrawer } from "@/features/infrastructure/FacilityDetailDrawer";
import { ApiClientError } from "@/services/apiClient";
import { geoService } from "@/services/geoService";
import { infraService } from "@/services/infraService";
import type { AdminLevel, GeoEntitySummary } from "@/types/api";

const LEVEL_OPTIONS: Array<{ value: AdminLevel | ""; label: string }> = [
  { value: "", label: "All Levels" },
  { value: "country", label: "Country" },
  { value: "state", label: "State / UT" },
  { value: "district", label: "District" },
  { value: "sub_district", label: "Sub-District / Tehsil" },
  { value: "block", label: "Block" },
  { value: "gram_panchayat", label: "Gram Panchayat" },
  { value: "village", label: "Village" },
];

export function GeoWorkspacePage() {
  const { hasPermission } = useAuth();
  const queryClient = useQueryClient();
  const canIngest = hasPermission("geo:ingest");
  const canReadInfra = hasPermission("infra:read");

  const [searchInput, setSearchInput] = React.useState("");
  const [debouncedQuery, setDebouncedQuery] = React.useState("");
  const [levelFilter, setLevelFilter] = React.useState<AdminLevel | "">("");
  const [parentFilterId, setParentFilterId] = React.useState<string | null>(null);
  const [includeSynthetic, setIncludeSynthetic] = React.useState(true);
  const [page, setPage] = React.useState(1);
  const [selectedEntityId, setSelectedEntityId] = React.useState<string | null>(null);
  const [selectedFacilityId, setSelectedFacilityId] = React.useState<string | null>(null);
  const [fitBbox, setFitBbox] = React.useState<[number, number, number, number] | null>(null);
  const [pointMatches, setPointMatches] = React.useState<GeoEntitySummary[]>([]);
  const [uploadOpen, setUploadOpen] = React.useState(false);
  const [layers, setLayers] = React.useState<LayerVisibilityState>({
    boundaries: true,
    centroids: true,
    labels: true,
    facilities: true,
  });

  React.useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const statusQuery = useQuery({
    queryKey: ["geo", "status"],
    queryFn: () => geoService.getStatus(),
  });

  const sourcesQuery = useQuery({
    queryKey: ["geo", "sources"],
    queryFn: () => geoService.listSources(),
  });

  const entitiesQuery = useQuery({
    queryKey: [
      "geo",
      "entities",
      debouncedQuery,
      levelFilter,
      parentFilterId,
      includeSynthetic,
      page,
    ],
    queryFn: () =>
      geoService.searchEntities({
        q: debouncedQuery || undefined,
        adminLevel: levelFilter,
        parentId: parentFilterId,
        rootOnly: !debouncedQuery && !levelFilter && !parentFilterId,
        includeSynthetic,
        page,
        pageSize: 100,
      }),
  });

  const featuresQuery = useQuery({
    queryKey: ["geo", "features", levelFilter, parentFilterId, includeSynthetic],
    queryFn: () =>
      geoService.getFeatures({
        adminLevel: levelFilter || undefined,
        parentId: parentFilterId,
        includeSynthetic,
        simplified: true,
        limit: 300,
      }),
  });

  const detailQuery = useQuery({
    queryKey: ["geo", "entity-detail", selectedEntityId],
    queryFn: () => geoService.getEntityDetail(selectedEntityId!),
    enabled: Boolean(selectedEntityId),
  });

  const childrenQuery = useQuery({
    queryKey: ["geo", "entity-children", selectedEntityId, includeSynthetic],
    queryFn: () => geoService.getEntityChildren(selectedEntityId!, includeSynthetic),
    enabled: Boolean(selectedEntityId),
  });

  const infraCategoriesQuery = useQuery({
    queryKey: ["infra", "categories"],
    queryFn: () => infraService.listCategories(),
    enabled: canReadInfra,
  });

  const facilityFeaturesQuery = useQuery({
    queryKey: ["infra", "features", parentFilterId, includeSynthetic],
    queryFn: () =>
      infraService.getFeatures({
        geographicEntityId: parentFilterId,
        includeSynthetic,
        limit: 300,
      }),
    enabled: canReadInfra,
  });

  const entityFacilitiesQuery = useQuery({
    queryKey: ["infra", "entity-facilities", selectedEntityId, includeSynthetic],
    queryFn: () =>
      infraService.listFacilities({
        geographicEntityId: selectedEntityId!,
        includeSynthetic,
        pageSize: 15,
      }),
    enabled: canReadInfra && Boolean(selectedEntityId),
  });

  const handleSelectEntity = React.useCallback(
    async (entityId: string, candidateSummary?: GeoEntitySummary) => {
      setSelectedEntityId(entityId);
      if (candidateSummary?.bbox) {
        setFitBbox(candidateSummary.bbox);
      } else {
        try {
          const detail = await queryClient.fetchQuery({
            queryKey: ["geo", "entity-detail", entityId],
            queryFn: () => geoService.getEntityDetail(entityId),
          });
          if (detail.bbox) {
            setFitBbox(detail.bbox);
          }
        } catch {
          // Detail query handles surfacing error cleanly
        }
      }
    },
    [queryClient]
  );

  const handleMapPointClick = React.useCallback(
    async (lng: number, lat: number) => {
      try {
        const res = await geoService.pointLookup(lng, lat, includeSynthetic);
        setPointMatches(res.matches);
        if (res.matches.length > 0 && !selectedEntityId) {
          const innermost = res.matches[res.matches.length - 1];
          setSelectedEntityId(innermost.id);
        }
      } catch {
        setPointMatches([]);
      }
    },
    [includeSynthetic, selectedEntityId]
  );

  const handleRefreshAll = React.useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["geo"] });
  }, [queryClient]);

  const geoStatus = statusQuery.data;
  const entities = entitiesQuery.data?.items ?? [];

  if (statusQuery.isLoading) {
    return <LoadingState rows={6} />;
  }

  if (statusQuery.isError) {
    const err = statusQuery.error;
    return (
      <ErrorState
        title="Geographic Workspace Unavailable"
        message={err instanceof ApiClientError ? err.message : "Could not load geographic status."}
        code={err instanceof ApiClientError ? err.code : undefined}
        onRetry={() => void statusQuery.refetch()}
      />
    );
  }

  return (
    <div className="gl-page space-y-5">
      {/* Header & Pilot Governance Status */}
      <Card>
        <CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge>Phase 3 — Geographic Intelligence</Badge>
              <Badge variant="secondary">
                Pilot District:{" "}
                {geoStatus?.official_dataset_ready
                  ? "KHORDHA_ODISHA_PILOT_ACTIVE"
                  : (geoStatus?.pilot_district_status ?? "NOT_DECIDED")}
              </Badge>
              {geoStatus && geoStatus.official_dataset_ready ? (
                <Badge variant="default">Official Entities: {geoStatus.official_entities}</Badge>
              ) : (
                <Badge variant="warning">Awaiting Pilot District Data</Badge>
              )}
              {geoStatus && geoStatus.synthetic_entities > 0 ? (
                <Badge variant="outline">
                  Synthetic Fixtures: {geoStatus.synthetic_entities}
                </Badge>
              ) : null}
            </div>
            <CardTitle className="mt-2 flex items-center gap-2 text-lg font-semibold">
              <Globe2 className="h-5 w-5 text-primary" />
              Administrative Geography &amp; Map Explorer
            </CardTitle>
            <CardDescription className="mt-1 max-w-3xl text-xs">
              {geoStatus?.official_dataset_ready
                ? "Pilot district: Khordha district, Odisha, India (LGD 386) — 5-GP pilot boundaries (O-RAMS) and Census 2011 village codes active with unresolved LGD GP/village codes left blank."
                : (geoStatus?.pilot_policy_note ??
                  "Explore Indian administrative hierarchies, LGD identifiers, and validated PostGIS boundary polygons.")}
            </CardDescription>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-border bg-muted/40 px-2.5 py-1.5 text-xs">
              <input
                type="checkbox"
                checked={includeSynthetic}
                onChange={(ev) => {
                  setIncludeSynthetic(ev.target.checked);
                  setPage(1);
                }}
              />
              <span>Show Synthetic Fixtures</span>
            </label>

            {canIngest ? (
              <Button type="button" size="sm" onClick={() => setUploadOpen(true)}>
                <FileUp className="h-3.5 w-3.5" />
                Import Geographic Dataset
              </Button>
            ) : null}
          </div>
        </CardHeader>
      </Card>

      {/* Main Responsive Split Pane: Controls/Search/Hierarchy + Map & Inspector */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left Navigation, Search & Layer Controls */}
        <div className="space-y-4 lg:col-span-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-sm font-semibold">
                <Search className="h-4 w-4 text-primary" />
                Geographic Search &amp; Hierarchy
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-2">
                <label htmlFor="geo-search-input" className="sr-only">
                  Search by village, district name, alias, or LGD code
                </label>
                <Input
                  id="geo-search-input"
                  type="search"
                  placeholder="Search name, alias, or LGD code..."
                  value={searchInput}
                  onChange={(ev) => setSearchInput(ev.target.value)}
                />

                <div className="flex items-center gap-2">
                  <label htmlFor="geo-level-filter" className="sr-only">
                    Filter by administrative level
                  </label>
                  <select
                    id="geo-level-filter"
                    value={levelFilter}
                    onChange={(ev) => {
                      setLevelFilter(ev.target.value as AdminLevel | "");
                      setParentFilterId(null);
                      setPage(1);
                    }}
                    className="h-9 flex-1 rounded-md border border-input bg-card px-2.5 text-xs"
                  >
                    {LEVEL_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  {parentFilterId || levelFilter || searchInput ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        setSearchInput("");
                        setDebouncedQuery("");
                        setLevelFilter("");
                        setParentFilterId(null);
                        setPage(1);
                      }}
                    >
                      Reset
                    </Button>
                  ) : null}
                </div>
              </div>

              {/* Layer visibility controls */}
              <div className="rounded-md border border-border bg-muted/25 p-2.5">
                <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  <Eye className="h-3.5 w-3.5" />
                  Map Layers
                </div>
                <div className="flex flex-wrap gap-3 text-xs">
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={layers.boundaries}
                      onChange={(ev) =>
                        setLayers((prev) => ({ ...prev, boundaries: ev.target.checked }))
                      }
                    />
                    Boundaries
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={layers.centroids}
                      onChange={(ev) =>
                        setLayers((prev) => ({ ...prev, centroids: ev.target.checked }))
                      }
                    />
                    Centroids
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={layers.labels}
                      onChange={(ev) =>
                        setLayers((prev) => ({ ...prev, labels: ev.target.checked }))
                      }
                    />
                    Labels
                  </label>
                  {canReadInfra ? (
                    <label className="inline-flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        checked={layers.facilities ?? true}
                        onChange={(ev) =>
                          setLayers((prev) => ({ ...prev, facilities: ev.target.checked }))
                        }
                      />
                      Facilities
                    </label>
                  ) : null}
                </div>
              </div>

              {/* Hierarchy & Search Results List */}
              {entitiesQuery.isLoading ? (
                <LoadingState rows={3} />
              ) : entitiesQuery.isError ? (
                <ErrorState
                  title="Search Failed"
                  message={
                    entitiesQuery.error instanceof ApiClientError
                      ? entitiesQuery.error.message
                      : "Unable to load administrative units."
                  }
                  code={
                    entitiesQuery.error instanceof ApiClientError
                      ? entitiesQuery.error.code
                      : undefined
                  }
                  onRetry={() => void entitiesQuery.refetch()}
                />
              ) : entities.length === 0 ? (
                <EmptyState
                  icon={MapPinOff}
                  title={
                    geoStatus && geoStatus.total_entities === 0
                      ? "No Geographic Entities Loaded"
                      : "No Matching Regions Found"
                  }
                  description={
                    geoStatus && geoStatus.total_entities === 0
                      ? "No official Khordha boundaries are currently available. Authorized administrators can import official datasets or explicitly enable QA synthetic fixtures."
                      : "Adjust your search query, administrative level, or parent scope."
                  }
                />
              ) : (
                <div className="max-h-[380px] space-y-1.5 overflow-y-auto pr-1">
                  {entities.map((item) => {
                    const isSelected = item.id === selectedEntityId;
                    return (
                      <div
                        key={item.id}
                        className={`rounded-md border p-2.5 transition-colors ${
                          isSelected
                            ? "border-primary bg-primary/5"
                            : "border-border bg-card hover:bg-muted/40"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <button
                            type="button"
                            onClick={() => void handleSelectEntity(item.id, item)}
                            className="min-w-0 flex-1 text-left"
                          >
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="truncate text-xs font-semibold text-foreground">
                                {item.official_name}
                              </span>
                              {item.is_synthetic ? (
                                <Badge variant="warning" className="px-1 py-0 text-[9px]">
                                  SYNTHETIC
                                </Badge>
                              ) : null}
                            </div>
                            <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                              <span className="capitalize">
                                {item.local_level_label || item.admin_level.replace("_", " ")}
                              </span>
                              {item.parent_name ? <span>· {item.parent_name}</span> : null}
                              <span className="tabular-nums-mono">
                                · LGD: {item.lgd_code ?? "Unavailable"}
                              </span>
                            </div>
                          </button>

                          {item.admin_level !== "village" ? (
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              className="h-7 px-1.5 text-[11px]"
                              title="Drill into child units"
                              onClick={() => {
                                setParentFilterId(item.id);
                                setLevelFilter("");
                                setPage(1);
                                void handleSelectEntity(item.id, item);
                              }}
                            >
                              <FolderTree className="h-3.5 w-3.5" />
                              <ChevronRight className="h-3 w-3" />
                            </Button>
                          ) : null}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {entitiesQuery.data && (page > 1 || entitiesQuery.data.has_next) ? (
                <div className="flex items-center justify-between border-t border-border pt-2 text-[11px] text-muted-foreground">
                  <span className="tabular-nums-mono">
                    Page {entitiesQuery.data.page} · {entitiesQuery.data.total} units
                  </span>
                  <div className="flex items-center gap-1">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="h-7 px-2 text-[11px]"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      Previous
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="h-7 px-2 text-[11px]"
                      disabled={!entitiesQuery.data.has_next}
                      onClick={() => setPage((p) => p + 1)}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              ) : null}
            </CardContent>
          </Card>

          {/* Registered Sources Summary */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <Database className="h-3.5 w-3.5 text-primary" />
                Registered Provenance Sources
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-1.5 text-xs">
              {(sourcesQuery.data ?? []).map((src) => (
                <div
                  key={src.code}
                  className="flex items-center justify-between gap-2 rounded border border-border/70 px-2.5 py-1.5"
                >
                  <span className="truncate font-medium">{src.name}</span>
                  <span className="tabular-nums-mono shrink-0 text-[11px] text-muted-foreground">
                    {src.entity_count} units
                  </span>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>

        {/* Right Interactive Map + Selected Region Inspector */}
        <div className="space-y-4 lg:col-span-8">
          <MapCanvas
            features={featuresQuery.data}
            facilityFeatures={facilityFeaturesQuery.data}
            selectedEntityId={selectedEntityId}
            fitBbox={fitBbox}
            layers={layers}
            onSelectFeatureId={(id) => void handleSelectEntity(id)}
            onSelectFacilityId={
              canReadInfra ? (facilityId) => setSelectedFacilityId(facilityId) : undefined
            }
            onMapClickCoordinate={(lng, lat) => void handleMapPointClick(lng, lat)}
            onResetExtent={() => {
              setFitBbox(null);
              setParentFilterId(null);
            }}
          />

          <RegionDetailPanel
            entity={detailQuery.data ?? null}
            childrenEntities={childrenQuery.data?.items ?? []}
            facilities={entityFacilitiesQuery.data?.items ?? []}
            pointMatches={pointMatches}
            isLoading={Boolean(selectedEntityId) && detailQuery.isLoading}
            onSelectEntity={(id) => void handleSelectEntity(id)}
            onSelectFacility={(facilityId) => setSelectedFacilityId(facilityId)}
          />
        </div>
      </div>

      {canIngest ? (
        <GeoIngestionModal
          open={uploadOpen}
          sources={sourcesQuery.data ?? []}
          onClose={() => setUploadOpen(false)}
          onCommitted={handleRefreshAll}
        />
      ) : null}

      {canReadInfra ? (
        <FacilityDetailDrawer
          facilityId={selectedFacilityId}
          categories={infraCategoriesQuery.data ?? []}
          onClose={() => setSelectedFacilityId(null)}
          onUpdated={() => {
            void queryClient.invalidateQueries({ queryKey: ["infra"] });
          }}
        />
      ) : null}
    </div>
  );
}
